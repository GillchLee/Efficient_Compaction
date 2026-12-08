# 2026-12-08 (user: is the linear-growth assumption shaky? why does g predict on Frontier-CS and not on DeepSWE?)
#   $PY analysis_psim/g_lin.py fc|dsw [arm=v3]
import os,sys,io,contextlib,collections,statistics as st,math
B=sys.argv[1]; ARM=sys.argv[2] if len(sys.argv)>2 else 'v3'
src=open('analysis_psim/g_src.py').read(); G={'__name__':'x'}; sys.argv=[sys.argv[0],B,ARM]
with contextlib.redirect_stdout(io.StringIO()): exec(src[:src.index("print(f'{B} {ARM}: {len(SES)} sessions;")],G)
SES=G['SES']
# 1. shape inside a window: growth per call by position, and how far the path is from the straight line
pos=collections.defaultdict(list); r2=[]; half=[]; dev=[]; cv=[]
for wins in SES:
    for i,w in enumerate(wins):
        if i==0 or len(w)<10 or i==len(wins)-1: continue
        P=[x['p'] for x in w]; n=len(P)
        for k,(a,b) in enumerate(zip(P,P[1:])): pos[min(k//5,9)].append(b-a)
        xs=list(range(n)); mx=st.mean(xs); my=st.mean(P)
        sxx=sum((x-mx)**2 for x in xs); sxy=sum((x-mx)*(y-my) for x,y in zip(xs,P)); syy=sum((y-my)**2 for y in P)
        if syy>0: r2.append(sxy*sxy/(sxx*syy))
        h=n//2; g1=(P[h]-P[0])/h; g2=(P[-1]-P[h])/(n-1-h)
        if g1>0 and g2>0: half.append(g2/g1)
        line=[P[0]+(P[-1]-P[0])*k/(n-1) for k in range(n)]
        dev.append(max(abs(a-b) for a,b in zip(P,line))/(P[-1]-P[0]) if P[-1]>P[0] else 0)
        # rent (area above the start) actual vs the triangle of a linear path with the same end points
        area=sum(p-P[0] for p in P); tri=(P[-1]-P[0])*(n-1)/2
        if tri>0: cv.append(area/tri)
        
print(f'{B} {ARM}: windows after a compaction with >=10 calls: {len(r2)}')
print('  growth per call by position in the window (calls 1-5, 6-10, ...): '+'  '.join(f'{st.mean(pos[k]):.0f}' for k in sorted(pos)))
print(f'  straight-line fit of the prompt path: R2 median {st.median(r2):.3f}, p10 {sorted(r2)[len(r2)//10]:.3f};  largest gap from the line / window growth: median {st.median(dev):.2f}')
print(f'  growth of the second half / first half of a window: median {st.median(half):.2f}, p10 {sorted(half)[len(half)//10]:.2f}, p90 {sorted(half)[int(.9*len(half))]:.2f}')
print(f'  rent actually paid / rent of the linear path with the same ends: median {st.median(cv):.2f}, p10 {sorted(cv)[len(cv)//10]:.2f}, p90 {sorted(cv)[int(.9*len(cv))]:.2f}')
# 2. where does the variation of window growth sit: between sessions or between windows of one session?
per=[]; w0=[]
for wins in SES:
    v=[]
    for i,w in enumerate(wins):
        if len(w)<6 or i==len(wins)-1: continue
        gw=(w[-1]['p']-w[0]['p'])/(len(w)-1)
        if gw>0:
            if i==0: w0.append((math.log(gw),None))
            else: v.append(math.log(gw))
    if i>=1 and len(wins[0])>=6:
        g0=(wins[0][-1]['p']-wins[0][0]['p'])/(len(wins[0])-1)
        if g0>0 and v: w0[-1]=(math.log(g0),st.mean(v)) if w0 and w0[-1][1] is None else w0[-1]
    if len(v)>=2: per.append(v)
allv=[x for v in per for x in v]; gm=st.mean(allv)
within=sum((x-st.mean(v))**2 for v in per for x in v)/max(sum(len(v)-1 for v in per),1)
total=st.pvariance(allv); between=max(total-within,0)
print(f'  log growth of later windows ({len(allv)} windows in {len(per)} sessions, {len(allv)/len(per):.1f} per session): total sd {math.sqrt(total):.2f} = between sessions {math.sqrt(between):.2f} + within a session {math.sqrt(within):.2f};  share between sessions {100*between/total:.0f}%')
pr=[(a,b) for a,b in w0 if b is not None]
def corr(a,b):
    ma,mb=st.mean(a),st.mean(b); return sum((x-ma)*(y-mb) for x,y in zip(a,b))/math.sqrt(sum((x-ma)**2 for x in a)*sum((y-mb)**2 for y in b))
if len(pr)>5: print(f'  window 0 growth vs the mean growth of the later windows of the same session ({len(pr)} sessions): correlation {corr([a for a,_ in pr],[b for _,b in pr]):+.2f};  ratio later/window 0 median {st.median([math.exp(b-a) for a,b in pr]):.2f}')
# lag-1 within session
x=[];y=[]
for v in per:
    for a,b in zip(v,v[1:]): x.append(a);y.append(b)
print(f'  one later window vs the next one of the same session: correlation {corr(x,y):+.2f} ({len(x)} pairs)')
# output share
out=[];gr=[]
for wins in SES:
    o=[c['o'] for w in wins for c in w]; 
    if o: out.append(st.mean(o))
print(f'  output tokens per call, by session: median {st.median(out):.0f} p10 {sorted(out)[len(out)//10]:.0f} p90 {sorted(out)[int(.9*len(out))]:.0f}  (p90/p10 {sorted(out)[int(.9*len(out))]/sorted(out)[len(out)//10]:.1f}x)')
