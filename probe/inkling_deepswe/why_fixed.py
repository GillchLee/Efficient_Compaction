# formula vs fixed 61K, per task: python3 why_fixed.py
import importlib.util,sys,io,contextlib,json,os,glob,collections,statistics as st,math
spec=importlib.util.spec_from_file_location('cmp3','cmp3.py'); m=importlib.util.module_from_spec(spec)
sys.argv=['cmp3.py','first14']
with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(m)
A=m.A; F,N,X=A['formula'],A['native'],A['fixed61']
names=sorted(n for n in F if n in X and n in N)
# per-task formula limit at compaction (mean, max) from the proxy logs
lim={}
for job in ('qf_cmp_f2','qf_cmp_f3','qf_cmp_f3r'):
    root={}; L=collections.defaultdict(list)
    for l in open(f'jobs/logs/{job}.proxy.jsonl'):
        try:j=json.loads(l)
        except Exception: continue
        s=j.get('session'); root.setdefault(s,(j.get('root_preview') or '')[:80]); d=j.get('decision') or {}
        if (j.get('kind')=='summary' or d.get('reason')=='summary') and d.get('limit'): L[s].append(d['limit'])
    for n in names:
        ins=open(f'data/_dl/deepswe/deep-swe-1-1/{n}/instruction.md').read()[:80]
        for s,v in root.items():
            if v==ins and L[s]: lim[n]=(st.mean(L[s]),max(L[s]),len(L[s]))
def pair(a,b,ns,la,lb):
    both=sum(a[n]['rew']>=1 and b[n]['rew']>=1 for n in ns); ao=sum(a[n]['rew']>=1 and b[n]['rew']<1 for n in ns); bo=sum(a[n]['rew']<1 and b[n]['rew']>=1 for n in ns)
    k=min(ao,bo); nn=ao+bo; p=min(1.0,2*sum(math.comb(nn,i) for i in range(k+1))/2**nn) if nn else 1.0
    return f'{la}&{lb} both {both}, {la} only {ao}, {lb} only {bo}, neither {len(ns)-both-ao-bo}; sign test p={p:.3f}'
print('tasks',len(names)); print(pair(F,X,names,'formula','fixed61')); print(pair(N,X,names,'native','fixed61')); print(pair(F,N,names,'formula','native'))
print('\nby formula mean limit of the task (tasks with a formula compaction):')
print('  group          n | solved F / X / N | timeouts F / X | compactions F / X | calls F / X | cost F / X')
for lab,lo,hi in (('< 55K',0,55e3),('55-61K',55e3,61e3),('61-67K',61e3,67e3),('67-75K',67e3,75e3),('>= 75K',75e3,1e9)):
    ns=[n for n in names if n in lim and lo<=lim[n][0]<hi]
    if not ns: continue
    g=lambda a,k: sum(a[n][k] for n in ns)
    print(f'  {lab:10s} {len(ns):5d} | {sum(F[n]["rew"]>=1 for n in ns):3d} / {sum(X[n]["rew"]>=1 for n in ns):2d} / {sum(N[n]["rew"]>=1 for n in ns):2d}      | {g(F,"to"):3d} / {g(X,"to"):2d}       | {g(F,"comp"):4d} / {g(X,"comp"):4d}      | {g(F,"calls"):5d} / {g(X,"calls"):5d} | ${g(F,"cost"):.2f} / ${g(X,"cost"):.2f}')
nl=[n for n in names if n not in lim]; print('  no formula compaction / unmatched:',len(nl),'solved F/X/N',sum(F[n]["rew"]>=1 for n in nl),sum(X[n]["rew"]>=1 for n in nl),sum(N[n]["rew"]>=1 for n in nl))
# where the lost tasks are
lost=[n for n in names if F[n]['rew']>=1 and X[n]['rew']<1]; gain=[n for n in names if F[n]['rew']<1 and X[n]['rew']>=1]
print('\nformula solved, fixed61 not (%d):'%len(lost))
c=collections.Counter()
for n in lost:
    x=X[n]; kind='timeout' if x['to'] else ('near miss f2p>=0.9' if x['f2p']>=0.9 else 'far f2p<0.9'); c[kind]+=1
    print(f'   {n[:40]:41s} limit F {lim.get(n,(0,0,0))[0]/1000:5.1f}K (max {lim.get(n,(0,0,0))[1]/1000:5.1f}K) comp F {F[n]["comp"]:2d} X {X[n]["comp"]:2d}  calls F {F[n]["calls"]:4d} X {X[n]["calls"]:4d}  X f2p {x["f2p"]:.2f} {"T" if x["to"] else ""}  native {N[n]["rew"]:.0f}')
print('  ',dict(c)); print('fixed61 solved, formula not (%d):'%len(gain),', '.join(n[:28] for n in gain))
# timeouts
tx=[n for n in names if X[n]['to']]; tf=[n for n in names if F[n]['to']]
print('\ntimeouts: fixed61 %d, formula %d, both %d'%(len(tx),len(tf),len(set(tx)&set(tf))))
for lab,a,ns in (('fixed61',X,tx),('formula',F,tf)):
    print(f'  {lab}: calls at timeout median {st.median(a[n]["calls"] for n in ns):.0f}, compactions median {st.median(a[n]["comp"] for n in ns):.0f}')
xo=[n for n in tx if not F[n]['to']]
print('  timed out only in fixed61 (%d): formula there used calls median %.0f, minutes median %.0f, compactions median %.0f; fixed61 calls median %.0f compactions median %.0f'%(len(xo),st.median(F[n]['calls'] for n in xo),st.median(F[n]['min'] for n in xo),st.median(F[n]['comp'] for n in xo),st.median(X[n]['calls'] for n in xo),st.median(X[n]['comp'] for n in xo)))
# speed
for lab,a in (('formula',F),('fixed61',X),('native',N)):
    ns=[n for n in names if a[n]['calls']>0]; print(f'  {lab}: minutes per call {sum(a[n]["min"] for n in ns)/sum(a[n]["calls"] for n in ns):.3f}, calls per task median {st.median(a[n]["calls"] for n in ns):.0f}, compactions per 100 calls {100*sum(a[n]["comp"] for n in ns)/sum(a[n]["calls"] for n in ns):.2f}')
