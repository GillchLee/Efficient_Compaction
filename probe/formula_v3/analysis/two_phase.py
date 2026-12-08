# 2026-12-08: does a re-read turn grow the prompt like a productive turn?  And the limit of a two-phase window model:
#   window = r re-read turns (growth g_r each) then n productive turns (growth g_p each); compaction at L = Ps + r g_r + n g_p
#   cost per productive turn = C_eff/n + (Ps + r g_r) + g_p (n-1)/2 + (alpha-1) g_p,
#   C_eff = C0 + r Ps + g_r r^2/2 + (alpha-1) r g_r + beta r out_r      ->  n* = sqrt(2 C_eff / g_p)
#   $PY analysis_psim/two_phase.py fc|dsw [arm=v3]
import os,sys,io,json,glob,re,contextlib,collections,statistics as st,math
sys.path.insert(0,'.')
from optlimit.reread import RereadTracker
B=sys.argv[1]; ARM=sys.argv[2] if len(sys.argv)>2 else 'v3'
src=open('analysis_psim/g_src.py').read(); G={'__name__':'x'}
sys.argv=[sys.argv[0],B,ARM]
# reuse the loader of g_src.py but keep the raw tool calls
src=src[:src.index("print(f'{B} {ARM}: {len(SES)} sessions;")].replace("dec=dec))","dec=dec,calls=c or [],cached=d.get('cached',0)))").replace("if d['kind']=='summary': wins.append([]); continue","if d['kind']=='summary': SUM.append(d); wins.append([]); continue").replace("SES=[]","SES=[];SUM=[]",1)
with contextlib.redirect_stdout(io.StringIO()): exec(src,G)
SES,SUM=G['SES'],G['SUM']; A,Bt=5.0,20.0
C0=st.mean(d.get('cached',0)+A*max(d['prompt']-d.get('cached',0),0)+Bt*d.get('output',0) for d in SUM)
rows=[]; gr=[];gp=[];orr=[];op=[]
for wins in SES:
    tr=RereadTracker(scan='all',rule='broad')
    for i,w in enumerate(wins):
        if i>0: tr.start_window()
        fl=[]
        for x in w:
            for nm,a,o in x['calls']: tr.observe(None,nm,a,None)
            fl.append(tr.close_turn())
        if i==0 or len(w)<4 or i==len(wins)-1: continue
        dec=w[-1]['dec']
        if not dec.get('limit'): continue
        sr=sp_=nr=np_=0
        for (a,b),f in zip(zip(w,w[1:]),fl):
            d=b['p']-a['p']
            if d<=0: continue
            if f: sr+=d;nr+=1;gr.append(d);orr.append(a['o'])
            else: sp_+=d;np_+=1;gp.append(d);op.append(a['o'])
        rows.append(dict(L=dec['limit'],Ps=w[0]['p'],r=dec.get('reread_turns') or 0,gh=dec['g_hat'],nfl=sum(fl),K=len(w),sr=sr,nr=nr,sp=sp_,np=np_))
print(f'{B} {ARM}: {len(rows)} windows after a compaction;  summary call cost C0 {C0/1e3:.0f}K read units')
print(f'  growth after a flagged re-read call: mean {st.mean(gr):.0f} median {st.median(gr):.0f}, output {st.mean(orr):.0f} tok;   after any other call: mean {st.mean(gp):.0f} median {st.median(gp):.0f}, output {st.mean(op):.0f} tok')
def L2(Ps,r,g_r,g_p,out_r):
    Ce=C0+r*Ps+g_r*r*r/2+(A-1)*r*g_r+Bt*r*out_r
    n=math.sqrt(2*Ce/g_p); return Ps+r*g_r+n*g_p,Ce,n
rows.sort(key=lambda x:x['L']); m=len(rows)
print('  windows by the limit v3 set:      v3 limit   g_hat   g re-read  g other   r used   two-phase limit   C_eff   productive calls n*')
for lab,a,b in (('all',0,m),('lowest quarter',0,m//4),('middle half',m//4,3*m//4),('highest quarter',3*m//4,m),('highest tenth',9*m//10,m)):
    v=rows[a:b]; g_r=sum(x['sr'] for x in v)/max(sum(x['nr'] for x in v),1); g_p=sum(x['sp'] for x in v)/max(sum(x['np'] for x in v),1)
    Ps=st.mean(x['Ps'] for x in v); r=st.mean(x['r'] for x in v)
    L,Ce,n=L2(Ps,r,g_r,g_p,st.mean(orr))
    print(f'    {lab:18s} {st.mean(x["L"] for x in v)/1e3:16.1f}K {st.mean(x["gh"] for x in v):7.0f} {g_r:10.0f} {g_p:8.0f} {r:8.1f} {L/1e3:16.1f}K {Ce/1e3:7.0f}K {n:10.1f}')
v=rows; g_r=st.mean(gr); g_p=st.mean(gp); Ps=st.mean(x['Ps'] for x in v)
print('  two-phase limit by the number of re-read turns r (pooled growths):  '+'  '.join(f'r {r}: {L2(Ps,r,g_r,g_p,st.mean(orr))[0]/1e3:.0f}K' for r in (4,6,8,12,16,20,24,28)))
print(f'  flagged calls per window raw {st.mean(x["nfl"] for x in rows):.1f}; calls per window {st.mean(x["K"] for x in rows):.1f}')
