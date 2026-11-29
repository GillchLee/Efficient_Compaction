#!/usr/bin/env bash
# rerun of timed-out trials with the agent limit x4 (5400 s -> 21600 s), same arm settings otherwise:
#   [ADD_FROM=<jobs,comma> EXCLUDE="<tasks>"] chain_cmp_long.sh <port> <wait_pids,comma or -> <new_job> <template_job> [task...]
# ADD_FROM: after waiting, add the tasks that ended by AgentTimeoutError in those jobs and are not in EXCLUDE.
export OPTLIMIT_PROXY_HOST=${OPTLIMIT_PROXY_HOST:?set to an address of this host that the task containers can reach}
cd "${PROBE_DIR:?set to the probe directory}"
PORT=$1; WAIT=$2; NEW=$3; TPL=$4; shift 4
if [ "$WAIT" != "-" ]; then for p in ${WAIT//,/ }; do while kill -0 "$p" 2>/dev/null; do sleep 60; done; done; sleep 60; fi
TASKS="$*"
if [ -n "${ADD_FROM:-}" ]; then
  TASKS="$TASKS $(python3 - "$ADD_FROM" "${EXCLUDE:-}" <<'PY'
import json,glob,os,sys
ex=set(sys.argv[2].split()); out=[]
for job in sys.argv[1].split(','):
    for p in sorted(glob.glob(f'jobs/{job}/*__*/result.json')):
        r=json.load(open(p))
        if (r.get('exception_info') or {}).get('exception_type')=='AgentTimeoutError':
            n=json.load(open(os.path.dirname(p)+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]
            if n not in ex and n not in out: out.append(n)
print(' '.join(out))
PY
)"
fi
echo "$(date) $NEW (template $TPL, agent limit x4) tasks: $TASKS" > jobs/logs/$NEW.chain.out
[ -z "${TASKS// /}" ] && exit 0
curl -s -m 10 http://127.0.0.1:$PORT/v1/models >/dev/null || { echo "$(date) server :$PORT not answering" >> jobs/logs/$NEW.chain.out; exit 1; }
TEMPLATE=$TPL python3 mk_cand.py $NEW openai/Inkling-2-Mini 180000 258000 3 ./data/_dl/deepswe/deep-swe-1-1 $TASKS
sed -i 's/^timeout_multiplier: 1.0$/timeout_multiplier: 1.0\nagent_timeout_multiplier: 4.0/' configs/sweep/$NEW.yaml
grep -q '^agent_timeout_multiplier: 4.0$' configs/sweep/$NEW.yaml || { echo "multiplier not set" >> jobs/logs/$NEW.chain.out; exit 1; }
HB_CONTINUE_MODE= QP_PROMPT_STDIN=1 OPTLIMIT_OPENAI_UPSTREAM=http://127.0.0.1:$PORT QP_CODEX_CUSTOM_PROVIDER=1 PYTHONPATH=$PWD bash scripts/run_job.sh configs/sweep/$NEW.yaml > jobs/logs/$NEW.launch.out 2>&1
echo "$(date) $NEW ended" >> jobs/logs/$NEW.chain.out
