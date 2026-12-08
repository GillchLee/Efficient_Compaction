# DeepSWE arm comparison including fixed 110K (qf_cmp_v*) and formula v2 (qf_cmp_p*).  run from qwen_bench_probe.
# NEED=arm1,arm2 restricts the common-task set to tasks finished in those arms plus all older arms (default: fixed110).
import json,glob,os,collections,statistics as st,math,sys
PR,PW,PO=0.015,0.075,0.30
rr=lambda p:[p+s for s in ('','r')]
ARMS=dict(native=['qf_cmp_n1','qf_cmp_n2','qf_cmp_n2r'],
          fixed61=['qf_cmp_xa','qf_cmp_xar','qf_cmp_xb','qf_cmp_xbr','qf_cmp_xc1','qf_cmp_xc1r','qf_cmp_xc2','qf_cmp_xc2r','qf_cmp_xd','qf_cmp_xdr'],
          fixed80=['qf_cmp_ya','qf_cmp_yar','qf_cmp_yb','qf_cmp_ybr','qf_cmp_yc1','qf_cmp_yc1r','qf_cmp_yc2','qf_cmp_yc2r','qf_cmp_yd','qf_cmp_ydr'],
          fixed90=['qf_cmp_k2','qf_cmp_k2r','qf_cmp_k3a','qf_cmp_k3ar','qf_cmp_k3b','qf_cmp_k3br'],
          fixed100=['qf_cmp_w2','qf_cmp_w2r','qf_cmp_w3a','qf_cmp_w3ar','qf_cmp_w3b','qf_cmp_w3br'],
          fixed110=[x for k in range(1,8) for x in rr('qf_cmp_v%d'%k)]+[x for k in range(1,4) for x in rr('qf_cmp_vs%d'%k)],
          formula=['qf_cmp_f2','qf_cmp_f3','qf_cmp_f3r'],
          live=[x for k in range(1,8) for x in rr('qf_cmp_m%d'%k)],
          broad=['qf_cmp_g2','qf_cmp_g2r','qf_cmp_g3a','qf_cmp_g3ar','qf_cmp_g3b','qf_cmp_g3br'],
          v2=[x for k in range(1,8) for x in rr('qf_cmp_p%d'%k)],
          v3=[x for k in range(1,8) for x in rr('qf_cmp_q%d'%k)]+[x for k in range(1,4) for x in rr('qf_cmp_qs%d'%k)]+[x for k in range(1,6) for x in rr('qf_cmp_qt%d'%k)]+[x for k in range(1,3) for x in rr('qf_cmp_qu%d'%k)],
          v4=[x for k in range(1,8) for x in rr('qf_cmp_h%d'%k)]+[x for k in range(1,4) for x in rr('qf_cmp_hs%d'%k)],
          v5=rr('qf_cmp_w1')+[x for k in range(1,4) for x in rr('qf_cmp_vq%d'%k)])
def load(jobs):
    res={}
    for job in jobs:
        if not os.path.exists(f'jobs/logs/{job}.proxy.jsonl'): continue
        per=collections.defaultdict(list)
        for l in open(f'jobs/logs/{job}.proxy.jsonl'):
            try:d=json.loads(l)
            except ValueError:continue
            per[str(d.get('session'))[-36:]].append(d)
        for t in sorted(glob.glob(f'jobs/{job}/*__*')):
            try:j=json.load(open(t+'/result.json'));name=json.load(open(t+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
            except Exception:continue
            ex=(j.get('exception_info') or {}).get('exception_type')
            if ex and ex!='AgentTimeoutError': continue
            vr=(j.get('verifier_result') or {}).get('rewards') or {}
            sess={os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)}
            cs=[d for s in sess for d in per.get(s,[]) if d.get('status')==200]
            if not cs: continue
            main=[d for d in cs if d.get('kind')=='main']
            lim=[(d.get('decision') or {}).get('limit') for d in main if (d.get('decision') or {}).get('compact_now')]
            rd=sum(d.get('cached') or 0 for d in cs);pr=sum(d.get('prompt') or 0 for d in cs);out=sum(d.get('output') or 0 for d in cs)
            f2p,tot=vr.get('f2p_passed'),vr.get('f2p_total')
            res[name]=dict(solved=vr.get('reward')==1,f2p=0.0 if ex else (f2p/tot if tot else (vr.get('reward') or 0)),to=bool(ex),
                           cost=(rd*PR+(pr-rd)*PW+out*PO)/1e6,calls=len(main),comp=sum(d.get('kind')=='summary' for d in cs),lims=[x for x in lim if x])
    return res
A={k:load(v) for k,v in ARMS.items()}
print('tasks per arm:',{k:len(v) for k,v in A.items()})
need=os.environ.get('NEED','fixed110').split(',')
older=[a for a in ARMS if a not in ('fixed110','v2','v3','v4','v5')]
arms=older+need
common=sorted(set.intersection(*(set(A[a]) for a in arms)))
def table(names,title,base='fixed90'):
    print(f'\n== {title}: {len(names)} tasks ==')
    if not names: return
    print(f"{'arm':9s} {'lim':>7s} {'sd':>6s} {'total$':>7s} {'vs90':>7s} {'se':>5s} {'solv':>4s} {'f2p':>5s} {'TO':>3s} {'comp':>4s} {'calls':>6s}")
    rows=[]
    for k in arms:
        R=[A[k][n] for n in names]; tot=sum(x['cost'] for x in R)
        d=[A[k][n]['cost']-A[base][n]['cost'] for n in names]; bt=sum(A[base][n]['cost'] for n in names)
        se=st.pstdev(d)*math.sqrt(len(d))/bt*100 if len(d)>1 else 0
        tl=[st.mean(x['lims']) for x in R if x['lims']]
        rows.append((tot,k,tl,se,R,bt))
    for tot,k,tl,se,R,bt in sorted(rows):
        lim=f"{st.mean(tl)/1e3:.1f}K" if tl else '-'; sd=f"{st.pstdev(tl)/1e3:.1f}K" if len(tl)>1 else '-'
        print(f"{k:9s} {lim:>7s} {sd:>6s} {tot:7.2f} {(tot/bt-1)*100:+6.1f}% {se:5.1f} {sum(x['solved'] for x in R):4d} {sum(x['f2p'] for x in R)/len(R):.3f} {sum(x['to'] for x in R):3d} {sum(x['comp'] for x in R):4d} {sum(x['calls'] for x in R):6d}")
table(common,'all common')
nt=[n for n in common if not any(A[a][n]['to'] for a in arms)]
table(nt,'no timeout in any arm')
