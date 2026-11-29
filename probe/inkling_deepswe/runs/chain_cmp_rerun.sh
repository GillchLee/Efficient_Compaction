#!/usr/bin/env bash
# usage: chain_cmp_rerun.sh <src_job> <harbor_pid_of_src_job> <rerun_job> <upstream_port>
# waits for <src_job> to end, then reruns once the trials that ended by an infrastructure error
# (any exception other than AgentTimeoutError, or no result at all) as <rerun_job>, same settings.
cd "${PROBE_DIR:?set to the probe directory}"
SRC=$1; PID=$2; NEW=$3; PORT=$4
while kill -0 "$PID" 2>/dev/null; do sleep 60; done
sleep 45
TASKS=$(python3 - "$SRC" <<'PY'
import json,glob,os,sys
out=[]
for d in sorted(glob.glob(f'jobs/{sys.argv[1]}/*__*')):
    name=os.path.basename(d).rsplit('__',1)[0]
    p=d+'/result.json'
    if not os.path.exists(p): out.append(name); continue
    j=json.load(open(p)); e=j.get('exception_info') or {}
    if e and e.get('exception_type')!='AgentTimeoutError': out.append(json.load(open(d+'/config.json'))['task']['path'].rstrip('/').split('/')[-1])
print(' '.join(dict.fromkeys(out)))
PY
)
echo "$(date) rerun list for $SRC: $TASKS" > jobs/logs/$NEW.chain.out
[ -z "$TASKS" ] && exit 0
TEMPLATE=$SRC python3 mk_cand.py $NEW openai/Inkling-2-Mini 180000 258000 3 ./data/_dl/deepswe/deep-swe-1-1 $TASKS
HB_CONTINUE_MODE= QP_PROMPT_STDIN=1 OPTLIMIT_OPENAI_UPSTREAM=http://127.0.0.1:$PORT QP_CODEX_CUSTOM_PROVIDER=1 PYTHONPATH=$PWD bash scripts/run_job.sh configs/sweep/$NEW.yaml > jobs/logs/$NEW.launch.out 2>&1
