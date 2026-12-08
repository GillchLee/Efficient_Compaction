#!/usr/bin/env bash
# chain_fc_arm.sh + judge fix (2026-12-01, see chain_fc_rerun2.sh).  Usage: chain_fc_arm2.sh <gpu> <port> <wait_pids,comma or -> <job>...
# waits, checks no harbor proxy still forwards to :<port>, restarts Inkling on <gpu> with images on unless the
# running server there already has images on, runs each job (then a rerun pass for trials that never started).
export OPTLIMIT_PROXY_HOST=${OPTLIMIT_PROXY_HOST:?set to the address of this host that trial containers can reach}
export FRONTIER_CS_ALGORITHMIC_PATH=/home/lss/1_project/qwen_bench_probe/data/_src/frontier_cs/algorithmic
cd /home/lss/1_project/qwen_bench_probe
GPU=$1; PORT=$2; W=$3; shift 3; LOG=jobs/logs/chain_fc_arm2.$GPU.out
if [ "$W" != "-" ]; then for p in ${W//,/ }; do while kill -0 "$p" 2>/dev/null; do sleep 60; done; done; sleep 60; fi
for i in $(seq 1 120); do
  busy=0; for p in $(pgrep -f 'optlimit.serve|optlimit/serve' 2>/dev/null); do tr '\0' '\n' < /proc/$p/environ 2>/dev/null | grep -q "OPTLIMIT_OPENAI_UPSTREAM=http://127.0.0.1:$PORT" && busy=1; done
  [ $busy = 0 ] && break; sleep 60
done
[ $busy = 0 ] || { echo "$(date) :$PORT still in use, stop" >> $LOG; exit 1; }
OLD=$(cat runs/vllm_inkling_$GPU.pid 2>/dev/null)
if [ -n "$OLD" ] && ps -o args= -p "$OLD" | grep -q 'vllm serve' && ps -o args= -p "$OLD" | grep -q '"image":8'; then
  echo "$(date) server $OLD on GPU $GPU already has images on" >> $LOG
else
  if [ -n "$OLD" ] && ps -o args= -p "$OLD" | grep -q 'vllm serve'; then kill "$OLD"; while kill -0 "$OLD" 2>/dev/null; do sleep 5; done; sleep 20; fi
  echo "$(date) old server ${OLD:-none} stopped; starting mm server on GPU $GPU :$PORT" >> $LOG
  VLLM=$PWD/.venv-vllm-nightly/bin/vllm PORT=$PORT bash serve_vllm_inkling_mm.sh $GPU >> $LOG 2>&1 || exit 1
fi
for J in "$@"; do
  export HOST_ARTIFACTS_PATH=$PWD/jobs/judge_logs/$J; mkdir -p $HOST_ARTIFACTS_PATH/judge/proxy
  HB_CONTINUE_MODE= QP_PROMPT_STDIN=1 OPTLIMIT_OPENAI_UPSTREAM=http://127.0.0.1:$PORT QP_CODEX_CUSTOM_PROVIDER=1 PYTHONPATH=$PWD bash scripts/run_job.sh configs/sweep/$J.yaml > jobs/logs/$J.launch.out 2>&1
  bash runs/chain_fc_rerun2.sh $J 999999999 ${J}r $PORT
  echo "$(date) $J done" >> $LOG
done
