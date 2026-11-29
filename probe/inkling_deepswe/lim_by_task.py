# per-task formula limit: first limit, limit at each compaction (the limit in force when the summary call came), spread
# python3 lim_by_task.py <formula_job>...
import json,sys,collections,glob,os,statistics as S
rows=[]
for job in sys.argv[1:]:
    per=collections.defaultdict(list)
    for l in open(f'jobs/logs/{job}.proxy.jsonl'):
        try:d=json.loads(l)
        except ValueError:continue
        per[str(d.get('session'))[-36:]].append(d)
    for t in sorted(glob.glob(f'jobs/{job}/*__*')):
        if not os.path.exists(t+'/result.json'): continue
        name=os.path.basename(t).split('__')[0]
        sess=sorted({os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)})
        cs=[d for s in sess for d in per.get(s,[]) if d.get('status')==200]
        lims=[];atc=[];last=None;trig=[]
        for d in cs:
            if d.get('kind')=='main':
                L=(d.get('decision') or {}).get('limit')
                if L: lims.append(L); last=(L,d.get('prompt'))
            elif d.get('kind')=='summary' and last:
                atc.append(last[0]); trig.append(d.get('prompt') or 0)
        if not lims: continue
        rows.append((name,len(atc),lims[0],atc,min(lims),max(lims),S.mean(lims),trig))
print(f"{'task':36s} comp first  min   max   mean  sd(at comp)  max/min  limit at each compaction (K)")
for name,n,first,atc,mn,mx,mean,trig in sorted(rows,key=lambda r:-r[1]):
    sd=S.pstdev(atc) if len(atc)>1 else 0
    print(f"{name[:36]:36s} {n:3d} {first/1e3:5.1f} {mn/1e3:5.1f} {mx/1e3:5.1f} {mean/1e3:5.1f} {sd/1e3:8.1f}   {mx/mn:5.2f}    "+' '.join(f"{a/1e3:.0f}" for a in atc[:22]))
al=[a for r in rows for a in r[3]]
print(f"\ntasks {len(rows)}  compactions {len(al)}  limit at compaction: mean {S.mean(al)/1e3:.1f}K median {S.median(al)/1e3:.1f}K p10 {sorted(al)[len(al)//10]/1e3:.1f}K p90 {sorted(al)[len(al)*9//10]/1e3:.1f}K min {min(al)/1e3:.1f}K max {max(al)/1e3:.1f}K")
tm=[S.mean(r[3]) for r in rows if r[3]]
print(f"per-task mean limit: min {min(tm)/1e3:.1f}K median {S.median(tm)/1e3:.1f}K max {max(tm)/1e3:.1f}K  sd across tasks {S.pstdev(tm)/1e3:.1f}K")
w=[S.pstdev(r[3]) for r in rows if len(r[3])>2]
print(f"within-task sd (tasks with 3+ compactions, n {len(w)}): median {S.median(w)/1e3:.1f}K max {max(w)/1e3:.1f}K")
print(f"first limit: {sorted(set(round(r[2]/1e3,1) for r in rows))}")
# drift: first compaction vs last
dr=[(r[3][-1]-r[3][0])/r[3][0] for r in rows if len(r[3])>2]
print(f"last vs first compaction limit: median {S.median(dr):+.0%}  up {sum(1 for x in dr if x>0.05)}  down {sum(1 for x in dr if x<-0.05)}  flat {sum(1 for x in dr if abs(x)<=0.05)}")
