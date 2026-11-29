#!/usr/bin/env python3
"""Replay: compaction cost prediction if the re-read term used only the session's own recent windows
(reread_prior_weight 0: prior only until the first window is observed), against the run as logged (weight 1).
Open loop: the windows are those of the real run.   python3 cc_noprior_replay.py <formula_job> ..."""
import json, sys, collections, math, statistics as S
rows = []
for job in sys.argv[1:]:
    ses = collections.defaultdict(list)
    for l in open(f"jobs/logs/{job}.proxy.jsonl"):
        try: d = json.loads(l)
        except ValueError: continue
        if d.get("status") == 200 and d.get("kind") in ("main", "summary"): ses[d.get("session")].append(d)
    for k, ev in ses.items():
        last_main, pend, comps = None, None, []
        for d in ev:
            if d["kind"] == "summary":
                if pend is None and last_main is not None:
                    pend = {"dec": last_main["decision"], "P": last_main.get("prompt") or 0, "sum": 0.0}
                if pend is not None:
                    a = pend["dec"]["alpha"]; b = pend["dec"]["beta"]
                    c, p, o = d.get("cached") or 0, d.get("prompt") or 0, d.get("output") or 0
                    pend["sum"] += c + a * max(p - c, 0) + b * o
                continue
            dec = d.get("decision") or {}
            rw = d.get("reread_window")
            if rw and rw.get("window", 0) >= 1 and comps and comps[-1].get("win") == rw["window"]:
                comps[-1]["R_act"] = rw["cost"]
            if pend is not None and dec.get("window_start"):
                pend["ho"] = (d.get("prompt") or 0) - (d.get("cached") or 0); pend["win"] = dec.get("window_idx")
                comps.append(pend); pend = None
            if dec: last_main = d
        closed = [c for c in comps if "R_act" in c]
        sm = S.mean(c["R_act"] for c in closed) if closed else 0
        for i, c in enumerate(comps):
            if "R_act" not in c: continue
            dec = c["dec"]; a, b = dec["alpha"], dec["beta"]
            n = int(dec.get("reread_obs") or 0)                      # windows the controller had seen at this decision
            obs = [x["R_act"] for x in comps[:i]][:max(i - 1, 0)][-3:] if n else []
            obs = obs[-n:] if n else []
            R_run = dec.get("reread") or 0
            R_np = S.mean(obs) if obs else R_run                      # no prior once a window has been observed
            fixed_p = (dec.get("gamma") or 1) * c["P"] + b * (dec.get("summary_out") or 0) + (a - 1) * (dec.get("Lp") or 0)
            fixed_a = c["sum"] + (a - 1) * c["ho"]
            g, Lp, L0 = dec["g_hat"], dec["Lp"], dec["L0"]
            def lim(R):
                C = (a - 1) * (Lp - g) + dec["gamma"] * (L0 + Lp - g) + b * dec["summary_out"] + R
                return L0 + Lp - g + math.sqrt(max(2 * g * C, 0))
            rows.append({"i": i + 1, "n": n, "R_run": R_run, "R_np": R_np, "R_a": c["R_act"], "fp": fixed_p, "fa": fixed_a,
                         "L_run": lim(R_run), "L_np": lim(R_np), "L_log": dec["limit"], "sm": sm})
allR = S.mean(r["R_a"] for r in rows)
def line(name, sel):
    if not sel: return
    o = [f"{name:28s} n {len(sel):3d}"]
    for lab, k in (("weight 1 (as run)", "R_run"), ("no prior", "R_np")):
        Rp = sum(r[k] for r in sel); Ra = sum(r["R_a"] for r in sel)
        Tp = sum(r[k] + r["fp"] for r in sel); Ta = sum(r["R_a"] + r["fa"] for r in sel)
        mae = S.mean(abs(r[k] - r["R_a"]) for r in sel) / (Ra / len(sel))
        q = [(r["R_a"] + r["fa"]) / (r[k] + r["fp"]) for r in sel]
        o.append(f"{lab}: re-read {100*(Ra/Rp-1):+4.0f}% (abs {100*mae:3.0f}%)  total {100*(Ta/Tp-1):+4.0f}%  within25 {100*sum(1 for x in q if .75<=x<=1.25)/len(q):3.0f}%")
    o.append(f"limit {S.mean(r['L_run'] for r in sel)/1e3:5.1f}K -> {S.mean(r['L_np'] for r in sel)/1e3:5.1f}K")
    print(" | ".join(o))
print("sign: actual vs predicted (+ = predicted too low).  check: recomputed limit / logged limit median %.3f" % S.median(r["L_run"] / r["L_log"] for r in rows))
line("all compactions", rows)
line("compaction 1-2 (prior only)", [r for r in rows if r["n"] == 0])
line("1 window observed", [r for r in rows if r["n"] == 1])
line("2 windows observed", [r for r in rows if r["n"] == 2])
line("3+ windows observed", [r for r in rows if r["n"] >= 3])
ob = [r for r in rows if r["n"] >= 1]
line("observed, low sessions", [r for r in ob if r["sm"] < 0.7 * allR])
line("observed, middle sessions", [r for r in ob if 0.7 * allR <= r["sm"] <= 1.3 * allR])
line("observed, high sessions", [r for r in ob if r["sm"] > 1.3 * allR])
d = sorted((r["L_np"] - r["L_run"]) / r["L_run"] for r in ob)
print(f"\nlimit change at decisions with an observation (n {len(d)}): median {100*S.median(d):+.1f}%  p10 {100*d[len(d)//10]:+.1f}%  p90 {100*d[len(d)*9//10]:+.1f}%  min {100*d[0]:+.1f}%  max {100*d[-1]:+.1f}%")
