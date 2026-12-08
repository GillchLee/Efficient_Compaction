# 2026-12-07 (user): why is the adaptive arm dearer than the BEST fixed limit?  detailed split, both benchmarks.
#   $PY analysis_psim/why_dearer.py fc|dsw [arm=v3] [best=fixed60|fixed100]
# tasks: common to the arm, the best fixed and the other fixed arms used for the dose-response; trials with an
# exception other than a timeout are left out.
import os,sys,io,json,glob,contextlib,collections,statistics as st,math,random
B=sys.argv[1]; X=sys.argv[2] if len(sys.argv)>2 else 'v3'
PR,PW,PO=0.015e-6,0.075e-6,0.30e-6
g={'__name__':'x'}; av=sys.argv; sys.argv=av[:1]
if B=='fc':
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/fc_cmp2.py').read(),g)
    BEST=av[3] if len(av)>3 else 'fixed60'; FIX={'fixed60':60e3,'fixed100':100e3}; R=4
else:
    os.environ['NEED']='v3'
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/cmp_v2.py').read(),g)
    BEST=av[3] if len(av)>3 else 'fixed100'; FIX={'fixed61':61e3,'fixed80':80e3,'fixed90':90e3,'fixed100':100e3}; R=18
ARMS=g['ARMS']
def load(jobs):
    res={}
    for job in jobs:
        p=f'jobs/logs/{job}.proxy.jsonl'
        if not os.path.exists(p): continue
        per=collections.defaultdict(list)
        for l in open(p):
            try:d=json.loads(l)
            except ValueError:continue
            per[str(d.get('session'))[-36:]].append(d)
        for t in sorted(glob.glob(f'jobs/{job}/*__*')):
            try:j=json.load(open(t+'/result.json'));name=json.load(open(t+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
            except Exception:continue
            ex=(j.get('exception_info') or {}).get('exception_type')
            if ex and ex!='AgentTimeoutError': continue
            sess={os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)}
            cs=sorted([d for s in sess for d in per.get(s,[]) if d.get('status')==200 and d.get('kind') in ('main','summary') and d.get('prompt')],key=lambda d:d['ts'])
            if cs: res[name]=dict(to=bool(ex),cs=cs)
    return res
def c3(d):
    rd=d.get('cached') or 0; return rd*PR,(d['prompt']-rd)*PW,(d.get('output') or 0)*PO
def stats(cs):
    S=collections.Counter(); W=[];cur=[]
    for d in cs:
        r,u,o=c3(d); S['read']+=r;S['unc']+=u;S['out']+=o
        if d['kind']=='summary': S['comp']+=1;S['c_sum']+=r+u+o;W.append(cur);cur=[]
        else:
            S['calls']+=1; S['c_main']+=r+u+o; S['out_tok']+=d.get('output') or 0; S['flag']+=bool(d.get('reread_turn')); cur.append(d)
    W.append(cur); S['cost']=S['read']+S['unc']+S['out']
    S['c_w0']=sum(sum(c3(d)) for d in W[0]); S['calls_w0']=len(W[0])
    S['c_later']=S['c_main']-S['c_w0']; S['calls_later']=S['calls']-S['calls_w0']
    S['c_first15']=sum(sum(c3(d)) for M in W[1:] for d in M[:15]); S['calls_first15']=sum(len(M[:15]) for M in W[1:])
    at=[M[-1]['prompt'] for M in W[:-1] if M]; S['_at']=at
    S['_K']=[len(M) for M in W[:-1]]; S['_start']=[M[0]['prompt'] for M in W[1:] if M]
    S['prod']=S['calls']-R*S['comp']
    return S
need=[X,BEST]+[a for a in FIX if a!=BEST]
A={a:load(ARMS[a]) for a in need}
com=sorted(set.intersection(*[set(A[a]) for a in need]))
T={a:{t:stats(A[a][t]['cs']) for t in com} for a in need}
ok=[t for t in com if not any(A[a][t]['to'] for a in (X,BEST))]
def boot(names,fn,n=1000,seed=0):
    rnd=random.Random(seed); v=[]
    for _ in range(n):
        s=[names[rnd.randrange(len(names))] for _ in names]; v.append(fn(s))
    m=st.mean(v); return math.sqrt(sum((x-m)**2 for x in v)/(len(v)-1))
def tot(a,names,k): return sum(T[a][t][k] for t in names)
def part(names,title):
    b=tot(BEST,names,'cost'); x=tot(X,names,'cost'); se=boot(names,lambda s:100*(tot(X,s,'cost')/tot(BEST,s,'cost')-1))
    print(f'\n=== {title}: {len(names)} tasks ===  {BEST} ${b:.2f}, {X} ${x:.2f}: {100*(x/b-1):+.1f}% (se {se:.1f})')
    print(f'  {"":36s}{BEST:>10s}{X:>10s}{"diff":>8s}  points of {BEST} cost (se)')
    def row(lab,k):
        bb,xx=tot(BEST,names,k),tot(X,names,k); se=boot(names,lambda s:100*(tot(X,s,k)-tot(BEST,s,k))/tot(BEST,s,'cost'),300)
        print(f'  {lab:36s}{bb:10.3f}{xx:10.3f}{100*(xx/bb-1) if bb else 0:+7.1f}%  {100*(xx-bb)/b:+6.2f} ({se:.2f})')
    def cnt(lab,k):
        bb,xx=tot(BEST,names,k),tot(X,names,k); print(f'  {lab:36s}{bb:10.0f}{xx:10.0f}{100*(xx/bb-1) if bb else 0:+7.1f}%')
    print(' price component'); row('cached read (rent)','read'); row('uncached input','unc'); row('output','out')
    print(' call type / position'); row('summary calls','c_sum'); row('main calls, window 0','c_w0'); row('main calls, later windows','c_later'); row('  of which first 15 after compaction','c_first15')
    print(' counts'); cnt('compactions','comp'); cnt('main calls','calls'); cnt('  window 0','calls_w0'); cnt('  later windows','calls_later'); cnt('flagged re-read calls','flag'); cnt(f'productive calls (calls - {R} x comp)','prod'); cnt('output tokens','out_tok')
    # calls x price split of the main-call gap, and per productive call
    bc,xc=tot(BEST,names,'calls'),tot(X,names,'calls'); bm,xm=tot(BEST,names,'c_main'),tot(X,names,'c_main')
    print(f' main-call gap = more calls {100*(xc-bc)*(bm/bc)/b:+.2f} points + price per call {100*xc*(xm/xc-bm/bc)/b:+.2f} points')
    bp,xp=tot(BEST,names,'prod'),tot(X,names,'prod')
    se=boot(names,lambda s:100*((tot(X,s,'cost')/tot(X,s,'prod'))/(tot(BEST,s,'cost')/tot(BEST,s,'prod'))-1))
    print(f' cost per productive call: {BEST} {1e3*b/bp:.3f}m  {X} {1e3*x/xp:.3f}m  {100*((x/xp)/(b/bp)-1):+.1f}% (se {se:.1f});  per main call {1e3*bm/bc:.3f}m vs {1e3*xm/xc:.3f}m ({100*((xm/xc)/(bm/bc)-1):+.1f}%)')
    for k,lab in (('read','rent'),('unc','uncached'),('out','output')):
        print(f'    {lab:9s} per productive call {1e3*tot(BEST,names,k)/bp:.3f}m vs {1e3*tot(X,names,k)/xp:.3f}m ({100*((tot(X,names,k)/xp)/(tot(BEST,names,k)/bp)-1):+.1f}%)')
part(com,'all common tasks (timeouts kept)'); part(ok,f'normal end in {X} and {BEST}')
# ---- the limits the arm used
LB=FIX[BEST]
at=[(i,p,t) for t in com for i,p in enumerate(T[X][t]['_at'])]
print(f'\n=== limits used by {X} ({len(at)} compactions on {len(com)} tasks; best fixed {LB/1e3:.0f}K) ===')
def q(v): v=sorted(v); return f'mean {st.mean(v)/1e3:.1f}K median {v[len(v)//2]/1e3:.1f}K p10 {v[len(v)//10]/1e3:.1f}K p90 {v[9*len(v)//10]/1e3:.1f}K'
for lab,sel in (('1st compaction',lambda i:i==0),('2nd',lambda i:i==1),('3rd-5th',lambda i:2<=i<=4),('6th+',lambda i:i>=5)):
    v=[p for i,p,t in at if sel(i)]
    if v: print(f'  {lab:15s} n {len(v):4d}  {q(v)}   below {LB/1e3:.0f}K-10K: {100*sum(p<LB-10e3 for p in v)/len(v):.0f}%  within +-10K: {100*sum(abs(p-LB)<=10e3 for p in v)/len(v):.0f}%  above +10K: {100*sum(p>LB+10e3 for p in v)/len(v):.0f}%')
pm=[st.mean(T[X][t]['_at']) for t in com if T[X][t]['_at']]; ps=[st.pstdev(T[X][t]['_at']) for t in com if len(T[X][t]['_at'])>=2]
print(f'  per task: mean limit {q(pm)};  within-task sd mean {st.mean(ps)/1e3:.1f}K;  between-task sd of the mean {st.pstdev(pm)/1e3:.1f}K')
# ---- dose-response from the fixed arms: what would a fixed limit at the arm's own level cost?
fx=sorted(FIX,key=FIX.get)
def interp(t,L):
    """log cost of task t at a fixed limit L, piecewise linear in L between the fixed arms (flat outside)"""
    xs=[FIX[a] for a in fx]; ys=[math.log(T[a][t]['cost']) for a in fx]
    if L<=xs[0]: return ys[0]
    if L>=xs[-1]: return ys[-1]
    for i in range(len(xs)-1):
        if xs[i]<=L<=xs[i+1]: return ys[i]+(ys[i+1]-ys[i])*(L-xs[i])/(xs[i+1]-xs[i])
print(f'\n=== fixed arms as a dose-response ({len(com)} tasks, total cost vs {BEST}) ===')
for a in fx: print(f'  {a:9s} {100*(tot(a,com,"cost")/tot(BEST,com,"cost")-1):+6.1f}% (se {boot(com,lambda s:100*(tot(a,s,"cost")/tot(BEST,s,"cost")-1),300):.1f})   compactions {tot(a,com,"comp"):.0f}  calls {tot(a,com,"calls"):.0f}  $/prod call {1e3*tot(a,com,"cost")/tot(a,com,"prod"):.3f}m')
wl=[t for t in com if T[X][t]['_at']]
def lev(s): return 100*(sum(math.exp(interp(t,st.mean(T[X][t]['_at']))) for t in s)/sum(T[BEST][t]['cost'] for t in s)-1)
def lev_each(s): return 100*(sum(math.exp(st.mean(interp(t,p) for p in T[X][t]['_at'])) for t in s)/sum(T[BEST][t]['cost'] for t in s)-1)
def act(s): return 100*(tot(X,s,'cost')/tot(BEST,s,'cost')-1)
print(f'  tasks where {X} compacted: {len(wl)}.  {X} actual {act(wl):+.1f}% (se {boot(wl,act,300):.1f})')
print(f'    a fixed limit at each task\'s own mean {X} limit (interpolated): {lev(wl):+.1f}% (se {boot(wl,lev,300):.1f})   -> level effect')
print(f'    each window at its own limit (mean of interpolated log costs):   {lev_each(wl):+.1f}%   -> level + spread')
print(f'    rest (actual - level+spread): {act(wl)-lev_each(wl):+.1f} points (se {boot(wl,lambda s:act(s)-lev_each(s),300):.1f})   -> not explained by where the limit was')
nc=[t for t in com if not T[X][t]['_at']]
if nc: print(f'  tasks where {X} never compacted: {len(nc)}: {X} vs {BEST} {act(nc):+.1f}%  (compactions under {BEST}: {tot(BEST,nc,"comp"):.0f})')
# ---- by how the arm's limit compares with the best fixed, per task
print(f'\n=== tasks by {X} mean limit relative to {LB/1e3:.0f}K ===')
for lab,sel in ((f'below {LB/1e3-10:.0f}K',lambda m:m<LB-10e3),('within +-10K',lambda m:abs(m-LB)<=10e3),(f'above {LB/1e3+10:.0f}K',lambda m:m>LB+10e3)):
    s=[t for t in wl if sel(st.mean(T[X][t]['_at']))]
    if len(s)>=3: print(f'  {lab:14s} {len(s):3d} tasks: {X} vs {BEST} {act(s):+6.1f}% (se {boot(s,act,300):.1f});  compactions {tot(BEST,s,"comp"):.0f} vs {tot(X,s,"comp"):.0f};  calls {tot(BEST,s,"calls"):.0f} vs {tot(X,s,"calls"):.0f};  timeouts {sum(A[BEST][t]["to"] for t in s)} vs {sum(A[X][t]["to"] for t in s)}')
# ---- run-to-run noise yardstick: how much do two fixed arms next to each other differ per task?
d=[math.log(T[X][t]['cost']/T[BEST][t]['cost']) for t in com]
print(f'\n=== per-task log cost ratio {X}/{BEST}: sd {st.pstdev(d):.2f}; {X} dearer in {sum(v>0 for v in d)} of {len(d)}; top 5 tasks carry {100*sum(sorted((T[X][t]["cost"]-T[BEST][t]["cost"] for t in com),reverse=True)[:5])/tot(BEST,com,"cost"):+.1f} points, bottom 5 {100*sum(sorted(T[X][t]["cost"]-T[BEST][t]["cost"] for t in com)[:5])/tot(BEST,com,"cost"):+.1f} points')
