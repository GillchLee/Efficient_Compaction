#!/usr/bin/env bash
# fixed-limit arm (61K) on one server, proxy address pinned to the host's own address:
#   [RERUN_FIRST=<job already running>] chain_cmp_fy.sh <upstream_port> <wait_pids,comma or -> <job>...
# run_harness_job.sh takes `hostname -I | first`, which on this host is sometimes a Docker bridge of one trial's
# network (172.x.0.1); that address disappears when the trial ends and the agents lose the proxy
# ("stream disconnected"). OPTLIMIT_PROXY_HOST pins eno1 instead.
export OPTLIMIT_PROXY_HOST=${OPTLIMIT_PROXY_HOST:?set to an address of this host that the task containers can reach}
cd "${PROBE_DIR:?set to the probe directory}"
PORT=$1; WAIT=$2; shift 2
if [ "$WAIT" != "-" ]; then for p in ${WAIT//,/ }; do while kill -0 "$p" 2>/dev/null; do sleep 60; done; done; sleep 60; fi
for i in $(seq 1 120); do curl -s -m 10 http://127.0.0.1:$PORT/v1/models >/dev/null && break; sleep 15; done
[ -n "${RERUN_FIRST:-}" ] && bash runs/chain_cmp_rerun.sh $RERUN_FIRST 999999999 ${RERUN_FIRST}r $PORT
for J in "$@"; do
  curl -s -m 10 http://127.0.0.1:$PORT/v1/models >/dev/null || { echo "$(date) server :$PORT not answering, $J not started" > jobs/logs/$J.launch.out; exit 1; }
  HB_CONTINUE_MODE= QP_PROMPT_STDIN=1 OPTLIMIT_OPENAI_UPSTREAM=http://127.0.0.1:$PORT QP_CODEX_CUSTOM_PROVIDER=1 PYTHONPATH=$PWD bash scripts/run_job.sh configs/sweep/$J.yaml > jobs/logs/$J.launch.out 2>&1
  bash runs/chain_cmp_rerun.sh $J 999999999 ${J}r $PORT
done
echo "$(date) chain on :$PORT done: ${RERUN_FIRST:-} $*" >> jobs/logs/chain_cmp_fy.$PORT.out
