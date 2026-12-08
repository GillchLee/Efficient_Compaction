# 2026-12-08 (user: on DeepSWE, when v3 costs more than fixed 100K / 90K on a task, is its pass rate higher?)
#   $PY analysis_psim/cost_vs_pass.py
import os,sys,io,contextlib,statistics as st,math,random
os.environ['NEED']='v3'; g={'__name__':'x'}
with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/cmp_v2.py').read(),g)
A,common=g['A'],g['common']
def sp(a,b):
    def rk(v):
        o=sorted(range(len(v)),key=lambda i:v[i]); r=[0]*len(v)
        for j,i in enumerate(o): r[i]=j
        return r
    x,y=rk(a),rk(b); mx=st.mean(x); my=st.mean(y)
    return sum((p-mx)*(q-my) for p,q in zip(x,y))/math.sqrt(sum((p-mx)**2 for p in x)*sum((q-my)**2 for q in y))
for base in ('fixed100','fixed90'):
    T=[(n,math.log(A['v3'][n]['cost']/A[base][n]['cost']),A['v3'][n]['f2p']-A[base][n]['f2p'],A['v3'][n],A[base][n]) for n in common]
    print(f'\nv3 vs {base}: {len(T)} tasks;  Spearman(log cost ratio, f2p difference) {sp([t[1] for t in T],[t[2] for t in T]):+.2f}')
    print('  group                         n   v3 cost  base cost   v3 f2p  base f2p   diff (se)     v3 solved  base solved  only v3 / only base   timeouts v3/base  calls v3/base')
    def row(lab,v):
        if not v: return
        d=[t[2] for t in v]; se=st.pstdev(d)/math.sqrt(len(d)) if len(d)>1 else 0
        print(f'  {lab:28s} {len(v):3d} {sum(t[3]["cost"] for t in v):8.2f} {sum(t[4]["cost"] for t in v):10.2f} {st.mean(t[3]["f2p"] for t in v):8.3f} {st.mean(t[4]["f2p"] for t in v):9.3f} {st.mean(d):+7.3f} ({se:.3f}) {sum(t[3]["solved"] for t in v):9d} {sum(t[4]["solved"] for t in v):12d} {sum(t[3]["solved"] and not t[4]["solved"] for t in v):9d} / {sum(t[4]["solved"] and not t[3]["solved"] for t in v):<9d} {sum(t[3]["to"] for t in v):6d}/{sum(t[4]["to"] for t in v):<6d} {sum(t[3]["calls"] for t in v):7d}/{sum(t[4]["calls"] for t in v)}')
    row('v3 dearer by >25%',[t for t in T if t[1]>math.log(1.25)])
    row('v3 dearer by 5-25%',[t for t in T if math.log(1.05)<t[1]<=math.log(1.25)])
    row('within +-5%',[t for t in T if abs(t[1])<=math.log(1.05)])
    row('v3 cheaper by 5-25%',[t for t in T if -math.log(1.25)<=t[1]<-math.log(1.05)])
    row('v3 cheaper by >25%',[t for t in T if t[1]<-math.log(1.25)])
    row('all v3 dearer',[t for t in T if t[1]>0]); row('all v3 cheaper',[t for t in T if t[1]<=0])
    nt=[t for t in T if not t[3]['to'] and not t[4]['to']]
    print(f'  without timeouts ({len(nt)}): Spearman {sp([t[1] for t in nt],[t[2] for t in nt]):+.2f}');
    row('  v3 dearer',[t for t in nt if t[1]>0]); row('  v3 cheaper',[t for t in nt if t[1]<=0])
# same question between the two fixed arms, as a yardstick for run-to-run association
T=[(math.log(A['fixed90'][n]['cost']/A['fixed100'][n]['cost']),A['fixed90'][n]['f2p']-A['fixed100'][n]['f2p']) for n in common]
print(f'\nyardstick fixed90 vs fixed100: Spearman(log cost ratio, f2p difference) {sp([t[0] for t in T],[t[1] for t in T]):+.2f}')
