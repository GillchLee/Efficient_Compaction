# 2026-12-07: one setting on both benchmarks.  Each fixed limit that exists on DeepSWE and Frontier-CS vs the formula arm,
# pairwise on the tasks both arms finished; aggregate = mean of the two benchmarks' log cost ratios (equal weight), bootstrap over tasks.
#   $PY analysis_psim/cross_agg.py [formula arm=v3] [r_fc=4]
# DeepSWE: total cost.  Frontier-CS: total cost and cost per productive call (sessions there run until the time budget, so the
# number of calls is not fixed by the task).
import os,sys,io,contextlib,math,random,statistics as st
F=sys.argv[1] if len(sys.argv)>1 else 'v3'; RF=float(sys.argv[2]) if len(sys.argv)>2 else 4
def ld(path,env):
    os.environ.update(env); g={'__name__':'x'}
    with contextlib.redirect_stdout(io.StringIO()): exec(open(path).read(),g)
    return g['A']
D=ld('analysis_psim/cmp_v2.py',{'NEED':'v3'}); C=ld('analysis_psim/fc_cmp2.py',{'ARMSEL':'fixed100'})
C={a:{t:v for t,v in d.items() if (not v['ex']) or v['ex']=='AgentTimeoutError'} for a,d in C.items()}
PAIRS=[('fixed 60K','fixed61','fixed60'),('fixed 80K','fixed80',None),('fixed 90K','fixed90','fixed90'),('fixed 100K','fixed100','fixed100'),('no forced compaction','native','none')]
def tot(A,a,b,names): return math.log(sum(A[a][t]['cost'] for t in names)/sum(A[b][t]['cost'] for t in names))
def ppc(A,a,b,names):
    f=lambda v:v['cost']/(v['calls']-RF*v['comp']) if v['calls']-RF*v['comp']>=5 else None
    x=[math.log(f(A[a][t])/f(A[b][t])) for t in names if f(A[a][t]) and f(A[b][t])]; return st.mean(x) if x else float('nan')
def boot(fn,names,n=300,seed=5):
    rng=random.Random(seed); return [fn([rng.choice(names) for _ in names]) for _ in range(n)]
pc=lambda x:100*(math.exp(x)-1)
print(f'fixed arm vs {F}: + means the fixed arm costs more than {F}   (se from a bootstrap over tasks)')
print(f"{'':22s} {'DeepSWE total':>22s} {'Frontier-CS total':>24s} {'Frontier-CS per prod. call':>28s} {'both (DSW total + FC total)':>30s} {'both (DSW total + FC ppc)':>28s}")
for lab,da,ca in PAIRS:
    cells=[];bd=bt=bp=None
    if da in D and F in D:
        nd=sorted(set(D[da])&set(D[F])); fd=lambda s:tot(D,da,F,s); xd=fd(nd); bd=boot(fd,nd); cells.append(f'{pc(xd):+6.1f}% ({100*st.pstdev(bd):4.1f}) n {len(nd):3d}')
    else: cells.append('-')
    if ca and ca in C:
        nc=sorted(set(C[ca])&set(C[F])); ft=lambda s:tot(C,ca,F,s); fp=lambda s:ppc(C,ca,F,s); xt=ft(nc); xp=fp(nc); bt=boot(ft,nc); bp=boot(fp,nc)
        cells.append(f'{pc(xt):+6.1f}% ({100*st.pstdev(bt):4.1f}) n {len(nc):3d}'); cells.append(f'{pc(xp):+6.1f}% ({100*st.pstdev(bp):4.1f})')
    else: cells+=['-','-']
    if bd and bt:
        cells.append(f'{pc((xd+xt)/2):+6.1f}% ({100*st.pstdev([(a+b)/2 for a,b in zip(bd,bt)]):4.1f})  P(>0) {sum((a+b)>0 for a,b in zip(bd,bt))/len(bd):.2f}')
        cells.append(f'{pc((xd+xp)/2):+6.1f}% ({100*st.pstdev([(a+b)/2 for a,b in zip(bd,bp)]):4.1f})  P(>0) {sum((a+b)>0 for a,b in zip(bd,bp))/len(bd):.2f}')
    else: cells+=['-','-']
    print(f'{lab:22s} {cells[0]:>22s} {cells[1]:>24s} {cells[2]:>28s} {cells[3]:>30s} {cells[4]:>28s}')
