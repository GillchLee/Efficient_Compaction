#!/usr/bin/env python3
"""Calibrate the re-read term R of the compaction cost from finished Codex runs (rollouts only, no model calls).

    python analysis/calib_reread.py [--prices ROW] [--virtual K] [--rule file|broad] [--natural RATE]
                                    [--jobs-dir DIR] [--write-prior NAME] <job> [<job> ...]

Run from the repository root.  Rollouts are read from <jobs-dir>/<job>/*__*/**/sessions/**/*.jsonl and the
proxy logs from <jobs-dir>/logs/<job>.proxy.jsonl (--jobs-dir default: jobs); configs/ is the repository's.

For every window that follows a compaction it counts the model calls that go back to material of an
earlier window, three ways:
  first   the runtime rule as shipped: only the first command of a script is tested (optlimit/reread.py, scan "first")
  all     every command of a script is tested (scan "all", the fixed runtime rule)
  broad   scan "all" with rule "broad" (optlimit/reread.py: + continuation reads and git status/diff before
          the window's first edit; /tmp writes are not edits)
  seen    content rule, no command parsing: a non-edit call whose output is >= 50% lines already shown in an
          earlier window (upper bound: also counts re-running the same test)
--virtual K replays sessions WITHOUT compaction (native arm) with a window boundary every K calls, which gives
the natural rate of such calls: what the agent repeats anyway.  The compaction-caused part is flagged - natural.
--write-prior NAME stores the result as configs/priors.json row NAME (copy of codex-hub plus the measured
Lp / g / summary_out / reread_* fields) so a run can load it with "prior": NAME.  --rule broad puts the broad
count (and reread_rule "broad") into the row instead of the scan-all count.
"""
import argparse, collections, glob, hashlib, json, os, re, statistics as S, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from optlimit.reread import RereadTracker, classify_call, command_text, READ_CMD, EDIT_TXT

HDR = re.compile(r"^(Chunk ID|Wall time|Process exited|Original token count|Output:)")
SPLIT = re.compile(r"&&|\|\||;|\||\n")

def read_any(name, text):
    """scan "all": is any command of the script a read (and the call not an edit)?"""
    if EDIT_TXT.search(text or ""):
        return False
    cmd = command_text(name, text or "")
    return any(READ_CMD.match(seg) for seg in SPLIT.split(cmd))

def responses(path):
    """[(kind, calls[(name, args, output)], usage)] in order; kind 'call' or 'compacted'."""
    out, calls, outs = [], [], {}
    evs = []
    for l in open(path, errors="ignore"):
        try: d = json.loads(l)
        except ValueError: continue
        evs.append(d)
    for d in evs:
        p = d.get("payload") or {}
        if p.get("type") == "function_call_output":
            outs[p.get("call_id")] = p.get("output") if isinstance(p.get("output"), str) else json.dumps(p.get("output"))
    for d in evs:
        t, p = d.get("type"), d.get("payload") or {}
        if t == "compacted":
            out.append(("compacted", [], None))
        elif t == "response_item" and p.get("type") in ("function_call", "custom_tool_call", "local_shell_call"):
            a = p.get("arguments") or p.get("input") or p.get("action") or ""
            calls.append((p.get("name") or "", a if isinstance(a, str) else json.dumps(a), outs.get(p.get("call_id"), "")))
        elif t == "token_usage_record":
            if calls:
                out.append(("call", calls, p.get("usage") or {}))
            calls = []
    return out

def cost(u, alpha, beta):
    i, c, o = u.get("input_tokens", 0), u.get("cached_input_tokens", 0), u.get("output_tokens", 0)
    return c + alpha * max(i - c, 0) + beta * o

def analyse(path, alpha, beta, virtual=0):
    rs = responses(path)
    if virtual:                                   # native replay: boundary every `virtual` model calls
        rs2, n = [], 0
        for r in rs:
            if r[0] != "call": continue
            if n and n % virtual == 0: rs2.append(("compacted", [], None))
            rs2.append(r); n += 1
        rs = rs2
    trk = {"first": RereadTracker(), "all": RereadTracker(), "broad": RereadTracker(scan="all", rule="broad")}
    seen_w, win, rows, cur = {}, 0, [], None
    def new_row(): return {"K": 0, "first": 0, "all": 0, "broad": 0, "seen": 0, "cost_all": 0.0, "out_all": 0, "pos_all": [], "first_edit": None}
    cur = new_row()
    for kind, calls, u in rs:
        if kind == "compacted":
            rows.append((win, cur)); win += 1; cur = new_row()
            for t in trk.values(): t.start_window()
            continue
        cur["K"] += 1
        hit = {"first": False, "all": False, "broad": False}
        is_edit = False
        lines = []
        for name, args, output in calls:
            r, e, _ = classify_call(name, args)
            is_edit |= e
            hit["first"] |= trk["first"].observe(None, name, args, output)
            hit["broad"] |= trk["broad"].observe(None, name, args, output)
            # scan "all": feed the tracker a call that reads anywhere in the script as a read
            if read_any(name, args) and not r:
                hit["all"] |= trk["all"].observe(None, "read", args, output)
            else:
                hit["all"] |= trk["all"].observe(None, name, args, output)
            lines += [x.strip() for x in (output or "").split("\n") if len(x.strip()) >= 12 and not HDR.match(x.strip())]
        hs = [hashlib.md5(x.encode()).digest()[:8] for x in lines]
        old = sum(1 for h in hs if seen_w.get(h, win) < win)
        if not is_edit and len(hs) >= 3 and old >= 0.5 * len(hs) and win >= 1: cur["seen"] += 1
        for h in hs: seen_w.setdefault(h, win)
        if is_edit and cur["first_edit"] is None: cur["first_edit"] = cur["K"]
        for k in hit:
            if hit[k] and win >= 1: cur[k] += 1
        if hit["all"] and win >= 1:
            cur["cost_all"] += cost(u, alpha, beta); cur["out_all"] += u.get("output_tokens", 0); cur["pos_all"].append(cur["K"])
    rows.append((win, cur))
    return [r for w, r in rows if w >= 1 and r["K"] > 0], rows[0][1]["K"]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("jobs", nargs="+"); ap.add_argument("--prices", default="inkling-2-mini-deepinfra")
    ap.add_argument("--virtual", type=int, default=0); ap.add_argument("--write-prior"); ap.add_argument("--base-prior", default="codex-hub")
    ap.add_argument("--rule", choices=["file", "broad"], default="file", help="re-read rule whose count goes into the prior (optlimit/reread.py)")
    ap.add_argument("--jobs-dir", default="jobs", help="directory that holds <job>/ and logs/<job>.proxy.jsonl")
    ap.add_argument("--natural", type=float, default=0.0, help="natural flagged calls per window turn (from a --virtual run), subtracted before writing the prior")
    a = ap.parse_args()
    pr = json.load(open(os.path.join(ROOT, "configs/prices.json")))["models"][a.prices]
    alpha, beta = pr["write"] / pr["read"], pr["output"] / pr["read"]
    wins, per_task = [], []
    for job in a.jobs:
        for t in sorted(glob.glob(os.path.join(a.jobs_dir, job, "*__*"))):
            fs = glob.glob(t + "/**/sessions/**/*.jsonl", recursive=True)
            if not fs: continue
            w, k0 = analyse(max(fs, key=os.path.getsize), alpha, beta, a.virtual)
            if not w: continue
            wins += w
            per_task.append((os.path.basename(t).split("__")[0], len(w), S.mean(x["K"] for x in w), S.mean(x["first"] for x in w), S.mean(x["all"] for x in w), S.mean(x["seen"] for x in w), S.mean(x["broad"] for x in w)))
    if not wins: print("no windows after a compaction"); return
    # real usage of the calls the runtime flagged, and the measured hand-off terms, from the proxy logs
    px = collections.Counter(); lp, so, g = [], [], []
    for job in a.jobs:
        f = os.path.join(a.jobs_dir, "logs", f"{job}.proxy.jsonl")
        if not os.path.exists(f): continue
        prev = {}
        for l in open(f):
            try: d = json.loads(l)
            except ValueError: continue
            if d.get("status") != 200: continue
            k = d.get("session")
            if d.get("kind") == "summary":
                so.append(d.get("output") or 0); px["s_in"] += d.get("prompt") or 0; px["s_unc"] += max((d.get("prompt") or 0) - (d.get("cached") or 0), 0); continue
            if d.get("kind") != "main": continue
            c = (d.get("cached") or 0) + alpha * max((d.get("prompt") or 0) - (d.get("cached") or 0), 0) + beta * (d.get("output") or 0)
            px["n"] += 1; px["cost"] += c
            if d.get("reread_turn"): px["rr"] += 1; px["rr_cost"] += c; px["rr_out"] += d.get("output") or 0
            dec = d.get("decision") or {}
            if dec.get("window_start"): lp.append((d.get("prompt") or 0) - (d.get("cached") or 0))
            elif k in prev: g.append((d.get("prompt") or 0) - prev[k])
            prev[k] = d.get("prompt") or 0
    rr_cost = px["rr_cost"] / px["rr"] if px["rr"] else 0.0
    rr_out = px["rr_out"] / px["rr"] if px["rr"] else 0.0
    m = lambda k: S.mean(x[k] for x in wins)
    K = m("K"); n_all = sum(x["all"] for x in wins)
    print(f"{'task':36s} {'win':>4s} {'K':>6s} {'first':>6s} {'all':>6s} {'seen':>6s} {'broad':>6s}")
    for r in per_task: print(f"{r[0][:36]:36s} {r[1]:4d} {r[2]:6.1f} {r[3]:6.2f} {r[4]:6.2f} {r[5]:6.2f} {r[6]:6.2f}")
    print(f"\nwindows {len(wins)}  turns/window K {K:.1f}  ({'virtual every %d calls' % a.virtual if a.virtual else 'real compactions'})")
    print(f"calls per window going back to earlier material:  first {m('first'):.2f}   all {m('all'):.2f}   seen {m('seen'):.2f}   broad {m('broad'):.2f}")
    print(f"  per window turn:                                 first {m('first')/K:.3f}  all {m('all')/K:.3f}  seen {m('seen')/K:.3f}")
    if n_all:
        pos = [p for x in wins for p in x["pos_all"]]
        print(f"position of scan-all calls: {100*sum(1 for p in pos if p<=5)/len(pos):.0f}% in turns 1-5, {100*sum(1 for p in pos if p<=10)/len(pos):.0f}% in turns 1-10")
    if px["rr"]:
        print(f"proxy log: {px['rr']} flagged calls, {rr_cost:,.0f} read units and {rr_out:.0f} output tokens each "
              f"(all main calls {px['cost']/px['n']:,.0f}); R per compaction = all {m('all'):.2f} x {rr_cost:,.0f} = {m('all')*rr_cost:,.0f} read units")
    gamma = 1 + (alpha - 1) * px["s_unc"] / px["s_in"] if px["s_in"] else None
    if gamma: print(f"summary call input: {100*px['s_unc']/px['s_in']:.0f}% uncached -> gamma {gamma:.2f}")
    if lp: print(f"hand-off: Lp median {S.median(lp):,.0f}  summary_out median {S.median(so) if so else 0:,.0f}  g mean {S.mean(g) if g else 0:,.0f} (median {S.median(g) if g else 0:,.0f})")
    fe = [x["first_edit"] for x in wins if x["first_edit"]]
    if fe: print(f"first edit of a window at turn {S.median(fe):.0f} (median), windows without an edit {100*(1-len(fe)/len(wins)):.0f}%")
    if a.write_prior:
        net = max(m(a.rule if a.rule == "broad" else "all") - a.natural * K, 0.0)
        priors = os.path.join(ROOT, "configs/priors.json"); p = json.load(open(priors)); row = dict(p["harness"][a.base_prior])
        row.update(source=f"calib_reread.py over {' '.join(a.jobs)} ({len(wins)} windows after a compaction, prices {a.prices})",
                   reread_turns=round(net, 2), reread_turn_out=round(rr_out),
                   reread_scan="all", reread_natural_rate=a.natural, **({"reread_rule": "broad"} if a.rule == "broad" else {}),
                   **({"Lp": round(S.median(lp)), "summary_out": round(S.median(so)), "g": round(S.mean(g)), "gamma": round(gamma, 2)} if lp and so and g and gamma and not a.virtual else {}),
                   _detail=f"re-read calls per compaction ({a.rule} rule): broad {m('broad'):.2f}, scan all {m('all'):.2f} (first-command rule {m('first'):.2f}, content rule {m('seen'):.2f}) at K {K:.1f} turns/window; "
                           f"natural rate {a.natural:.3f}/turn subtracted -> {net:.2f}. Lp / summary_out / g / gamma measured in the same runs; other fields copied from {a.base_prior}.")
        p["harness"][a.write_prior] = row
        json.dump(p, open(priors, "w"), indent=1, ensure_ascii=False)
        print(f"wrote configs/priors.json row {a.write_prior}: reread_turns {row['reread_turns']} reread_turn_out {row['reread_turn_out']}")
if __name__ == "__main__":
    main()
