#!/usr/bin/env bash
# 사용: launch_vllm.sh <GPU_INDEX>   (Qwen3.8-27B를 GPU 한 장에 띄우고, KV 캐시 용량을 검증)
# 메모리 산정: 가중치 52GiB + 런타임 오버헤드 ~5GiB + KV 캐시(64KB/토큰, 목표 ≥16GiB ≈ 250k 토큰)
set -uo pipefail
GPU=${1:?GPU index}
PORT=${PORT:-8600}
MODEL=${MODEL:?path to the Inkling-2-Mini model directory}
# served aliases: harbor's codex agent sends the part of -m after the last '/', so expose the bare name too
SERVED=${SERVED:-"thinkingmachines/Inkling-2-Mini Inkling-2-Mini"}
MIN_KV_TOKENS=${MIN_KV_TOKENS:-200000}
SC=$(cd "$(dirname "$0")" && pwd)/runs
mkdir -p "$SC"
LOG=$SC/vllm_inkling_$GPU.log

FREE=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits -i "$GPU")
TOTAL=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits -i "$GPU")
# 여유 메모리에서 4GiB는 다른 사용자 변동분으로 남긴다.
UTIL=$(python3 -c "print(round(($FREE-4096)/$TOTAL, 3))")
echo "GPU $GPU: free ${FREE}MiB / total ${TOTAL}MiB -> --gpu-memory-utilization $UTIL (~$(( (FREE-4096)/1024 ))GiB)" | tee "$LOG"

CUDA_VISIBLE_DEVICES=$GPU nohup "${VLLM:-vllm}" serve "$MODEL" --served-model-name $SERVED \
  --port "$PORT" --host 127.0.0.1 \
  --gpu-memory-utilization "$UTIL" \
  --max-model-len ${MAXLEN:-262144} \
  --limit-mm-per-prompt '{"image":8,"video":0}' \
  --enable-auto-tool-choice --tool-call-parser "${TOOL_PARSER:-inkling}" \
  --reasoning-parser inkling \
  --enable-prefix-caching \
  --enable-prompt-tokens-details \
  --max-num-seqs 8 \
  >> "$LOG" 2>&1 &
echo $! > "$SC/vllm_inkling_$GPU.pid"

# 기동 대기 (최대 15분: 52GiB 로드)
for i in $(seq 1 180); do
  if curl -sf "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then break; fi
  if ! kill -0 "$(cat "$SC/vllm_inkling_$GPU.pid")" 2>/dev/null; then echo "vLLM died; tail of log:"; tail -20 "$LOG"; exit 1; fi
  sleep 5
done
curl -sf "http://127.0.0.1:$PORT/health" >/dev/null || { echo "vLLM not healthy after 15min"; tail -20 "$LOG"; exit 1; }

# KV 캐시 용량 검증: vLLM이 로그에 "GPU KV cache size: N tokens"를 남긴다.
KV=$(grep -oE 'GPU KV cache size: *[0-9,]+ tokens' "$LOG" | tail -1 | grep -oE '[0-9,]+' | tr -d ,)
CONC=$(grep -oE 'Maximum concurrency for [0-9,]+ tokens per request: *[0-9.]+x' "$LOG" | tail -1)
echo "KV cache: ${KV:-?} tokens  (${CONC:-?})"
if [ -z "$KV" ] || [ "$KV" -lt "$MIN_KV_TOKENS" ]; then
  echo "KV cache too small (< $MIN_KV_TOKENS tokens) for a compaction run; stopping vLLM"
  kill "$(cat "$SC/vllm_inkling_$GPU.pid")"; exit 2
fi
echo "vLLM ready on :$PORT"
