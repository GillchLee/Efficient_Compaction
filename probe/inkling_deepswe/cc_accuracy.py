#!/usr/bin/env python3
"""Predicted vs actual compaction cost per compaction, from proxy logs (read units; no model calls).
    python3 cc_accuracy.py <job> [<job> ...]
predicted = what the controller assumed at the decision that triggered the compaction:
  summary call  m*gamma*P + beta*O_s      hand-off  (alpha-1)*Lp      re-read  R
actual:
  summary call  real usage of the summary request(s)
  hand-off      (alpha-1) * uncached part of the next window's first prompt
  re-read       cost of the calls the runtime tracker flagged in the window the compaction opened
"""
import json, sys, collections, statistics as S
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
                    dec = last_main["decision"]
                    pend = {"dec": dec, "P": last_main.get("prompt") or 0, "sum": 0.0, "sum_out": 0, "sum_unc": 0, "sum_in": 0}
                if pend is not None:
                    a = pend["dec"]["alpha"]; b = pend["dec"]["beta"]
                    c, p, o = d.get("cached") or 0, d.get("prompt") or 0, d.get("output") or 0
                    pend["sum"] += c + a * max(p - c, 0) + b * o; pend["sum_out"] += o; pend["sum_unc"] += max(p - c, 0); pend["sum_in"] += p
                continue
            dec = d.get("decision") or {}
            rw = d.get("reread_window")
            if rw and rw.get("window", 0) >= 1 and comps and comps[-1].get("win") == rw["window"]:
                comps[-1]["R_act"] = rw["cost"]; comps[-1]["r_act"] = rw["turns"]
            if pend is not None and dec.get("window_start"):
                pend["ho"] = (d.get("prompt") or 0) - (d.get("cached") or 0); pend["win"] = dec.get("window_idx"); pend["job"] = job
                comps.append(pend); pend = None
            if dec: last_main = d
        for i, c in enumerate(comps):
            if "R_act" not in c: continue            # last window of a session: re-reads not closed
            dec = c["dec"]; a, b = dec["alpha"], dec["beta"]
            rows.append({"i": i + 1,
                "sum_p": (dec.get("gamma") or 1) * c["P"] + b * (dec.get("summary_out") or 0), "sum_a": c["sum"],
                "ho_p": (a - 1) * (dec.get("Lp") or 0), "ho_a": (a - 1) * c["ho"],
                "R_p": dec.get("reread") or 0, "R_a": c["R_act"], "r_a": c["r_act"],
                "gamma_p": dec.get("gamma"), "gamma_a": 1 + (a - 1) * c["sum_unc"] / max(c["sum_in"], 1),
                "os_p": dec.get("summary_out") or 0, "os_a": c["sum_out"], "lp_p": dec.get("Lp") or 0, "lp_a": c["ho"], "P": c["P"]})
if not rows: sys.exit("no closed compactions")
def line(name, sel):
    tp = lambda r: r["sum_p"] + r["ho_p"] + r["R_p"]; ta = lambda r: r["sum_a"] + r["ho_a"] + r["R_a"]
    f = lambda kp, ka: (sum(r[kp] for r in sel), sum(r[ka] for r in sel))
    out = [f"{name:14s} n {len(sel):3d}"]
    for lab, kp, ka in (("summary", "sum_p", "sum_a"), ("hand-off", "ho_p", "ho_a"), ("re-read", "R_p", "R_a")):
        p, a = f(kp, ka); out.append(f"{lab} pred {p/len(sel)/1e3:6.0f}K act {a/len(sel)/1e3:6.0f}K ({100*(a/p-1):+4.0f}%)")
    P, A = sum(tp(r) for r in sel), sum(ta(r) for r in sel)
    out.append(f"TOTAL pred {P/len(sel)/1e3:6.0f}K act {A/len(sel)/1e3:6.0f}K ({100*(A/P-1):+4.0f}%)")
    print(" | ".join(out))
line("all", rows)
for i in (1, 2, 3):
    line(f"compaction {i}", [r for r in rows if r["i"] == i])
line("compaction 4+", [r for r in rows if r["i"] >= 4])
tot = lambda r: (r["sum_a"] + r["ho_a"] + r["R_a"]) / (r["sum_p"] + r["ho_p"] + r["R_p"])
q = sorted(tot(r) for r in rows)
print(f"\nper-compaction actual/predicted total: median {S.median(q):.2f}, quartiles {q[len(q)//4]:.2f}-{q[3*len(q)//4]:.2f}, within +-25%: {100*sum(1 for x in q if 0.75<=x<=1.25)/len(q):.0f}%")
A = sum(r["sum_a"] + r["ho_a"] + r["R_a"] for r in rows)
print("share of actual cost: summary %.0f%%  hand-off %.0f%%  re-read %.0f%%" % tuple(100 * sum(r[k] for r in rows) / A for k in ("sum_a", "ho_a", "R_a")))
err = {k: sum(r[k + "_a"] - r[k + "_p"] for r in rows) for k in ("sum", "ho", "R")}
print("share of the total bias (actual - predicted): summary %.0f%%  hand-off %.0f%%  re-read %.0f%%" % tuple(100 * err[k] / sum(err.values()) for k in ("sum", "ho", "R")))
m = lambda k: S.mean(r[k] for r in rows)
print(f"inputs  gamma pred {m('gamma_p'):.2f} act {m('gamma_a'):.2f} | summary output pred {m('os_p'):,.0f} act {m('os_a'):,.0f} | Lp pred {m('lp_p'):,.0f} act {m('lp_a'):,.0f} | prompt at compaction {m('P'):,.0f} | re-read calls actual {m('r_a'):.2f}")
