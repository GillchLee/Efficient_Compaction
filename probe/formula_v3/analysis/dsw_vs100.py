# 2026-12-07 (user): DeepSWE, formula arm vs fixed 100K - which part of the bill is larger?  Tasks that ended in normal time in
# both arms (no timeout) and had >= MINC compactions in both arms.
#   $PY analysis_psim/dsw_vs100.py [arm=v3] [MINC=3] [base=fixed100]
import os,sys,json,glob,collections,statistics as st,math
exec(open('analysis_psim/cmp_v2.py').read().split('def load(jobs):')[0])
X=sys.argv[1] if len(sys.argv)>1 else 'v3'; MINC=int(sys.argv[2]) if len(sys.argv)>2 else 3; BASE=sys.argv[3] if len(sys.argv)>3 else 'fixed100'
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
            sess={os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)}
            cs=sorted([d for s in sess for d in per.get(s,[]) if d.get('status')==200 and d.get('kind') in ('main','summary') and d.get('prompt')],key=lambda d:d['ts'])
            if not cs: continue
            vr=(j.get('verifier_result') or {}).get('rewards') or {}
            res[name]=dict(to=bool(ex),cs=cs,solved=vr.get('reward')==1)
    return res
def c3(d):
    rd=d.get('cached') or 0; return rd*PR/1e6,(d['prompt']-rd)*PW/1e6,(d.get('output') or 0)*PO/1e6
def stats(cs):
    S=collections.Counter(); W=[];cur=[]
    for d in cs:
        r,u,o=c3(d); S['read']+=r; S['unc']+=u; S['out']+=o
        if d['kind']=='summary':
            S['comp']+=1; S['c_sum']+=r+u+o; W.append(cur); cur=[]
        else:
            S['calls']+=1; S['c_main']+=r+u+o; S['prompt_sum']+=d['prompt']; S['out_tok']+=d.get('output') or 0; S['new_tok']+=d['prompt']-(d.get('cached') or 0)
            if d.get('reread_turn'): S['flag']+=1; S['c_flag']+=r+u+o
            cur.append(d)
    W.append(cur)
    S['c_w0']=sum(sum(c3(d)) for d in W[0]); S['calls_w0']=len(W[0])
    for i,M in enumerate(W[1:]):
        S['c_first15']+=sum(sum(c3(d)) for d in M[:15]); S['calls_first15']+=len(M[:15]); S['c_rest']+=sum(sum(c3(d)) for d in M[15:]); S['calls_rest']+=len(M[15:])
        if M: S['start_sum']+=M[0]['prompt']; S['nstart']+=1; S['miss_first']+=c3(M[0])[1]
    for M in W[:-1]:
        if M: S['at_sum']+=M[-1]['prompt']; S['nat']+=1
    S['c_lastwin']=sum(sum(c3(d)) for d in W[-1]) if len(W)>1 else 0; S['calls_lastwin']=len(W[-1]) if len(W)>1 else 0
    S['cost']=S['read']+S['unc']+S['out']; return S
A={a:load(ARMS[a]) for a in (X,BASE)}
com=sorted(set(A[X])&set(A[BASE])); T={a:{t:stats(A[a][t]['cs']) for t in com} for a in A}
def rep(names,title):
    print(f'\n=== {title}: {len(names)} tasks ===')
    if len(names)<3: return
    tot={a:collections.Counter() for a in A}
    for a in A:
        for t in names: tot[a].update(T[a][t])
    b,x=tot[BASE],tot[X]; d=[T[X][t]['cost']-T[BASE][t]['cost'] for t in names]
    print(f'total cost: {BASE} ${b["cost"]:.3f}   {X} ${x["cost"]:.3f}   difference {100*(x["cost"]/b["cost"]-1):+.1f}% (se {st.pstdev(d)*math.sqrt(len(d))/b["cost"]*100:.1f});  {X} dearer in {sum(v>0 for v in d)} of {len(d)} tasks;  solved {sum(A[BASE][t]["solved"] for t in names)} vs {sum(A[X][t]["solved"] for t in names)}')
    print(f'{"":34s} {BASE:>10s} {X:>10s} {"diff":>8s}   share of the cost gap (points of {BASE} cost)')
    def row(lab,k,money=True,fmt='{:10.3f}'):
        bb,xx=b[k],x[k]; s=f'{100*(xx-bb)/b["cost"]:+6.2f}' if money else ''
        print(f'  {lab:32s} {fmt.format(bb)} {fmt.format(xx)} {100*(xx/bb-1) if bb else 0:+7.1f}%   {s}')
    print(' by price component ($)'); row('cached read (rent)','read'); row('uncached input','unc'); row('output','out')
    print(' by call type ($)'); row('summary calls','c_sum'); row('main calls','c_main')
    print(' main calls by position ($)'); row('window 0 (before 1st compaction)','c_w0'); row('first 15 calls after a compaction','c_first15'); row('later calls of those windows','c_rest')
    print(' counts'); row('compactions','comp',False,'{:10.0f}'); row('main calls','calls',False,'{:10.0f}'); row('  window 0','calls_w0',False,'{:10.0f}'); row('  first 15 after a compaction','calls_first15',False,'{:10.0f}'); row('  later calls','calls_rest',False,'{:10.0f}'); row('  flagged as re-read','flag',False,'{:10.0f}'); row('  calls of the last (open) window','calls_lastwin',False,'{:10.0f}')
    f=lambda S,k,n:S[k]/S[n] if S[n] else 0
    print(' per call / per compaction')
    for lab,k,n,sc in (('prompt at compaction (K tokens)','at_sum','nat',1e-3),('first prompt after it (K)','start_sum','nstart',1e-3),('mean prompt per main call (K)','prompt_sum','calls',1e-3),('new tokens per main call','new_tok','calls',1),('output tokens per main call','out_tok','calls',1),('cost per main call (m$)','c_main','calls',1e3),('main calls per compaction+1','calls','__w',1),('cost of the last window ($/task)','c_lastwin','__n',1)):
        if n=='__w': bb,xx=b['calls']/(b['comp']+len(names)),x['calls']/(x['comp']+len(names))
        elif n=='__n': bb,xx=b[k]/len(names),x[k]/len(names)
        else: bb,xx=f(b,k,n)*sc,f(x,k,n)*sc
        print(f'  {lab:32s} {bb:10.2f} {xx:10.2f} {100*(xx/bb-1) if bb else 0:+7.1f}%')
    # calls x cost per call split
    dc=(x['calls']-b['calls'])*(b['c_main']/b['calls']); dp=x['calls']*(x['c_main']/x['calls']-b['c_main']/b['calls'])
    print(f' main-call gap split: more calls at {BASE} price per call {100*dc/b["cost"]:+.2f} points;  different price per call {100*dp/b["cost"]:+.2f} points;  summary calls {100*(x["c_sum"]-b["c_sum"])/b["cost"]:+.2f} points')
    return d
ok=[t for t in com if not A[X][t]['to'] and not A[BASE][t]['to']]
rep(ok,f'normal end in both arms ({len(com)} common tasks)')
sel=[t for t in ok if T[X][t]['comp']>=MINC and T[BASE][t]['comp']>=MINC]
rep(sel,f'normal end and >= {MINC} compactions in both arms')
sel2=[t for t in ok if T[BASE][t]['comp']>=MINC]
rep(sel2,f'normal end and >= {MINC} compactions under {BASE}')
print(f'\nper task, normal end and >= {MINC} compactions in both arms (sorted by cost difference):')
print(f"  {'task':46s} {'$'+BASE:>9s} {'$'+X:>8s} {'diff':>7s} {'comp':>7s} {'calls':>11s} {'at comp. K':>12s} {'solved':>7s}")
for t in sorted(sel,key=lambda t:T[X][t]['cost']-T[BASE][t]['cost'],reverse=True):
    b,x=T[BASE][t],T[X][t]
    print(f"  {t[:46]:46s} {b['cost']:9.3f} {x['cost']:8.3f} {x['cost']-b['cost']:+7.3f} {b['comp']:3.0f}/{x['comp']:<3.0f} {b['calls']:5.0f}/{x['calls']:<5.0f} {b['at_sum']/max(b['nat'],1)/1e3:5.0f}/{x['at_sum']/max(x['nat'],1)/1e3:<5.0f} {int(A[BASE][t]['solved'])}/{int(A[X][t]['solved'])}")
# extra main calls / flagged calls / cost per extra compaction over the normally ended tasks (least squares through the origin, se from residuals)
def slope(key):
    xs=[T[X][t]['comp']-T[BASE][t]['comp'] for t in ok]; ys=[T[X][t][key]-T[BASE][t][key] for t in ok]
    sxx=sum(a*a for a in xs); b=sum(a*y for a,y in zip(xs,ys))/sxx; se=math.sqrt(sum((y-b*a)**2 for a,y in zip(xs,ys))/(len(xs)-1)/sxx); return b,se
print(f'\nper extra compaction ({X} vs {BASE}, {len(ok)} normally ended tasks, {sum(1 for t in ok if T[X][t]["comp"]!=T[BASE][t]["comp"])} with a different count): '
      f'main calls {slope("calls")[0]:+.1f} (se {slope("calls")[1]:.1f}), flagged re-read calls {slope("flag")[0]:+.1f} ({slope("flag")[1]:.1f}), cost ${slope("cost")[0]:+.4f} ({slope("cost")[1]:.4f}), rent ${slope("read")[0]:+.4f} ({slope("read")[1]:.4f})')
same=[t for t in ok if T[X][t]['comp']==T[BASE][t]['comp']]; more=[t for t in ok if T[X][t]['comp']>T[BASE][t]['comp']]; less=[t for t in ok if T[X][t]['comp']<T[BASE][t]['comp']]
for lab,names in (('same number of compactions',same),(f'{X} compacted more often',more),(f'{X} compacted less often',less)):
    if names:
        b=sum(T[BASE][t]['cost'] for t in names); x=sum(T[X][t]['cost'] for t in names); d=[T[X][t]['cost']-T[BASE][t]['cost'] for t in names]
        print(f'  {lab:32s} {len(names):3d} tasks: {BASE} ${b:.3f}  {X} ${x:.3f}  {100*(x/b-1):+6.1f}% (se {st.pstdev(d)*math.sqrt(len(d))/b*100:.1f});  compactions {sum(T[BASE][t]["comp"] for t in names):.0f} vs {sum(T[X][t]["comp"] for t in names):.0f};  0 under {BASE}: {sum(1 for t in names if T[BASE][t]["comp"]==0)}')
