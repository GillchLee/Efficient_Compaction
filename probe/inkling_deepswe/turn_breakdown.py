#!/usr/bin/env python3
"""Where the extra turns of the formula arm go, against the native arm on the same tasks.
    python3 turn_breakdown.py <formula jobs,comma> <native jobs,comma>
Per trial: model calls (proxy log), tool calls by type (rollout: read / edit / other), calls the runtime tracker
flagged as re-reads, and re-visits of a file already read earlier in the same session (same rule for both arms)."""
import json, sys, collections, glob, os, statistics as S
sys.path.insert(0, '.')
from optlimit import reread
import re
TEST = re.compile(r'\b(pytest|go\s+test|cargo\s+(test|build|check)|npm\s+(run\s+)?test|npx\s+(jest|vitest|tsc|mocha)|pnpm\s+\S*test|yarn\s+\S*test|vitest|jest|mocha|unittest|tox|make\s+\S*test|go\s+(build|vet)|tsc\b|python3?\s+-m\s+pytest|bun\s+test|deno\s+test)')
def load(jobs):
    res = {}
    for job in jobs.split(','):
        if not os.path.exists(f'jobs/logs/{job}.proxy.jsonl'): continue
        per = collections.defaultdict(list)
        for l in open(f'jobs/logs/{job}.proxy.jsonl'):
            try: d = json.loads(l)
            except ValueError: continue
            per[str(d.get('session'))[-36:]].append(d)
        for t in sorted(glob.glob(f'jobs/{job}/*__*')):
            try: j = json.load(open(t + '/result.json'))
            except Exception: continue
            name = json.load(open(t + '/config.json'))['task']['path'].rstrip('/').split('/')[-1]
            ex = (j.get('exception_info') or {}).get('exception_type')
            vr = (j.get('verifier_result') or {}).get('rewards') or {}
            ro = glob.glob(t + '/**/sessions/**/*.jsonl', recursive=True)
            sess = sorted({os.path.basename(x)[:-6][-36:] for x in ro})
            cs = [d for s in sess for d in per.get(s, []) if d.get('status') == 200]
            main = [d for d in cs if d.get('kind') == 'main']
            r = dict(ex=ex, reward=vr.get('reward'), turns=len(main), comp=sum(1 for d in cs if d.get('kind') == 'summary'),
                     flagged=sum(1 for d in main if d.get('reread_turn')), read=0, edit=0, other=0, revisit=0, newread=0, nopath=0, test=0)
            for f in ro:
                seen = set()
                for l in open(f):
                    try: e = json.loads(l)
                    except ValueError: continue
                    p = e.get('payload') or {}
                    if e.get('type') != 'response_item' or p.get('type') not in ('function_call', 'custom_tool_call'): continue
                    txt = p.get('arguments') or p.get('input') or ''
                    is_read, is_edit, paths = reread.classify_call(p.get('name') or '', txt, 'first')
                    cmd = reread.command_text(p.get('name') or '', txt)
                    ps = set(paths)
                    if is_edit:
                        r['edit'] += 1; seen |= ps
                    elif TEST.search(cmd): r['test'] += 1
                    elif is_read:
                        r['read'] += 1
                        if ps and ps <= seen: r['revisit'] += 1      # every file named was already read or edited in this session
                        elif ps: r['newread'] += 1
                        else: r['nopath'] += 1                       # search / listing without a file name
                        seen |= ps
                    else: r['other'] += 1
            res[name] = r
    return res
F, N = load(sys.argv[1]), load(sys.argv[2])
def table(title, keys):
    if not keys: return
    print(f"\n== {title}: {len(keys)} tasks")
    tot = lambda R, k: sum(R[t][k] for t in keys)
    print(f"{'':22s} {'formula':>9s} {'native':>9s} {'diff':>8s}  share of extra turns")
    dt = tot(F, 'turns') - tot(N, 'turns')
    for lab, k in (('model calls (turns)', 'turns'), ('  read tool calls', 'read'), ('    file read before', 'revisit'), ('    file not read before', 'newread'), ('    search/list, no file', 'nopath'), ('  edit tool calls', 'edit'), ('  test/build runs', 'test'), ('  other tool calls', 'other')):
        a, b = tot(F, k), tot(N, k)
        print(f"{lab:22s} {a:9d} {b:9d} {a-b:+8d}  {100*(a-b)/dt:5.0f}%")
    fl = tot(F, 'flagged'); comp = tot(F, 'comp')
    print(f"compactions            {comp:9d} {tot(N,'comp'):9d}")
    print(f"tracker-flagged re-reads in formula: {fl}  = {100*fl/dt:.0f}% of the {dt:+d} extra turns;  per compaction: extra turns {dt/max(comp,1):.1f}, flagged {fl/max(comp,1):.1f}")
    up = sum(1 for t in keys if F[t]['turns'] > N[t]['turns'])
    r = sorted(F[t]['turns'] / max(N[t]['turns'], 1) for t in keys)
    print(f"tasks with more turns under formula: {up}/{len(keys)};  formula/native turn ratio median {S.median(r):.2f}  quartiles {r[len(r)//4]:.2f}-{r[3*len(r)//4]:.2f}")
both = [t for t in sorted(F) if t in N]
ok = [t for t in both if not F[t]['ex'] and not N[t]['ex']]
table('both arms finished by themselves (no timeout, no error)', ok)
table('  of those: solved in both arms', [t for t in ok if F[t]['reward'] == 1 and N[t]['reward'] == 1])
table('  of those: same outcome (both solved or both failed)', [t for t in ok if F[t]['reward'] == N[t]['reward']])
table('incl. timeouts (infra errors excluded)', [t for t in both if F[t]['ex'] in (None, 'AgentTimeoutError') and N[t]['ex'] in (None, 'AgentTimeoutError')])
