#!/usr/bin/env bash
# Mixed queue worker (user 2026-12-02 ~20:20: Frontier-CS fixed 90K/100K/110K sweep + DeepSWE fixed 110K).
#   queue_mix.sh <gpu> <port> <wait_pid> <fc|dsw>
# waits for <wait_pid>, then takes jobs until both queues are empty, preferred queue first:
#   runs/queue_fc_s.txt  -> Frontier-CS jobs, run with chain_fc_arm2.sh (judge fix + rerun pass)
#   runs/queue_dsw_v.txt -> DeepSWE jobs, run with chain_cmp_fy.sh (pinned proxy host + rerun pass)
cd /home/lss/1_project/qwen_bench_probe
GPU=$1; PORT=$2; W=$3; PREF=$4; LOG=jobs/logs/queue_mix.out
if kill -0 "$W" 2>/dev/null; then while kill -0 "$W" 2>/dev/null; do sleep 60; done; sleep 60; fi
pop() { flock runs/queue_mix.lock bash -c 'f=$0; j=$(head -1 "$f" 2>/dev/null); [ -n "$j" ] && sed -i 1d "$f"; echo "$j"' "$1"; }
if [ "$PREF" = fc ]; then ORDER="fc dsw"; else ORDER="dsw fc"; fi
while true; do
  J=; K=
  for q in $ORDER; do
    if [ $q = fc ]; then J=$(pop runs/queue_fc_s.txt); else J=$(pop runs/queue_dsw_v.txt); fi
    [ -n "$J" ] && { K=$q; break; }
  done
  [ -z "$J" ] && break
  echo "$(date) GPU$GPU :$PORT start $J" >> $LOG
  if [ $K = fc ]; then bash runs/chain_fc_arm2.sh $GPU $PORT - $J; else bash runs/chain_cmp_fy.sh $PORT - $J; fi
  echo "$(date) GPU$GPU :$PORT end $J" >> $LOG
done
echo "$(date) GPU$GPU :$PORT queues empty, worker ends (server left running)" >> $LOG
