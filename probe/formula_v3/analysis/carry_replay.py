# 2026-12-07: replay of File Carry-over on finished runs (nothing was carried in them): at every real compaction build the
# block the proxy would have built (tr.carry_block, budget B) and count the flagged re-read turns of the next window
# whose re-read files were all in that block (upper bound: a held file may be cut at 3K tokens, and a model that has
# the file in front of it may still open it).
#   $PY analysis_psim/carry_replay.py fc|dsw [arm=v3] [budgets=4000,8000,16000]
import os,sys,io,json,glob,contextlib,collections,statistics as st
sys.path.insert(0,'.')
from optlimit.reread import RereadTracker,classify_call
src=open('calib_reread.py').read(); exec(src[src.index('import argparse'):src.index('\nHDR')]); exec(src[src.index('def responses'):src.index('def cost(')])
B=sys.argv[1]; ARM=sys.argv[2] if len(sys.argv)>2 else 'v3'; BUD=[int(x) for x in (sys.argv[3] if len(sys.argv)>3 else '4000,8000,16000').split(',')]
g={'__name__':'x'}; _argv=sys.argv; sys.argv=sys.argv[:1]
if B=='fc':
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/fc_cmp2.py').read(),g)
else:
    os.environ['NEED']='v3'
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/cmp_v2.py').read(),g)
jobs=g['ARMS'][ARM]
S={}
for job in jobs:
    for t in sorted(glob.glob(f'jobs/{job}/*__*')):
        try: j=json.load(open(t+'/result.json')); name=json.load(open(t+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
        except Exception: continue
        ex=(j.get('exception_info') or {}).get('exception_type')
        if ex and ex!='AgentTimeoutError': continue
        fs=glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)
        if fs: S[name]=max(fs,key=os.path.getsize)
R={f:responses(f) for f in S.values()}
print(f'{B} {ARM}: {len(S)} sessions')
for bud in BUD:
    wins=0;turns=0;flag=0;cov=0;held=[];chars=[];early=[0,0]
    for f,rs in R.items():
        tr=RereadTracker(scan='all',rule='broad'); carried=set(); k=0
        for kind,calls,u in rs:
            if kind=='compacted':
                tr.start_window(); blk=tr.carry_block(bud); carried=set(tr.carried); held.append(len(carried)); chars.append(len(blk or '')); wins+=1; k=0; continue
            rf=set(); anyflag=False
            for name,a,o in calls:
                before=set(tr._reread_now)
                hit=tr.observe(None,name,a,o)
                if hit:
                    anyflag=True
                    new=tr._reread_now-before
                    if new: rf|=new
                    else:
                        ir,ie,paths=classify_call(name,a,'all','broad'); rf|={tr.canon(p) for p in paths} or {'<git state>'}
            hit=tr.close_turn(); k+=1
            if tr.window>0:
                turns+=1
                if hit:
                    flag+=1; c=bool(rf) and rf<=carried; cov+=c
                    if k<=15: early[0]+=1; early[1]+=c
    print(f'  budget {bud//1000:2d}K: windows {wins}, block {st.mean(chars)/3.5/1e3 if chars else 0:.1f}K tokens with {st.mean(held) if held else 0:.1f} files;  flagged re-read turns {flag/max(wins,1):.1f} per window ({100*flag/max(turns,1):.0f}% of turns), fully inside the block {cov/max(wins,1):.1f} per window = {100*cov/max(flag,1):.0f}%;  first 15 calls: {early[0]/max(wins,1):.1f} flagged, {100*early[1]/max(early[0],1):.0f}% inside')
