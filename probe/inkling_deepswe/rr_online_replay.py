#!/usr/bin/env python3
"""Replay of online estimators of the re-read term R over finished runs (proxy logs only).
At the decision that ends window j the estimator predicts R of window j+1 (the re-reads that compaction causes).
    python3 rr_online_replay.py <job> ..."""
import json, sys, collections, statistics as S
PRIOR_R = 3.5
seqs = []
for job in sys.argv[1:]:
    ses = collections.defaultdict(list)
    for l in open(f"jobs/logs/{job}.proxy.jsonl"):
        try: d = json.loads(l)
        except ValueError: continue
        if d.get("status") == 200 and d.get("kind") in ("main", "summary"): ses[d.get("session")].append(d)
    for k, ev in ses.items():
        wins, cur, logged = [], {"n": 0, "rr": 0, "rr_cost": 0.0, "cost": 0.0, "R_logged": None, "pos": []}, None
        for d in ev:
            if d["kind"] == "summary": continue
            dec = d.get("decision") or {}
            if dec.get("window_start") and cur["n"]:
                wins.append(cur); cur = {"n": 0, "rr": 0, "rr_cost": 0.0, "cost": 0.0, "R_logged": None, "pos": []}
            c = (d.get("cached") or 0) + dec.get("alpha", 5) * max((d.get("prompt") or 0) - (d.get("cached") or 0), 0) + dec.get("beta", 20) * (d.get("output") or 0)
            cur["n"] += 1; cur["cost"] += c
            if d.get("reread_turn") and wins:      # the flag belongs to the previous call; position is close enough
                cur["rr"] += 1; cur["rr_cost"] += c; cur["pos"].append(cur["n"])
            cur["R_logged"] = dec.get("reread")
        wins.append(cur)
        if len(wins) >= 3: seqs.append(wins)
def run(name, est):
    err, rel = [], []
    for wins in seqs:
        for j in range(0, len(wins) - 2):          # decision at the end of window j predicts window j+1; last window is cut short
            pred = est(wins, j); act = wins[j + 1]["rr_cost"]
            if pred is None: continue
            err.append(pred - act); rel.append(abs(pred - act))
    A = S.mean(w[j + 1]["rr_cost"] for w in seqs for j in range(len(w) - 2))
    print(f"{name:58s} n {len(err):3d}  bias {100*S.mean(err)/A:+5.0f}%  mean abs error {100*S.mean(rel)/A:4.0f}%")
m = lambda xs: sum(xs) / len(xs) if xs else None
percall = lambda w: w["cost"] / w["n"]
def cur_impl(wins, j): return wins[j]["R_logged"]
def lag3(wins, j, prior_r=None):                    # finished windows 1..j-1 (what the proxy has when it decides)
    obs = [w["rr_cost"] for w in wins[1:j]][-3:]
    pr = (prior_r or 0) * percall(wins[j])
    if prior_r is None: return m(obs) if obs else PRIOR_R * percall(wins[j])
    return (pr + sum(obs)) / (1 + len(obs))
def live3(wins, j, n=3):                             # + the window that is ending now (its re-reads are all in)
    obs = [w["rr_cost"] for w in wins[1:j + 1]][-n:]
    return m(obs) if obs else PRIOR_R * percall(wins[j])
def live_turns(wins, j, n=3, prior=PRIOR_R):         # count from the live windows x cost of a call NOW
    obs = [w["rr"] for w in wins[1:j + 1]][-n:]
    r = m(obs) if obs else prior
    return r * percall(wins[j])
def live_rate(wins, j, n=3, prior=PRIOR_R):          # re-reads per window turn x turns of the window that is ending
    ws = wins[1:j + 1][-n:]
    if not ws: return prior * percall(wins[j])
    rate = sum(w["rr"] for w in ws) / sum(w["n"] for w in ws)
    return rate * wins[j]["n"] * percall(wins[j])
def ewma(wins, j, a=0.5):
    obs = [w["rr"] for w in wins[1:j + 1]]
    if not obs: return PRIOR_R * percall(wins[j])
    r = obs[0]
    for x in obs[1:]: r = a * x + (1 - a) * r
    return r * percall(wins[j])
print(f"sessions {len(seqs)}; actual R mean {S.mean(w[j+1]['rr_cost'] for w in seqs for j in range(len(w)-2)):,.0f} read units\n")
run("A  as run: prior 3.5 (weight 1) + last 3 finished windows", cur_impl)
run("B  calibrated prior 7.0 (weight 1) + last 3 finished", lambda w, j: lag3(w, j, 6.97))
run("C  last 3 finished windows, prior dropped", lambda w, j: lag3(w, j))
run("D  live: last 3 windows incl. the one ending now (cost)", live3)
run("E  live: last 3 counts x cost of a call in this window", live_turns)
run("F  live: same, prior 7.0 before the first observation", lambda w, j: live_turns(w, j, 3, 6.97))
run("G  live: last window only x cost of a call now", lambda w, j: live_turns(w, j, 1))
run("H  live: EWMA(0.5) of counts x cost of a call now", ewma)
run("I  live: re-reads per turn (last 3) x this window's turns x cost", live_rate)
# how early in a window are its re-reads known?
pos = [p / w["n"] for s in seqs for w in s[1:] for p in w["pos"] if w["n"] >= 10]
print(f"\nre-reads of a window seen by 25% / 50% / 75% of its turns: {100*sum(1 for p in pos if p<=.25)/len(pos):.0f}% / {100*sum(1 for p in pos if p<=.5)/len(pos):.0f}% / {100*sum(1 for p in pos if p<=.75)/len(pos):.0f}%")
r = [w["rr"] for s in seqs for w in s[1:-1]]
print(f"re-read calls per window: mean {S.mean(r):.2f}, sd {S.pstdev(r):.2f}; lag-1 correlation within a session {S.correlation([w['rr'] for s in seqs for w in s[1:-2]], [w['rr'] for s in seqs for w in s[2:-1]]):.2f}")
