# formula vs native per task: python3 cmp_arms.py <formula_job>[,<job>...] <native_job>[,<job>...]
# cost with the DeepInfra Inkling prices (read 0.015, write 0.075, output 0.30 $/M); all proxy calls of the trial's sessions
import json,sys,collections,glob,os,datetime as D
PR,PW,PO=0.015,0.075,0.30
f=lambda s:D.datetime.fromisoformat(s.replace('Z','+00:00'))
def load(jobs):
    res={}
    for job in jobs.split(','):
        per=collections.defaultdict(list)
        for l in open(f'jobs/logs/{job}.proxy.jsonl'):
            try:d=json.loads(l)
            except ValueError:continue
            per[str(d.get('session'))[-36:]].append(d)
        for t in sorted(glob.glob(f'jobs/{job}/*__*')):
            try: j=json.load(open(t+'/result.json')); name=json.load(open(t+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
            except Exception: continue
            ex=(j.get('exception_info') or {}).get('exception_type')
            vr=(j.get('verifier_result') or {}).get('rewards') or {}
            sess=sorted({os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)})
            cs=[d for s in sess for d in per.get(s,[]) if d.get('status')==200]
            rd=sum(d.get('cached') or 0 for d in cs); pr=sum(d.get('prompt') or 0 for d in cs); out=sum(d.get('output') or 0 for d in cs)
            wr=pr-rd
            res[name]=dict(job=job,ex=ex,reward=vr.get('reward'),f2p=(vr.get('f2p_passed'),vr.get('f2p_total')),partial=vr.get('partial'),
                min=(f(j['finished_at'])-f(j['started_at'])).total_seconds()/60,
                turns=sum(1 for d in cs if d.get('kind')=='main'),comp=sum(1 for d in cs if d.get('kind')=='summary'),
                read=rd*PR/1e6,write=wr*PW/1e6,out=out*PO/1e6,keys=sorted(vr))
            res[name]['cost']=res[name]['read']+res[name]['write']+res[name]['out']
    return res
if __name__=='__main__':
    F,N=load(sys.argv[1]),load(sys.argv[2])
    skip=lambda r: r['ex'] and r['ex']!='AgentTimeoutError'
    tier=os.environ.get('TIER')   # S25 | S50 | S99 | first14 from configs/deepswe_tiers.json
    T=set(json.load(open('configs/deepswe_tiers.json'))[tier]) if tier else None
    if T is not None:
        F={k:v for k,v in F.items() if k in T}; N={k:v for k,v in N.items() if k in T}
        print(f"tier {tier}: {len(T)} tasks, formula done {len(F)}, native done {len(N)}")
    both=[k for k in sorted(F) if k in N and not skip(F[k]) and not skip(N[k])]
    print(f"{'task':34s} | {'formula':^44s} | {'native':^44s}")
    print(f"{'':34s} | rew  f2p      comp turns  min   cost$ | rew  f2p      comp turns  min   cost$")
    for k in both:
        s=''
        for r in (F[k],N[k]):
            fp='%s/%s'%r['f2p'] if r['f2p'][1] else '-'
            s+=f" | {str(r['reward'])[:3]:4s} {fp:8s} {r['comp']:4d} {r['turns']:5d} {r['min']:4.0f} {r['cost']:7.3f}"
        print(f"{k[:34]:34s}{s}")
    def tot(R,key): return sum(R[k][key] for k in both)
    for nm,R in (('formula',F),('native',N)):
        c=tot(R,'cost'); t=tot(R,'turns')
        fr=[R[k]['f2p'][0]/R[k]['f2p'][1] for k in both if R[k]['f2p'][1]]
        print(f"{nm:8s} n {len(both)} solved {sum(1 for k in both if R[k]['reward']==1)} mean_f2p {sum(fr)/max(len(fr),1):.3f} comp {tot(R,'comp')} turns {t} min {tot(R,'min'):.0f} cost ${c:.2f} "
              f"(read {tot(R,'read')/c:.1%} write {tot(R,'write')/c:.1%} out {tot(R,'out')/c:.1%}) $/turn {c/t*1000:.3f}m  timeouts {sum(1 for k in both if R[k]['ex'])}")
    print('excluded (infra error or missing in one arm):',[k for k in sorted(set(F)|set(N)) if k not in both])
    print('verifier keys:',F[both[0]]['keys'] if both else None)
