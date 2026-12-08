# per-arm Frontier-CS summary: python3 fc_sum.py job[,rerun_job] ...   (run in qwen_bench_probe)
import json,sys,glob,os,collections,datetime as D
PR,PW,PO=0.015,0.075,0.30
iso=lambda s:D.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def load_subs(job):
    f=f'jobs/judge_logs/{job}/judge/proxy/submissions.jsonl'   # per-job judge log (runs from 2026-12-01 on)
    fs=[f] if os.path.exists(f) else glob.glob('jobs/qf_fc*/*/verifier/submissions.jsonl')
    out={}
    for x in fs:
        for l in open(x):
            try:d=json.loads(l)
            except ValueError:continue
            out[d['submission_uuid']]=d
    return sorted(out.values(),key=lambda d:d['ts'])
def arm(jobs):
    per=collections.defaultdict(list)
    for job in jobs:
        for l in open(f'jobs/logs/{job}.proxy.jsonl'):
            try:d=json.loads(l)
            except ValueError:continue
            per[str(d.get('session'))[-36:]].append(d)
    res={}
    for job in jobs:
        subs=load_subs(job)
        for t in sorted(glob.glob(f'jobs/{job}/*__*')):
            try:j=json.load(open(t+'/result.json'))
            except Exception:continue
            pid=os.path.basename(t).split('__')[0].split('-')[-1]
            ex=(j.get('exception_info') or {}).get('exception_type')
            a,b=iso(j['started_at']),iso(j['finished_at'])
            mine=[s for s in subs if s['problem_id']==pid and a<=iso(s['ts'])<=b+60 and s['status']=='done']
            fin=[s['score'] for s in mine if s['submission_role']=='final']
            best=max([s['score'] for s in mine if s['submission_role']=='agent'] or [0])
            sess={os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)}
            cs=[d for s in sess for d in per.get(s,[]) if d.get('status')==200]
            rd=sum(d.get('cached') or 0 for d in cs);pr=sum(d.get('prompt') or 0 for d in cs)
            out=sum(d.get('output') or 0 for d in cs);rs=sum(d.get('reasoning') or 0 for d in cs)
            r=dict(job=job,ex=ex,final=fin[-1] if fin else None,best=best,nsub=len(mine),min=(b-a)/60,
                   calls=sum(d.get('kind')=='main' for d in cs),comp=sum(d.get('kind')=='summary' for d in cs),
                   cost=rd*PR/1e6+(pr-rd)*PW/1e6+out*PO/1e6,out=out,rs=rs)
            if pid not in res or (res[pid]['ex'] and not ex) or (res[pid]['calls']==0 and r['calls']>0): res[pid]=r
    return res
A={a:arm(a.split(',')) for a in sys.argv[1:]}
pids=sorted(set().union(*A.values()),key=int)
print('pid  '+'  '.join(f'{a.split(",")[0]:>34s}' for a in A))
for p in pids:
    row=[]
    for a in A:
        r=A[a].get(p)
        row.append(' '*34 if not r else f"{(r['final'] if r['final'] is not None else float('nan')):.2f}/{r['best']:.2f} c{r['comp']:>2d} {r['min']:4.0f}m ${r['cost']:.2f} {(r['ex'] or '')[:8]:8s}")
    print(f'{p:>4s} '+'  '.join(row))
for a in A:
    v=list(A[a].values()); n=len(v)
    fin=[r['final'] or 0 for r in v]
    print(f"{a}: n {n} final_mean {sum(fin)/n:.3f} best_mean {sum(r['best'] for r in v)/n:.3f} comp {sum(r['comp'] for r in v)} (>=5: {sum(r['comp']>=5 for r in v)}) "
          f"calls {sum(r['calls'] for r in v)} cost ${sum(r['cost'] for r in v):.2f} min_mean {sum(r['min'] for r in v)/n:.0f} max {max(r['min'] for r in v):.0f} "
          f"reason {sum(r['rs'] for r in v)/max(1,sum(r['out'] for r in v)):.2f} exc {sum(bool(r['ex']) for r in v)} nofinal {sum(r['final'] is None for r in v)}")
