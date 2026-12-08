# 2026-12-04: replay on v3 logs - session growth estimate shrunk toward the pooled outcome with an in-run measured slope.
#   x = log g_hat at a compaction, y = log growth of the window that followed (known when that window ends);
#   pooled over sessions, causal (only pairs finished before the decision):  log g_used = mean_y + rho (x - mean_x),
#   target = mean_y + slope (x - mean_x), slope clipped to [0, 1];  log g_used = x + n/(W0+n) (target - x).
#   $PY analysis_psim/g_shrink.py fc|dsw [W0=10]        run from qwen_bench_probe
import os,sys,io,json,contextlib,collections,statistics as st,math
from dataclasses import replace
sys.path.insert(0,os.getcwd()); B=sys.argv[1]; W0=float(sys.argv[2]) if len(sys.argv)>2 else 10.0
from optlimit.controller import LimitController,config_from_spec
from optlimit.cost_model import Params,best_threshold
g={'__name__':'x'}
if B=='dsw': os.environ['NEED']='v3'
with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/fc_cmp2.py' if B=='fc' else 'analysis_psim/cmp_v2.py').read(),g)
ARMS=g['ARMS']; D=[]
for job in ARMS['v3']:
    p=f'jobs/logs/{job}.proxy.jsonl'
    if not os.path.exists(p): continue
    per=collections.defaultdict(list)
    for l in open(p):
        try:d=json.loads(l)
        except ValueError:continue
        if d.get('status')==200 and d.get('kind') in ('main','summary') and d.get('prompt'): per[d.get('session')].append(d)
    for sid,S in per.items():
        W=[];cur=[]
        for d in S:
            if d['kind']=='summary': W.append(cur);cur=[]
            else: cur.append(d)
        W.append(cur)
        for i in range(len(W)-1):
            M,N=W[i],W[i+1]; dec=(M[-1].get('decision') or {}) if M else {}
            if dec.get('reread_turns') is None or not dec.get('g_hat'): continue
            gn=(N[-1]['prompt']-N[0]['prompt'])/(len(N)-1) if len(N)>=6 else None
            D.append(dict(dec,ts=M[-1]['ts'],y=(math.log(gn) if gn and gn>0 else None),t_end=(N[-1]['ts'] if N else M[-1]['ts']),sid=sid,w=i))
D.sort(key=lambda d:d['ts'])
pairs=sorted([d for d in D if d['y'] is not None],key=lambda d:d['t_end'])
def used(d):
    P=[(math.log(q['g_hat']),q['y']) for q in pairs if q['t_end']<d['ts'] and q['sid']!=d['sid'] or (q['t_end']<d['ts'] and q['sid']==d['sid'])]
    x=math.log(d['g_hat']); n=len(P)
    if n<2: return d['g_hat'],1.0,n
    mx=st.mean(a for a,b in P); my=st.mean(b for a,b in P); sxx=sum((a-mx)**2 for a,b in P); sxy=sum((a-mx)*(b-my) for a,b in P)
    sl=min(max(sxy/sxx,0.0),1.0) if sxx>1e-9 else 1.0; lam=n/(W0+n)
    return math.exp(x+lam*(my+sl*(x-mx)-x)),sl,n      # same rule as var_gshrink.py
for d in D: d['g_new'],d['rho'],d['np']=used(d)
E=[d for d in D if d['y'] is not None]
rms=lambda v:math.sqrt(st.mean(a*a for a in v))
c0=st.median(d['y'] for d in E)
print(f'{B}: {len(D)} compactions, {len(E)} with a next window >= 6 turns;  W0 {W0}')
print(f'  rms log error of the growth forecast: v3 g_hat {rms([math.log(d["g_hat"])-d["y"] for d in E]):.3f}   shrunk {rms([math.log(d["g_new"])-d["y"] for d in E]):.3f}   one constant known afterwards {rms([c0-d["y"] for d in E]):.3f}')
print(f'  mean log bias: v3 {st.mean(math.log(d["g_hat"])-d["y"] for d in E):+.3f}  shrunk {st.mean(math.log(d["g_new"])-d["y"] for d in E):+.3f};  slope rho at the end {D[-1]["rho"]:.2f}, after 25% of the run {D[len(D)//4]["rho"]:.2f}, after 10% {D[len(D)//10]["rho"]:.2f}')
spec=json.load(open(f'jobs/logs/{ARMS["v3"][0]}.proxy-spec.json')); spec.pop('reread_pool_file',None); spec['reread_pool']=False
cfg=config_from_spec(spec); ctl=LimitController(cfg)
def Ls(d,gh,r=None):
    p=Params(L0=d['L0'],Lp=d['Lp'],g=gh,alpha=cfg.alpha,beta=cfg.beta,phi=cfg.phi,m=cfg.m,gamma=d['gamma'],summary_out=d['summary_out'],summary_fixed=cfg.summary_fixed)
    return min(best_threshold(replace(p,summary_fixed=p.summary_fixed+ctl.productive_charge(p,d['reread_turns'] if r is None else r))),cfg.limit_max or 1e9)
def J(L,S,gr,gp,r,so,gam=4.7,a=5.0,b=20.0,TO=346.0):
    P=S; W=0.0; K=0; ri=int(round(r))
    while True:
        dg=gr if K<ri else gp
        W+=P+(a-1)*dg+b*TO; K+=1
        if P+dg>=L: break
        P+=dg
    W+=gam*P+b*so+(a-1)*so
    return W/(K-r) if K>r+1 else float('inf')
kw=dict(S=15000,gr=1520,gp=1340,r=18,so=6000) if B=='dsw' else dict(S=12600,gr=3860,gp=2520,r=4,so=3300)
jmin=min(J(L,**kw) for L in range(30000,200001,500)); c=lambda L:100*(J(L,**kw)/jmin-1)
def own_world(d,L):
    """cost of limit L in a world whose growth is this compaction's realised next-window growth (others as the benchmark's)"""
    if d['y'] is None: return None
    gy=math.exp(d['y']); k=dict(kw,gr=gy*kw['gr']/kw['gp'],gp=gy); jm=min(J(l,**k) for l in range(20000,260001,1000)); return 100*(J(L,**k)/jm-1)
rfin=st.mean(d['reread_turns'] for d in D[len(D)//2:])
for lab,fn in (('v3 as run',lambda d:d['limit']),('v3 recomputed',lambda d:Ls(d,d['g_hat'])),('shrunk g',lambda d:Ls(d,d['g_new'])),
               ('shrunk g + r as after warm-up',lambda d:Ls(d,d['g_new'],max(d['reread_turns'],rfin))),('one limit = mean of v3',lambda d:st.mean(x['limit'] for x in D))):
    L=[fn(d) for d in D]; ow=[own_world(d,l) for d,l in zip(D,L)]; ow=[x for x in ow if x is not None and math.isfinite(x)]
    print(f'  {lab:30s} limit mean {st.mean(L)/1e3:5.1f}K sd {st.pstdev(L)/1e3:4.1f}K  <{"70" if B=="dsw" else "45"}K {100*st.mean(l<(70e3 if B=="dsw" else 45e3) for l in L):3.0f}%   cost, one world for all {st.mean(c(l) for l in L):+5.2f}%   cost, each window in the world of its own realised growth {st.mean(ow):+5.2f}% (median {st.median(ow):+.2f}%)')
