# 2026-12-04: does the natural flag rate of window 0 (rho, measurable BEFORE the first compaction) tell the re-read
# turns a compaction will cause (r)?  Offline replay of every job's Codex rollouts with the runtime tracker
# (scan all, rule broad, virtual windows of 10 calls in window 0), grouped by model x benchmark.
#   $PY analysis_psim/rho_r_all.py > out      (writes analysis_psim/rho_r_all.json; rollouts only, no model calls)
import os,sys,json,glob,collections
sys.path.insert(0,os.getcwd())
from optlimit.reread import RereadTracker
class CR: pass
_src=open('calib_reread.py').read(); _ns={'__name__':'calib_reread_lib','__file__':os.path.abspath('calib_reread.py')}; exec(_src[:_src.index('def main()')],_ns); CR.responses=staticmethod(_ns['responses'])
SEG=int(os.environ.get('SEG','10')); OUT='analysis_psim/rho_r_all.json'
res=json.load(open(OUT)) if os.path.exists(OUT) else {}
jobs=sorted(d for d in os.listdir('jobs') if os.path.exists(f'jobs/{d}/config.json'))
for j in jobs:
    if j in res: continue
    try: c=json.load(open(f'jobs/{j}/config.json'))
    except Exception: continue
    a=(c.get('agents') or [{}])[0]; d=(c.get('datasets') or [{}])[0]
    model=str(a.get('model_name')); ds=os.path.basename(str(d.get('path') or d.get('name')))
    rows=[]
    for p in glob.glob(f'jobs/{j}/*/agent/sessions/**/rollout-*.jsonl',recursive=True):
        try: rs=CR.responses(p)
        except Exception: continue
        t=RereadTracker(scan='all',rule='broad',natural_segment=SEG); wins=[]; k0=None; fe=None; n=0
        for kind,calls,u in rs:
            if kind=='compacted':
                w,rt,_=t.start_window()
                if w==0: k0=t.last_calls
                else: wins.append((rt,t.last_calls))
                continue
            for name,args,output in calls: t.observe(None,name,args,None)
            t.close_turn(); n+=1
        rows.append(dict(trial=p.split('/')[2],nat_f=t.nat_flagged,nat_t=t.nat_turns,k0=k0 if k0 is not None else n,wins=wins,calls=n))
    res[j]=dict(model=model,ds=ds,rows=rows)
    json.dump(res,open(OUT+'.tmp','w')); os.replace(OUT+'.tmp',OUT)
G=collections.defaultdict(lambda:dict(nf=0,nt=0,n=0,k=0,w=0,s=0,jobs=set()))
for j,v in res.items():
    g=G[(v['model'].split('/')[-1],v['ds'])]; g['jobs'].add(j)
    for r in v['rows']:
        g['s']+=1; g['nf']+=r['nat_f']; g['nt']+=r['nat_t']
        for a,b in r['wins']: g['n']+=a; g['k']+=b; g['w']+=1
print(f"{'model':18s} {'benchmark':22s} {'sess':>5s} {'nat calls':>9s} {'rho':>5s} {'windows':>7s} {'flags/win':>9s} {'calls/win':>9s} {'net r':>6s} {'r/rho':>6s}")
for (m,d),g in sorted(G.items(),key=lambda x:-x[1]['w']):
    if g['nt']<50 or g['w']<5: continue
    rho=g['nf']/g['nt']; r=(g['n']-rho*g['k'])/(1-rho)/g['w']
    print(f"{m:18s} {d:22s} {g['s']:5d} {g['nt']:9d} {rho:5.2f} {g['w']:7d} {g['n']/g['w']:9.1f} {g['k']/g['w']:9.1f} {r:6.1f} {r/rho if rho>0 else float('nan'):6.1f}")
