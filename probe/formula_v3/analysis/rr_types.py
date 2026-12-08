# 2026-12-08 (user: which re-call patterns exist after a compaction, are they all counted?)
# Per model call of the v3 (or other arm) sessions: what kind of call it is, by window position.
#   $PY analysis_psim/rr_types.py fc|dsw [arm=v3]
import os,sys,io,json,glob,re,contextlib,collections,statistics as st
sys.path.insert(0,'.')
from optlimit.reread import RereadTracker,classify_call,command_text,CMD_SPLIT,GIT_STATE
src=open('calib_reread.py').read(); exec(src[src.index('def responses'):src.index('def cost(')])
B=sys.argv[1]; ARM=sys.argv[2] if len(sys.argv)>2 else 'v3'
g={'__name__':'x'}; sys.argv=sys.argv[:1]
if B=='fc':
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/fc_cmp2.py').read(),g)
else:
    os.environ['NEED']='v3'
    with contextlib.redirect_stdout(io.StringIO()): exec(open('analysis_psim/cmp_v2.py').read(),g)
S={}
for job in g['ARMS'][ARM]:
    for t in sorted(glob.glob(f'jobs/{job}/*__*')):
        try: j=json.load(open(t+'/result.json')); name=json.load(open(t+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
        except Exception: continue
        ex=(j.get('exception_info') or {}).get('exception_type')
        if ex and ex!='AgentTimeoutError': continue
        fs=glob.glob(t+'/**/sessions/**/*.jsonl',recursive=True)
        if fs: S[name]=max(fs,key=os.path.getsize)
RUN=re.compile(r'\b(pytest|cargo\s+(?:test|build|check|run|clippy)|go\s+(?:test|build|vet|run)|npm|pnpm|yarn|npx|vitest|jest|make|tsc|python3?\s|node\s|mvn|gradle|ruff|eslint|mypy|g\+\+|gcc|clang|bundle|rake|rspec|dotnet|\./\w)')
CATS=['re-read: first read of an earlier-window file','re-read: continuation (same file, before 1st edit)','re-read: git status/diff (before 1st edit)',
      'read: file already read in THIS window (not flagged)','read: file never seen before','search/list without a file path','run/test/build','edit','other tool call']
W0=collections.Counter(); WN={'pre':collections.Counter(),'post':collections.Counter()}; nW0=0; nWN=0; pre_len=[]; Ks=[]; flagged=[]
first15=collections.Counter(); n15=0
for name,f in S.items():
    tr=RereadTracker(scan='all',rule='broad'); seen_all=set(); seen_win=set(); edit_seen=False; k=0; fl=0; pre=None; nW0+=1
    def close():
        global nWN
        if tr.window>0 and k>=3:
            nWN+=1; Ks.append(k); flagged.append(fl); pre_len.append(pre if pre is not None else k)
    for kind,calls,u in responses(f):
        if kind=='compacted':
            close(); tr.start_window(); seen_win=set(); edit_seen=False; k=0; fl=0; pre=None; continue
        cat=None; hits=[]; any_edit=False; any_read=False; any_run=False; newf=False; samef=False; nopath=False
        for nm,a,o in calls:
            ir,ie,paths=classify_call(nm,a,'all','broad'); files=[tr.canon(p) for p in paths]
            before=set(tr._reread_now)
            hit=tr.observe(None,nm,a,None)
            if hit:
                if tr._reread_now-before: hits.append(0)
                elif not paths: hits.append(2)
                else: hits.append(1)
            any_edit|=ie; any_read|=ir
            cmd=command_text(nm,a or '')
            if not ie and not ir and RUN.search(cmd): any_run=True
            if ir:
                if not files: nopath=True
                elif any(x not in seen_all for x in files): newf=True
                elif any(x in seen_win for x in files): samef=True
            seen_all|=set(files); seen_win|=set(files)
        tr.close_turn(); k+=1
        if hits: cat=CATS[min(hits)]; fl+=1
        elif any_edit: cat=CATS[7]
        elif any_run: cat=CATS[6]
        elif newf: cat=CATS[4]
        elif samef: cat=CATS[3]
        elif nopath or any_read: cat=CATS[5] if nopath else CATS[3]
        else: cat=CATS[8]
        if tr.window==0: W0[cat]+=1
        else:
            WN['post' if edit_seen else 'pre'][cat]+=1
            if k<=15: first15[cat]+=1; n15+=1
        if any_edit and not edit_seen:
            edit_seen=True; pre=k-1
    close()
t0=sum(W0.values()); tp=sum(WN['pre'].values()); tq=sum(WN['post'].values())
print(f'{B} {ARM}: {len(S)} sessions, {nWN} windows after a compaction; calls per such window mean {st.mean(Ks):.1f} median {st.median(Ks):.0f}; flagged {st.mean(flagged):.1f} ({100*sum(flagged)/sum(Ks):.0f}%)')
print(f'  calls before the first edit of a window: mean {st.mean(pre_len):.1f} median {st.median(pre_len):.0f};  windows with no edit at all {sum(1 for a,b in zip(pre_len,Ks) if a==b)}')
print(f'{"per window after a compaction":56s} {"before 1st edit":>16s} {"after 1st edit":>15s} {"total":>7s} {"share":>6s} | {"window 0 share":>14s} | first 15 calls')
for c in CATS:
    a=WN['pre'][c]/nWN; b=WN['post'][c]/nWN
    print(f'  {c:54s} {a:16.1f} {b:15.1f} {a+b:7.1f} {100*(WN["pre"][c]+WN["post"][c])/(tp+tq):5.0f}% | {100*W0[c]/t0:13.0f}% | {100*first15[c]/max(n15,1):4.0f}%')
print(f'  {"all":54s} {tp/nWN:16.1f} {tq/nWN:15.1f} {(tp+tq)/nWN:7.1f}')
