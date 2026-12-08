# Policy simulator: the real LimitController driven turn by turn inside the replay world of sim_fit2.py
# (a task needs N productive turns; after a compaction turn t is non-productive with weight e(t)); the tracker's
# flagged calls are drawn from the empirical position profile phi(t) with task / window dispersion.
# usage (from qwen_bench_probe, S set):  python psim.py dsw|fc
import os,sys,json,math,pickle,random,statistics as st,collections
S=os.environ['S']; sys.path.insert(0,os.getcwd())
from optlimit import controller as C
D=pickle.load(open(S+'/psim_data.pkl','rb'))
def eprof(model,r,kappa=8.0,n=600):
    if r<=0: return [0.0]*n
    if model=='const': return [1.0 if t<int(r) else (r-int(r) if t==int(r) else 0.0) for t in range(n)]
    e0=r*(1-math.exp(-1/kappa)); return [min(1.0,e0*math.exp(-t/kappa)) for t in range(n)]
def lost(E,K): return sum(E[:max(int(K),0)])
class Ctl(C.LimitController):
    """variants tried in the simulator before they go into optlimit/controller.py"""
    nat_mode=None; nat_a=0.0
    def _net_reread(self,turns,cost,window_turns):
        if self.nat_mode is None and not self.nat_a: return super()._net_reread(turns,cost,window_turns)
        turns,cost=float(turns),float(cost); nat=self.cfg.reread_natural_rate
        if (nat>0 or self.nat_a>0) and window_turns and turns>0:
            if self.nat_mode=='solve': net=max((turns-self.nat_a-nat*float(window_turns))/(1-nat),0.0)
            else: net=max(turns-self.nat_a-nat*float(window_turns),0.0)
            cost*=net/turns; turns=net
        return turns,cost
    # spread margin (tried here first): the session's re-read count is uncertain, and cost per productive turn
    # W/(K - r) is convex in it, so use  r + var_post / (K - r),  var_post = window variance / (pool weight + own windows)
    spread_k=0.0
    def note_reread(self,key,turns,cost,window_turns=None):
        if window_turns: self.__dict__.setdefault('_nk',[]).append((float(turns),float(window_turns)))
        return super().note_reread(key,turns,cost,window_turns)
    def spread_margin(self,s,r):
        nk=self.__dict__.get('_nk',[])
        if self.spread_k<=0 or len(nk)<4: return 0.0
        rho=self.natural_rate(); v=[(n-rho*k)/(1-rho) for n,k in nk]; m=sum(v)/len(v); kb=sum(k for _,k in nk)/len(nk)
        var=sum((x-m)**2 for x in v)/(len(v)-1)-rho*max(kb-max(m,0),0)/(1-rho)       # minus the noise of the natural flags
        w=self.cfg.reread_pool_weight or 2.0; own=len(getattr(s,'rr_raw',[])) if self.cfg.reread_pool_weight>0 else 0
        self.last_margin=self.spread_k*max(var,0.0)/(w+own)/max(kb-r,5.0)
        return self.last_margin
    def reread_turns_hat(self,s):
        r,n=super().reread_turns_hat(s)
        m=self.spread_margin(s,r)
        return (r+m if m else r),n
class GEst2(C.GEstimator):
    scale=1.0
    def add(self,delta):
        if self.scale<=0: return
        super().add(delta*self.scale)
class World:
    def __init__(s,phi,E,sd_task,sd_window,P0,SUMK,L0w,so,lp=5400.0,alpha=5.0,beta=20.0): s.__dict__.update(locals())
def run(spec,task,W,rng,extra=None,ctl=None,key='s'):
    g=run_gen(spec,task,W,rng,extra,ctl,key)
    try:
        while True: next(g)
    except StopIteration as e: return e.value
def run_gen(spec,task,W,rng,extra=None,ctl=None,key='s'):
    """generator: yields after every model call (so several tasks can share one controller, interleaved)"""
    extra=extra or {}
    if ctl is None:
        cfg=C.config_from_spec(dict(spec)); ctl=Ctl(cfg); ctl.nat_mode=extra.get('nat_mode'); ctl.nat_a=extra.get('nat_a',0.0)
    cfg=ctl.cfg; rho_task=rng.choice(W.rho) if getattr(W,'rho',None) else 0.0
    if False:
        ss=ctl.session(key); ss.g=GEst2(prior=cfg.g_prior,prior_weight=cfg.g_prior_weight,mode=cfg.g_mode,clip_factor=cfg.g_clip); ss.g.scale=extra['g_first_scale']
    H=extra.get('horizon')            # count flagged calls only in the first H turns of a window
    E=W.E; RE=getattr(W,'r_emp',None)
    if RE:                            # world option: turns caused per compaction drawn from the real spread (rr_var.py)
        r_mean=sum(W.E); r_tm=rng.choice(RE['task_mult'])
        def draw_E(): return eprof('const',max(r_mean*RE.get('scale',1.0)*(r_tm+rng.choice(RE['resid_mult'])*RE.get('wscale',1.0)),0.0))
    if getattr(W,'r_cv',0):           # world option: the turns a compaction causes differ by task (lognormal, mean kept)
        sg=math.sqrt(math.log(1+W.r_cv**2)); E=eprof('const',sum(W.E)*math.exp(rng.gauss(0,sg)-sg*sg/2))
    N,d0,d1,p0,out=task; g=0.0; P=p0; t=None; calls=comps=0; todo=float(N); cost=0.0; lims=[]; rts=[]
    mt=math.exp(rng.gauss(0,W.sd_task)-W.sd_task**2/2); mw=1.0; nf=0; cf=0.0; K=0; win=0; closed=None; hint=False
    natl=(0,0)
    while todo>1e-9 and calls<8000:
        if hint and closed is not None and closed[0]>=1: ctl.note_reread(key,closed[1],closed[2],closed[3])
        if cfg.reread_live and win>=1: ctl.note_reread_live(key,nf,cf,K)
        d=ctl.on_prompt(key,'main',P,cached=(W.P0-W.lp if hint else (W.L0w if calls==0 else P-g)),window_start_hint=hint)
        gn=rng.choice(d1 if win>=1 else d0)   # growth this call adds to the next prompt
        hint=False
        e=E[t] if (t is not None and t<len(E)) else 0.0
        cc=P+(W.alpha-1)*(g if t!=0 else 0)+W.beta*(out*(1-e)+449*e); cost+=cc; calls+=1; todo-=1-e
        if t is not None and extra.get('flag')=='mix':
            # mixture world: a call the compaction caused is flagged, any other call at the task's natural rate
            if rng.random()<e+(1-e)*min(rho_task*mw,1.0): nf+=1; cf+=cc
        elif t is not None and (H is None or t<H):
            ph=(W.phi[t] if t<len(W.phi) else W.phi[-1])*extra.get('scale',1.0)
            if rng.random()<min(1.0,ph*mt*mw): nf+=1; cf+=cc
        K+=1
        if extra.get('nat_live') and win==0 and getattr(cfg,"reread_natural_segment",0)>0 and K>cfg.reread_natural_segment:
            # option (default off): window 0's natural flags are drawn call by call and shown to the controller while the window runs
            natl=(natl[0]+(rng.random()<rho_task),natl[1]+1); ctl.note_natural_live(key,natl[0],natl[1])
        if t is not None: t+=1
        if d.compact_now and todo>max(1e-9,extra.get('oracle_end',0)):   # oracle_end=X: skip a compaction when fewer than X productive turns remain (upper bound, needs the unknown task length)
            lims.append(d.limit); rts.append(d.reread_turns if d.reread_turns is not None else 0)
            ctl.note_kind(key,'summary'); ctl.note_summary_usage(key,prompt=P+gn,cached=0.1*(P+gn),completion=W.so)
            cost+=W.SUMK*(P+gn); comps+=1; closed=(win,nf,cf,K)
            if 'collect' in extra and win>=1: extra['collect'].append((nf,K))
            if win==0 and getattr(cfg,"reread_natural_segment",0)>0:
                if extra.get('nat_live'): ctl.note_natural(key,natl[0],natl[1])
                else:
                    nt=max(K-cfg.reread_natural_segment,0); ctl.note_natural(key,sum(rng.random()<rho_task for _ in range(nt)),nt)
            win+=1
            if RE: E=draw_E()
            P=W.P0; g=0.0; cost+=(W.alpha-1)*W.lp; t=0; nf=0; cf=0.0; K=0; hint=True
            mw=math.exp(rng.gauss(0,W.sd_window)-W.sd_window**2/2)
            if 'g_post_weight' in extra and win==1:
                ss=ctl.session(key); old=ss.g.value
                ss.g=GEst2(prior=old,prior_weight=extra.get('g_post_weight',cfg.g_prior_weight),mode=cfg.g_mode,clip_factor=cfg.g_clip)
            if extra.get('g_reset') and win==1:
                ss=ctl.session(key); old=ss.g.value
                ss.g=C.GEstimator(prior=old*extra.get('g_reset_scale',1.0),prior_weight=extra.get('g_reset_weight',cfg.g_prior_weight),mode=cfg.g_mode,clip_factor=cfg.g_clip)
        else: P+=gn; g=gn
        yield
    return cost,calls,comps,lims,rts
def run_pooled(spec,tasks,W,sd,extra):
    """one controller for all tasks (reread_pool), `conc` tasks at a time, random order; returns per-task results in task order"""
    cfg=C.config_from_spec(dict(spec)); ctl=Ctl(cfg); ctl.spread_k=extra.get('spread',0.0); conc=extra.get('conc',3); every=extra.get('reset_every')
    order=list(range(len(tasks))); random.Random(77+sd).shuffle(order); res={}; active=[]; nxt=0; started=0
    while nxt<len(order) or active:
        while len(active)<conc and nxt<len(order):
            if every and started and started%every==0 and not active: ctl.pool=C.RereadPool(None)   # a new proxy: pool starts again
            if every and started and started%every==0 and active: break
            i=order[nxt]; nxt+=1; started+=1
            active.append((i,run_gen(spec,tasks[i],W,random.Random(1000*sd+i),extra,ctl,f's{sd}_{i}')))
        for it in list(active):
            try: next(it[1])
            except StopIteration as e: res[it[0]]=e.value; active.remove(it)
    return [res[i] for i in range(len(tasks))],ctl
POOLS={}
def evaluate(specs,tasks,W,seeds=4,base='fixed 90K'):
    res={}
    for lab,(spec,extra) in specs.items():
        tot=cl=cp=0; lims=[]; tl=[]; rts=[]; pt=[]
        for sd in range(seeds):
            if extra and extra.get('pool'):
                out,ctl=run_pooled(spec,tasks,W,sd,extra); POOLS[lab]=(ctl.pooled_reread_turns(),ctl.natural_rate())
            else: out=[run(spec,task,W,random.Random(1000*sd+i),extra) for i,task in enumerate(tasks)]
            for c,a,b,ls,rr in out:
                tot+=c; cl+=a; cp+=b; lims+=ls; rts+=rr; pt.append(c)
                if ls: tl.append(st.mean(ls))
        res[lab]=dict(cost=tot/seeds,calls=cl/seeds,comps=cp/seeds,lim=st.mean(lims) if lims else 0,sd=st.pstdev(tl) if tl else 0,
                      p10=sorted(lims)[len(lims)//10] if lims else 0,p90=sorted(lims)[9*len(lims)//10] if lims else 0,mx=max(lims) if lims else 0,rt=st.mean(rts) if rts else 0,pt=pt)
    b=res[base]['cost']
    print(f"{'policy':34s} {'cost':>7s} {'limit':>7s} {'task sd':>7s} {'p10':>6s} {'p90':>6s} {'max':>6s} {'comps':>6s} {'calls':>7s} {'r used':>6s}")
    for lab,r in res.items():
        print(f"{lab:34s} {r['cost']/b-1:+7.1%} {r['lim']/1e3:6.1f}K {r['sd']/1e3:6.1f}K {r['p10']/1e3:5.0f}K {r['p90']/1e3:5.0f}K {r['mx']/1e3:5.0f}K {r['comps']:6.0f} {r['calls']:7.0f} {r['rt']:6.1f}"+(f"   pooled r {POOLS[lab][0][0]:.1f} ({POOLS[lab][0][1]} windows), rho {POOLS[lab][1]:.2f}" if lab in POOLS else ''))
    return res
if __name__=='__main__':
    which=sys.argv[1]
    exec(open(S+f'/psim_{which}.py').read())
