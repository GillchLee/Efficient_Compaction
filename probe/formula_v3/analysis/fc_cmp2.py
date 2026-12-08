# Frontier-CS arms; ARMS_EXTRA env adds arms as name=job1+job2,...  Tables: all common, and tasks that ended normally in every arm.
import sys,os,math,statistics as st,json,glob
src=open('analysis_psim/fc_sum.py').read()
exec(src[:src.index('A={a:arm')])
ARMS={'none':['qf_fc_n3'],'fixed100':['qf_fc_s100'],'old broad':['qf_fc_f3'],'fixed60':['qf_fc_s60'],'fixed90':['qf_fc_s90'],'fixed110':['qf_fc_s110'],'v3':['qf_fc_q3'],'v4':['qf_fc_h3']}
# 2026-12-04: 72 more tasks (configs/fc_cmp_problems_ext.json) for fixed 100K (qf_fc_sx1..6) and v3 (qf_fc_qx1..6); rerun passes (<job>r) listed after their job so a rerun result replaces a trial that never started
for _a,_p in (('fixed100','qf_fc_sx'),('v3','qf_fc_qx'),('fixed60','qf_fc_tx')): ARMS[_a]+=[f'{_p}{k}' for k in range(1,7)]
ARMS['fixed60']=[j for j in ARMS['fixed60'] if j!='qf_fc_tx5']+['qf_fc_tx7','qf_fc_tx8','qf_fc_tx8a','qf_fc_tx8b','qf_fc_tx9']  # 12/6: qf_fc_tx5 split in two (tx5 itself was stopped at start, no results)   # 2026-12-06: fixed 60K on the extension (qf_fc_tx1..6)
ARMS={k:[x for j in v for x in (j,j+'r')] for k,v in ARMS.items()}
ARMS={k:[j for j in v if os.path.exists(f'jobs/logs/{j}.proxy.jsonl')] for k,v in ARMS.items()}; ARMS={k:v for k,v in ARMS.items() if v}
A={k:arm(v) for k,v in ARMS.items()}
A={k:{t:v for t,v in d.items() if v['ex']!='CancelledError'} for k,d in A.items()}  # 12/7: trials I stopped by hand (qf_fc_tx7 on GPU 0) are not results
def lims(jobs):
    v=[]
    for job in jobs:
        for l in open(f'jobs/logs/{job}.proxy.jsonl'):
            try:d=json.loads(l)
            except ValueError:continue
            dec=d.get('decision') or {}
            if d.get('kind')=='main' and dec.get('compact_now') and dec.get('limit'): v.append(dec['limit'])
    return v
for k in A: print(k,'finished',len(A[k]),'timeout',sum(r['ex']=='AgentTimeoutError' for r in A[k].values()),'other exc',sum(bool(r['ex']) and r['ex']!='AgentTimeoutError' for r in A[k].values()))
def table(arms,com,title,base='fixed100'):
    com=sorted(com,key=int)
    print(f'\n== {title}: {len(com)} tasks: {" ".join(com)} ==')
    if len(com)<2: return
    print(f"{'arm':10s} {'lim':>7s} {'cost$':>6s} {'vs base':>8s} {'se':>5s} {'final':>6s} {'best':>6s} {'comp':>4s} {'calls':>6s} {'$/call':>7s}")
    bt=sum(A[base][p]['cost'] for p in com)
    for a in arms:
        R=[A[a][p] for p in com]; tot=sum(r['cost'] for r in R)
        d=[A[a][p]['cost']-A[base][p]['cost'] for p in com]; se=st.pstdev(d)*math.sqrt(len(d))/bt*100
        L=lims(ARMS[a]); lim=f"{st.mean(L)/1e3:.1f}K" if L else '-'
        print(f"{a:10s} {lim:>7s} {tot:6.2f} {(tot/bt-1)*100:+7.1f}% {se:5.1f} {sum((r['final'] or 0) for r in R)/len(R):6.3f} {sum(r['best'] for r in R)/len(R):6.3f} {sum(r['comp'] for r in R):4d} {sum(r['calls'] for r in R):6d} {tot/sum(r['calls'] for r in R)*1000:7.3f}")
arms=[a for a in (os.environ.get('ARMSEL') or ','.join(A)).split(',') if a in A]
com=set.intersection(*(set(A[a]) for a in arms))
table(arms,com,'all common')
table(arms,[p for p in com if not any(A[a][p]['ex'] for a in arms)],'ended normally in every arm')
table(arms,[p for p in com if not any(A[a][p]['ex'] and A[a][p]['ex']!='AgentTimeoutError' for a in arms)],'no abnormal exit (timeouts kept)')
