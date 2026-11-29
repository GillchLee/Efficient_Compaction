# status of the long-limit reruns and queued jobs: python3 long_status.py [job...]
import json,glob,os,sys,datetime as D,yaml
def ts(x): return D.datetime.fromisoformat(str(x).replace('Z','+00:00')).timestamp()
jobs=sys.argv[1:] or ['qf_cmp_fL','qf_cmp_nL','qf_cmp_xL1','qf_cmp_xL2','qf_cmp_xc2r','qf_cmp_xL3','qf_cmp_ya','qf_cmp_yb','qf_cmp_yc1','qf_cmp_yc2','qf_cmp_yd']
for j in jobs:
    cf=f'configs/sweep/{j}.yaml'
    if not os.path.exists(cf): print(j,'not created yet'); continue
    if not os.path.isdir(f'jobs/{j}'): print(j,'not started'); continue
    tasks=yaml.safe_load(open(cf))['datasets'][0]['task_names']; rows=[]; c={}
    for t in tasks:
        ds=[d for d in glob.glob(f'jobs/{j}/*__*') if json.load(open(d+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]==t]
        if not ds: s='waiting'
        elif not os.path.exists(ds[0]+'/result.json'): s='running %.0f min'%((D.datetime.now().timestamp()-os.path.getmtime(ds[0]+'/config.json'))/60)
        else:
            r=json.load(open(ds[0]+'/result.json')); e=(r.get('exception_info') or {}).get('exception_type'); vr=(r.get('verifier_result') or {}).get('rewards') or {}; ae=r.get('agent_execution') or {}
            try: m=(ts(ae['finished_at'])-ts(ae['started_at']))/60
            except Exception: m=0
            s=f"{e or 'ok'} {m:.0f}min reward {vr.get('reward')} f2p {vr.get('f2p_passed')}/{vr.get('f2p_total')}"
        k=s.split()[0]; c[k]=c.get(k,0)+1; rows.append((t,s))
    print(j,c)
    if len(tasks)<=12 or '-v' in sys.argv: [print('   ',t[:44].ljust(45),s) for t,s in rows]
