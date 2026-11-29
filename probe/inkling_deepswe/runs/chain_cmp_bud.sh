#!/usr/bin/env bash
# equal-budget runs: each session stops when its inference cost reaches the budget (proxy option
# OPTLIMIT_COST_BUDGET_USD, see optlimit/proxy.py); dataset copy deep-swe-1-1-ac auto-submits uncommitted
# work when the run ends; agent wall-clock limit x4 so that only the cost budget binds.
#   chain_cmp_bud.sh <upstream_port> <wait_pids,comma or -> <budget_usd> <job>...
# each job is followed by one rerun pass (<job>r) of trials that ended by an infrastructure error.
export OPTLIMIT_PROXY_HOST=${OPTLIMIT_PROXY_HOST:?set to an address of this host that the task containers can reach}
cd "${PROBE_DIR:?set to the probe directory}"
PORT=$1; WAIT=$2; export OPTLIMIT_COST_BUDGET_USD=$3; export OPTLIMIT_BUDGET_PRICES=0.015,0.075,0.30; shift 3
DS=./data/_dl/deepswe/deep-swe-1-1-ac
if [ "$WAIT" != "-" ]; then for p in ${WAIT//,/ }; do while kill -0 "$p" 2>/dev/null; do sleep 60; done; done; sleep 60; fi
run() { HB_CONTINUE_MODE= QP_PROMPT_STDIN=1 OPTLIMIT_OPENAI_UPSTREAM=http://127.0.0.1:$PORT QP_CODEX_CUSTOM_PROVIDER=1 PYTHONPATH=$PWD bash scripts/run_job.sh configs/sweep/$1.yaml > jobs/logs/$1.launch.out 2>&1; }
for J in "$@"; do
  curl -s -m 10 http://127.0.0.1:$PORT/v1/models >/dev/null || { echo "$(date) server :$PORT not answering, $J not started" > jobs/logs/$J.launch.out; exit 1; }
  grep -q "deep-swe-1-1-ac" configs/sweep/$J.yaml && grep -q '^agent_timeout_multiplier: 4.0$' configs/sweep/$J.yaml || { echo "$(date) $J: config is not a budget config" > jobs/logs/$J.launch.out; exit 1; }
  run $J
  TASKS=$(python3 - "$J" <<'PY'
import json,glob,os,sys
out=[]
for d in sorted(glob.glob(f'jobs/{sys.argv[1]}/*__*')):
    name=json.load(open(d+'/config.json'))['task']['path'].rstrip('/').split('/')[-1]; p=d+'/result.json'
    if not os.path.exists(p): out.append(name); continue
    e=(json.load(open(p)).get('exception_info') or {}).get('exception_type')
    if e and e!='AgentTimeoutError': out.append(name)
print(' '.join(dict.fromkeys(out)))
PY
)
  echo "$(date) rerun list for $J: $TASKS" > jobs/logs/${J}r.chain.out
  if [ -n "$TASKS" ]; then TEMPLATE=$J python3 mk_cand.py ${J}r openai/Inkling-2-Mini 180000 258000 3 $DS $TASKS; run ${J}r; fi
done
echo "$(date) budget chain on :$PORT done (budget $OPTLIMIT_COST_BUDGET_USD): $*" >> jobs/logs/chain_cmp_bud.$PORT.out
