# 2026-12-07: why non-rent cost per main call rises with the limit: output vs uncached; uncached split into the
# increment since the previous call of the window (new tokens) and the rest (prefix billed again = cache miss).
#   $PY analysis_psim/lam_parts.py fc|dsw
import os,sys,io,json,contextlib,collections
B=sys.argv[1]
PR,PW,PO=0.015e-6,0.075e-6,0.30e-6
g={'__name__':'x'}
if B=='fc':
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/fc_cmp2.py').read(),g)
    arms=['fixed60','fixed100','v3']
else:
    os.environ['NEED']='v3'
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/cmp_v2.py').read(),g)
    arms=['fixed61','fixed80','fixed90','fixed100','v3']
ARMS=g['ARMS']
BINS=[0,20e3,40e3,60e3,80e3,100e3,1e9]
for a in arms:
    n=0;out=0;unc=0;miss=0;pt=0;nmiss=0
    bb=collections.defaultdict(lambda:[0,0,0,0])   # per prompt bin: calls, miss tokens, prompt tokens, calls with a miss
    for job in ARMS[a]:
        p=f'jobs/logs/{job}.proxy.jsonl'
        if not os.path.exists(p): continue
        prev={}
        for l in open(p):
            try:d=json.loads(l)
            except ValueError:continue
            if d.get('status')!=200 or d.get('kind') not in ('main','summary') or not d.get('prompt'): continue
            s=d.get('session')
            if d['kind']=='summary': prev.pop(s,None); continue
            pr=d['prompt'];c=d.get('cached') or 0;o=d.get('output') or 0;u=pr-c
            n+=1;out+=o;unc+=u;pt+=pr
            if s in prev:
                inc=max(pr-prev[s],0); ms=max(u-inc,0)
                # a miss = more than 2K of the old prefix billed again
                k=[i for i in range(len(BINS)-1) if BINS[i]<=pr<BINS[i+1]][0]
                bb[k][0]+=1;bb[k][2]+=pr
                if ms>2000: miss+=ms;nmiss+=1;bb[k][1]+=ms;bb[k][3]+=1
            prev[s]=pr
    print(f'{a:9s} calls {n}: output {out/n:6.0f} tok ({1e3*out/n*PO:.3f}m)  uncached {unc/n:6.0f} tok ({1e3*unc/n*(PW-PR):.3f}m) of which prefix billed again {miss/n:6.0f} tok ({1e3*miss/n*(PW-PR):.3f}m), in {100*nmiss/n:.1f}% of calls;  re-billed share of prompt tokens {100*miss/pt:.2f}%')
    print('           by prompt size: '+'  '.join(f'{int(BINS[k]/1e3)}K+: {100*bb[k][3]/max(bb[k][0],1):.1f}% calls, {100*bb[k][1]/max(bb[k][2],1):.2f}% tok (n {bb[k][0]})' for k in sorted(bb)))
