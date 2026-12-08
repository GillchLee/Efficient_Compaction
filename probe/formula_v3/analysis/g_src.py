# 2026-12-08 (user: what makes the window grow fast on Frontier-CS; can g be tracked in real time?)
# Joins the proxy log (true prompt sizes, decisions) with the Codex session log (what each call did; its usage record
# shows only the size the proxy reported, capped at low_cap) by the reported prompt size, in order.
#   $PY analysis_psim/g_src.py fc|dsw [arm=v3]
import os,sys,io,json,glob,re,contextlib,collections,statistics as st,math
sys.path.insert(0,'.')
from optlimit.reread import classify_call,command_text
B=sys.argv[1]; ARM=sys.argv[2] if len(sys.argv)>2 else 'v3'
g={'__name__':'x'}; sys.argv=sys.argv[:1]
if B=='fc':
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/fc_cmp2.py').read(),g)
else:
    os.environ['NEED']='v3'
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/cmp_v2.py').read(),g)
RUN=re.compile(r'\b(pytest|cargo\s+(?:test|build|check|run|clippy)|go\s+(?:test|build|vet|run)|npm|pnpm|yarn|npx|vitest|jest|make|tsc|python3?\s|node\s|mvn|gradle|ruff|eslint|mypy|g\+\+|gcc|clang|bundle|rake|rspec|dotnet|\./\w)')
def cat(calls):
    if not calls: return 'no tool call'
    e=r=run=False
    for nm,a,o in calls:
        ir,ie,p=classify_call(nm,a,'all','broad'); e|=ie; r|=ir
        if not ie and not ir and RUN.search(command_text(nm,a or '')): run=True
    return 'edit' if e else 'run/test/build' if run else 'read/search' if r else 'other tool call'
def sess(path):
    """[(reported input tokens, calls)] per usage record, and the thread id."""
    evs=[]
    for l in open(path,errors='ignore'):
        try: evs.append(json.loads(l))
        except ValueError: pass
    outs={}
    for d in evs:
        p=d.get('payload') or {}
        if p.get('type')=='function_call_output': outs[p.get('call_id')]=p.get('output') if isinstance(p.get('output'),str) else json.dumps(p.get('output'))
    out=[];calls=[];tid=None
    for d in evs:
        t,p=d.get('type'),d.get('payload') or {}
        if t=='response_item' and p.get('type') in ('function_call','custom_tool_call','local_shell_call'):
            a=p.get('arguments') or p.get('input') or p.get('action') or ''
            calls.append((p.get('name') or '',a if isinstance(a,str) else json.dumps(a),outs.get(p.get('call_id'),'')))
        elif t=='token_usage_record':
            tid=tid or p.get('thread_id'); out.append(((p.get('usage') or {}).get('input_tokens'),calls)); calls=[]
    return tid,out
SES=[]   # per session: windows; window = list of dict(prompt,out,cat,chars,dec)
nj=nm_=0
for job in g['ARMS'][ARM]:
    pl=f'jobs/logs/{job}.proxy.jsonl'
    if not os.path.exists(pl): continue
    per=collections.defaultdict(list)
    for l in open(pl):
        try:d=json.loads(l)
        except ValueError:continue
        if d.get('status')==200 and d.get('kind') in ('main','summary') and d.get('prompt'): per[d.get('session')].append(d)
    for t in sorted(glob.glob(f'jobs/{job}/*__*')):
        try: j=json.load(open(t+'/result.json'))
        except Exception: continue
        ex=(j.get('exception_info') or {}).get('exception_type')
        if ex and ex!='AgentTimeoutError': continue
        fs=glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)
        if not fs: continue
        tid,recs=sess(max(fs,key=os.path.getsize)); P=per.get('cx:'+str(tid))
        if not P: continue
        i=0; wins=[[]]
        for d in P:
            if d['kind']=='summary': wins.append([]); continue
            rp=d.get('reported_prompt',d['prompt']); c=None
            for k in range(i,min(i+4,len(recs))):
                if recs[k][0]==rp: c=recs[k][1]; i=k+1; break
            nj+=1; nm_+=c is not None
            dec=d.get('decision') or {}
            wins[-1].append(dict(p=d['prompt'],o=d.get('output',0),cat=cat(c) if c is not None else 'unmatched',ch=sum(len(o or '') for _,_,o in (c or [])),dec=dec))
        SES.append(wins)
print(f'{B} {ARM}: {len(SES)} sessions; {nj} main calls, {100*nm_/max(nj,1):.0f}% matched to the session log')
D=[]
for wins in SES:
    for w in wins:
        for a,b in zip(w,w[1:]):
            if b['p']>a['p']: D.append((b['p']-a['p'],a['cat'],a['o'],a['ch']))
ds=sorted(x[0] for x in D); n=len(ds); tot=sum(ds); q=lambda p: ds[min(int(p*n),n-1)]
print(f' growth of the prompt from one call to the next ({n}): mean {tot/n:.0f} median {q(.5)} p90 {q(.9)} p99 {q(.99)} max {ds[-1]}')
for p in (.01,.05,.10): print(f'   the largest {int(p*100):2d}% of calls carry {100*sum(ds[int((1-p)*n):])/tot:.0f}% of all growth')
print('   by what the call did:      share of calls  mean growth  share of growth   model output part   share of the top-5% growths')
by=collections.defaultdict(list); top=collections.Counter(x[1] for x in D if x[0]>=q(.95)); nt=sum(top.values())
for x in D: by[x[1]].append(x)
for c,v in sorted(by.items(),key=lambda kv:-sum(x[0] for x in kv[1])):
    s=sum(x[0] for x in v); so=sum(min(x[2],x[0]) for x in v)
    print(f'     {c:20s} {100*len(v)/n:13.0f}% {s/len(v):12.0f} {100*s/tot:15.0f}% {100*so/s:18.0f}% {100*top[c]/nt:20.0f}%')
# per compaction: what the controller believed, what the window had been, what the next window was
rows=[]
for wins in SES:
    for i in range(len(wins)-1):
        w,nx=wins[i],wins[i+1]
        if len(w)<4 or len(nx)<6: continue
        dec=w[-1]['dec']
        if not dec.get('g_hat') or not dec.get('limit'): continue
        gw=(w[-1]['p']-w[0]['p'])/(len(w)-1); gn=(nx[-1]['p']-nx[0]['p'])/(len(nx)-1)
        if gw<=0 or gn<=0: continue
        dl=sorted(b['p']-a['p'] for a,b in zip(w,w[1:]) if b['p']>a['p'])
        rows.append(dict(L=dec['limit'],gh=dec['g_hat'],gw=gw,gn=gn,ws=w[0]['p'],K=len(w),Kn=len(nx),i=i,
                         top=sum(dl[-max(1,len(dl)//10):])/max(sum(dl),1),at=w[-1]['p'],r=dec.get('reread_turns') or 0))
def sp(a,b):
    def rk(v):
        o=sorted(range(len(v)),key=lambda i:v[i]); r=[0]*len(v)
        for j,i in enumerate(o): r[i]=j
        return r
    x,y=rk(a),rk(b); mx=st.mean(x); my=st.mean(y)
    return sum((p-mx)*(q_-my) for p,q_ in zip(x,y))/math.sqrt(sum((p-mx)**2 for p in x)*sum((q_-my)**2 for q_ in y))
Y=[r['gn'] for r in rows]
rms=lambda X: math.sqrt(st.mean([(math.log(a)-math.log(b))**2 for a,b in zip(X,Y)]))
print(f' {len(rows)} compactions: growth per call of the NEXT window: mean {st.mean(Y):.0f} median {st.median(Y):.0f} p10 {sorted(Y)[len(Y)//10]:.0f} p90 {sorted(Y)[int(.9*len(Y))]:.0f}')
for lab,k in (("g_hat at the decision (session mean so far)",'gh'),("growth of the window just closed",'gw')):
    X=[r[k] for r in rows]; print(f'   {lab:44s} Spearman with next {sp(X,Y):+.2f}  rms log error {rms(X):.2f}  median predicted/real {st.median([a/b for a,b in zip(X,Y)]):.2f}')
print(f'   one constant for all (pooled median)         rms log error {rms([st.median(Y)]*len(Y)):.2f}')
print(' compactions by the limit the formula set:   n   limit  g_hat  window growth  next growth  window start  re-read turns  calls in window  top-10% calls share of growth  1st compaction')
rows.sort(key=lambda r:r['L']); m=len(rows)
for lab,a,b in (('lowest quarter',0,m//4),('middle half',m//4,3*m//4),('highest quarter',3*m//4,m),('highest tenth',9*m//10,m)):
    v=rows[a:b]; md=lambda k: st.median([r[k] for r in v])
    print(f'   {lab:18s} {len(v):24d} {md("L")/1e3:6.1f}K {md("gh"):6.0f} {md("gw"):14.0f} {md("gn"):12.0f} {md("ws")/1e3:12.1f}K {md("r"):14.1f} {md("K"):16.0f} {100*md("top"):22.0f}% {100*sum(1 for r in v if r["i"]==0)/len(v):14.0f}%')
lg=lambda k:[math.log(r[k]) for r in rows]; ex=[math.log(max(r['L']-r['ws'],1)) for r in rows]
print(f'   log(limit - window start) vs log g_hat: Spearman {sp(ex,lg("gh")):+.2f};  vs re-read turns: {sp(ex,[r["r"] for r in rows]):+.2f};  vs window start: {sp(ex,[r["ws"] for r in rows]):+.2f}')
# what the calls of a window were, by the limit the formula gave it
print(' windows by the limit of their compaction: share of growth from  read/search  edit  run   | model-output share of growth | output tokens per call | calls of next window')
W=[]
for wins in SES:
    for i in range(len(wins)-1):
        w=wins[i]; dec=w[-1]['dec'] if w else {}
        if len(w)<4 or not dec.get('limit'): continue
        gc=collections.Counter(); mo=0; tot_=0
        for a,b in zip(w,w[1:]):
            d=b['p']-a['p']
            if d>0: gc[a['cat']]+=d; mo+=min(a['o'],d); tot_+=d
        if tot_>0: W.append((dec['limit'],gc,mo,tot_,st.mean(x['o'] for x in w),len(wins[i+1])))
W.sort(key=lambda x:x[0]); m=len(W)
for lab,a,b in (('lowest quarter',0,m//4),('middle half',m//4,3*m//4),('highest quarter',3*m//4,m),('highest tenth',9*m//10,m)):
    v=W[a:b]; T=sum(x[3] for x in v); sh=lambda c:100*sum(x[1][c] for x in v)/T
    print(f'   {lab:18s} {"":38s} {sh("read/search"):9.0f}% {sh("edit"):4.0f}% {sh("run/test/build"):4.0f}%  | {100*sum(x[2] for x in v)/T:26.0f}% | {st.mean(x[4] for x in v):22.0f} | {st.median(x[5] for x in v):6.0f}')
