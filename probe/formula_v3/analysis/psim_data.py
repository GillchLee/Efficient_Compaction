# empirical inputs for the policy simulator: flagged probability by position after a compaction, count dispersion,
# and a Frontier-CS task table.   run from qwen_bench_probe with S set.
import os,sys,json,pickle,collections,statistics as st,math
S=os.environ['S']; sys.path.insert(0,S)
import live_an as LA
def prof(jobsets,maxt=200):
    num=[0]*maxt; den=[0]*maxt; ratios=[]; per_task=collections.defaultdict(list); lens=[]
    for jobs in jobsets:
        A=LA.load(jobs)
        for n,v in A.items():
            for w in LA.windows(v['recs']):
                if w['idx']<1: continue
                fl=w['flags']; lens.append(len(fl))
                for t,x in enumerate(fl[:maxt]): num[t]+=x; den[t]+=1
                per_task[n].append((sum(fl),len(fl),fl))
    phi=[num[t]/den[t] if den[t]>=30 else None for t in range(maxt)]
    last=[p for p in phi if p is not None][-10:]; tail=sum(last)/len(last)
    phi=[p if p is not None else tail for p in phi]
    # dispersion of the window count relative to the expectation sum(phi[:K])
    for n,ws in per_task.items():
        for c,K,fl in ws:
            if K>=8: ratios.append((n,c/max(sum(phi[:K]),1e-9)))
    by=collections.defaultdict(list)
    for n,r in ratios: by[n].append(r)
    allr=[r for _,r in ratios]; gm=st.mean(allr)
    tm=[st.mean(v) for v in by.values() if len(v)>=2]
    within=st.mean(st.pvariance(v) for v in by.values() if len(v)>=2)
    between=max(st.pvariance(tm)-within/st.mean(len(v) for v in by.values() if len(v)>=2),0)
    return dict(phi=phi,n_windows=len(lens),ratio_mean=gm,ratio_sd=st.pstdev(allr),sd_task=math.sqrt(between),sd_window=math.sqrt(within),den=den)
D={}
D['dsw']=prof([LA.ARMS[a] for a in ('fixed90','fixed100','broad')])
FCJ=dict(native=['qf_fc_n','qf_fc_nr','qf_fc_n3'],fixed65=['qf_fc_x2','qf_fc_x2r','qf_fc_x3'],formula=['qf_fc_f2','qf_fc_f3'],cal=['qf_fc_cal40'])
D['fc']=prof([FCJ['fixed65'],FCJ['formula'],FCJ['cal']],maxt=80)
for k in D:
    p=D[k]['phi']; print(k,'windows',D[k]['n_windows'],'phi t=1,3,5,8,10,15,20,30,40,60:',[round(p[i-1],2) for i in (1,3,5,8,10,15,20,30,40,60) if i<=len(p)],f"count/expected sd {D[k]['ratio_sd']:.2f} (task {D[k]['sd_task']:.2f}, window {D[k]['sd_window']:.2f})", 'sum phi first 20',round(sum(p[:20]),1),'first 60',round(sum(p[:60]),1))
# Frontier-CS task table
T={}
for arm,jobs in FCJ.items():
    A=LA.load(jobs); T[arm]={}
    for n,v in A.items():
        recs=v['recs']; main=[d for d in recs if d['kind']=='main']; summ=[d for d in recs if d['kind']=='summary']
        cost=sum((d.get('cached') or 0)+5*max((d.get('prompt') or 0)-(d.get('cached') or 0),0)+20*(d.get('output') or 0) for d in recs)
        ws=LA.windows(recs); dg=nd=0; starts=[]; lims=[]
        for w in ws:
            ps=[d.get('prompt') or 0 for d in w['calls']]
            if len(ps)>1: dg+=ps[-1]-ps[0]; nd+=len(ps)-1
            if w['idx']>=1 and ps: starts.append(ps[0])
        for d in main:
            dec=d.get('decision') or {}
            if dec.get('compact_now') and dec.get('limit'): lims.append(dec['limit'])
        T[arm][n]=dict(calls=len(main),comps=len(summ),cost=cost,to=v['to'],g=dg/nd if nd else None,p0=(main[0].get('prompt') or 0) if main else None,
                       out=sum(d.get('output') or 0 for d in main)/max(len(main),1),starts=starts,lims=lims,
                       sumcost=[(d.get('cached') or 0)+5*max((d.get('prompt') or 0)-(d.get('cached') or 0),0)+20*(d.get('output') or 0) for d in summ],
                       sumprompt=[d.get('prompt') or 0 for d in summ],sumout=[d.get('output') or 0 for d in summ])
D['fc_tasks']=T
for arm in T:
    v=list(T[arm].values())
    if not v: continue
    sc=[c for x in v for c in x['sumcost']]; sp=[c for x in v for c in x['sumprompt']]; so=[c for x in v for c in x['sumout']]; stt=[c for x in v for c in x['starts']]
    print(f"fc {arm}: tasks {len(v)} TO {sum(x['to'] for x in v)} calls {sum(x['calls'] for x in v)} comps {sum(x['comps'] for x in v)} g {st.mean(x['g'] for x in v if x['g']):.0f} p0 {st.mean(x['p0'] for x in v):.0f} out/call {st.mean(x['out'] for x in v):.0f}"+(f" summary cost {st.mean(sc)/1e3:.0f}K at prompt {st.mean(sp)/1e3:.1f}K out {st.mean(so):.0f}; window start {st.mean(stt)/1e3:.1f}K" if sc else ''))
pickle.dump(D,open(S+'/psim_data.pkl','wb'))
