# three-arm comparison (formula / native / fixed 61K) per tier: python3 cmp3.py [S25|S50|S99|first14 ...] [-v]
# a task counts for an arm when a trial ended without an infrastructure error (AgentTimeoutError is kept, reward 0);
# later jobs in each list override earlier ones (reruns). Cost: DeepInfra prices from the proxy log.
import json,glob,os,collections,sys
P=dict(read=0.015,write=0.075,out=0.30)
ARMS=dict(formula=['qf_cmp_f2','qf_cmp_f3','qf_cmp_f3r'],native=['qf_cmp_n1','qf_cmp_n2','qf_cmp_n2r'],
          fixed61=['qf_cmp_xa','qf_cmp_xar','qf_cmp_xb','qf_cmp_xbr','qf_cmp_xc1','qf_cmp_xc1r','qf_cmp_xc2','qf_cmp_xc2r','qf_cmp_xd','qf_cmp_xdr'])
def load(jobs):
    out={}
    for job in jobs:
        f=f'jobs/logs/{job}.proxy.jsonl'
        if not os.path.exists(f): continue
        cost=collections.defaultdict(float); calls=collections.Counter(); comp=collections.Counter(); root={}
        for l in open(f):
            try:j=json.loads(l)
            except Exception: continue
            s=j.get('session'); p=j.get('prompt') or 0; c=j.get('cached') or 0; o=j.get('output') or 0
            cost[s]+=(c*P['read']+(p-c)*P['write']+o*P['out'])/1e6; calls[s]+=1
            if j.get('kind')=='summary' or (j.get('decision') or {}).get('reason')=='summary': comp[s]+=1
            root.setdefault(s,(j.get('root_preview') or '')[:80])
        for d in glob.glob(f'jobs/{job}/*__*'):
            rp=d+'/result.json'
            if not os.path.exists(rp): continue
            r=json.load(open(rp)); e=(r.get('exception_info') or {}).get('exception_type')
            if e and e!='AgentTimeoutError': continue
            name=json.load(open(d+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
            vr=(r.get('verifier_result') or {}).get('rewards') or {}
            ip=f'data/_dl/deepswe/deep-swe-1-1/{name}/instruction.md'
            ins=open(ip).read()[:80] if os.path.exists(ip) else None
            ss=[k for k,v in root.items() if ins and v==ins]
            f2p=vr.get('f2p_passed'); tot=vr.get('f2p_total')
            import datetime as D
            def ts(x):
                try: return D.datetime.fromisoformat(str(x).replace('Z','+00:00')).timestamp()
                except Exception: return None
            a,b=ts(r.get('started_at')),ts(r.get('finished_at'))
            out[name]=dict(rew=vr.get('reward',0) or 0,f2p=(f2p/tot if tot else (vr.get('reward',0) or 0)) if not e else 0.0,to=bool(e),
                           cost=sum(cost[k] for k in ss),calls=sum(calls[k] for k in ss),comp=sum(comp[k] for k in ss),min=(b-a)/60 if a and b else 0)
    return out
A={k:load(v) for k,v in ARMS.items()}
T=json.load(open('configs/deepswe_tiers.json'))
args=[a for a in sys.argv[1:] if a!='-v'] or ['S25','S50','S99','first14']
for tier in args:
    names=[n for n in T[tier] if all(n in A[k] for k in A)]
    print(f'{tier}: {len(names)} of {len(T[tier])} tasks done in all three arms  (done per arm: '+', '.join(f'{k} {sum(n in A[k] for n in T[tier])}' for k in A)+')')
    for k in A:
        R=[A[k][n] for n in names]
        if not R: continue
        print(f'  {k:8s} solved {sum(r["rew"]>=1 for r in R):3d}  f2p {sum(r["f2p"] for r in R)/len(R):.3f}  timeouts {sum(r["to"] for r in R):2d}  cost ${sum(r["cost"] for r in R):6.2f}  calls {sum(r["calls"] for r in R):6d}  compactions {sum(r["comp"] for r in R):4d}  minutes {sum(r["min"] for r in R):6.0f}')
    if '-v' in sys.argv:
        for n in names: print('   ',n[:42].ljust(43),*(f'{A[k][n]["rew"]:.0f}{"T" if A[k][n]["to"] else " "} {A[k][n]["f2p"]:.2f} ${A[k][n]["cost"]:.2f} c{A[k][n]["comp"]:<3d}' for k in A))
