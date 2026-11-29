# per-trial summary: task, minutes, reward, compactions, max single output, reasoning share, long responses
import json,sys,collections,glob,os,datetime as D
f=lambda s:D.datetime.fromisoformat(s.replace('Z','+00:00'))
for job in sys.argv[1:]:
    per=collections.defaultdict(list)
    for l in open(f'jobs/logs/{job}.proxy.jsonl'):
        try:d=json.loads(l)
        except ValueError:continue
        per[str(d.get('session'))[-36:]].append(d)
    for t in sorted(glob.glob(f'jobs/{job}/*__*')):
        name=os.path.basename(t).split('__')[0]
        try:
            j=json.load(open(t+'/result.json')); dur=(f(j['finished_at'])-f(j['started_at'])).total_seconds()/60
            rw=((j.get('verifier_result') or {}).get('rewards') or {}).get('reward'); ex=(j.get('exception_info') or {}).get('exception_type')
        except Exception: dur=-1;rw=None;ex='running';j={}
        sess=sorted({os.path.basename(x)[:-6][-36:] for x in glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)})
        comp=0;turns=0;outs=[];lims=[];prs=0
        for s in sess:
            cs=per.get(s,[])
            comp+=sum(1 for d in cs if d.get('kind')=='summary')
            m=[d for d in cs if d.get('kind')=='main' and d.get('status')==200]; turns+=len(m)
            outs+=[d.get('output') or 0 for d in m]; prs+=sum(d.get('reasoning') or 0 for d in m); lims+=[(d.get('decision') or {}).get('limit') for d in m if d.get('decision')]
        out=rs=0
        for cf in glob.glob(t+'/**/codex.txt',recursive=True):
            try:
                for l in open(cf,errors='ignore'):
                    if l.startswith('{"type":"turn.completed"'):
                        u=json.loads(l)['usage']; out+=u.get('output_tokens',0); rs+=u.get('reasoning_output_tokens',0)
            except Exception: pass
        if not out and outs: out=sum(outs); rs=prs  # timeouts leave no codex.txt: use the proxy log
        if rw is None:
            try:
                vr=(j.get('verifier_result') or {}).get('rewards') or {}
                rw=vr.get('core_pass_rate', vr.get('partial'))
            except Exception: pass
        lim=[int(x) for x in lims if x]
        print(f"{job[3:]:7s} {name[:34]:34s} min {dur:4.0f} reward {str(None if rw is None else round(rw,3)):6s} comp {comp:2d} turns {turns:4d} L {min(lim) if lim else 0:6d}-{max(lim) if lim else 0:6d} maxout {max(outs) if outs else 0:6d} n>15K {sum(1 for o in outs if o>15000):2d} reasoning {100*rs/out if out else 0:3.0f}% {ex or ''}")
