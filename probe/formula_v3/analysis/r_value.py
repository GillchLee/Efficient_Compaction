# 2026-12-07: what a lower compaction cost would be worth, against what limit selection is worth.
# Model with the median in-run values of the v3 runs (calib_vars.py): cost per productive turn at the re-optimised
# limit when the re-read turns per compaction r are cut, and when only the limit is moved.
#   $PY analysis_psim/r_value.py fc|dsw
import sys,io,contextlib
g={'__name__':'x'}
with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/calib_vars.py').read(),g)
base,Lstar,J=g['base'],g['Lstar'],g['J']
L0=Lstar(base); J0=J(L0,base)
print(f'{sys.argv[1]}: median in-run world: g {base["g"]:.0f}, window start {base["L0"]+base["Lp"]:.0f}, r {base["r"]:.1f} -> L* {L0/1e3:.1f}K')
print('  limit only (r as measured): '+'  '.join(f'{int(L/1e3)}K {100*(J(L,base)/J0-1):+.1f}%' for L in (50e3,60e3,70e3,80e3,90e3,100e3,110e3,120e3) if J(L,base)<float('inf')))
for m in (0.75,0.5,0.25,0.0):
    v=dict(base,r=base['r']*m); L=Lstar(v)
    print(f'  re-read turns x{m:<4}: L* {L/1e3:5.1f}K  cost per productive turn {100*(J(L,v)/J0-1):+6.1f}%   (limit left at {L0/1e3:.1f}K: {100*(J(L0,v)/J0-1):+6.1f}%)')
for m in (0.5,):
    v=dict(base,so=base['so']*m); L=Lstar(v)
    print(f'  summary output x{m}: L* {L/1e3:5.1f}K  cost {100*(J(L,v)/J0-1):+6.1f}%')
    v=dict(base,Lp=base['Lp']*m); L=Lstar(v)
    print(f'  kept context after compaction x{m}: L* {L/1e3:5.1f}K  cost {100*(J(L,v)/J0-1):+6.1f}%')
