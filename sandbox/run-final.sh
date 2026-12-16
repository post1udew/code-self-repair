#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src" HF_HUB_OFFLINE=1
case "$1" in
    instruct) port=8120 ;;
    thinking) port=8121 ;;
    *) exit 2 ;;
esac
config="configs/final-$1.json"
name=$(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["model"]["name"])' "$config")
mkdir -p runs
if curl -fsS "http://127.0.0.1:$port/v1/models" >/dev/null 2>&1; then exit 1; fi
while ! nvidia-smi -i "$GPU" --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits |
    awk -F, '$1 < 100 && $2 == 0 { idle=1 } END { exit !idle }'; do sleep 60; done
CUDA_VISIBLE_DEVICES="$GPU" "$VLLM" serve "$(realpath "$MODEL_DIR")" --served-model-name "$name" \
    --dtype bfloat16 --host 127.0.0.1 --port "$port" --max-model-len 81920 --max-num-seqs 12 \
    --gpu-memory-utilization 0.87 --enforce-eager --generation-config vllm --disable-log-requests \
    > "runs/$1-server.log" 2>&1 &
server=$!
stop_server() {
    kill "$server" 2>/dev/null || true
    wait "$server" || true
}
trap stop_server EXIT
for attempt in {1..120}; do
    kill -0 "$server"
    if curl -fsS "http://127.0.0.1:$port/v1/models" >/dev/null 2>&1; then break; fi
    sleep 5
done
curl -fsS "http://127.0.0.1:$port/v1/models" >/dev/null
reuse=()
if [[ -n "${CONTROL_ROOT:-}" ]]; then
    reuse=(--reuse-controls "$CONTROL_ROOT/final-$1")
fi
python -u -m code_repair.reproduce --config "$config" --dataset-file "$DATASET_FILE" \
    --split test --run-dir "runs/unified-$1" "${reuse[@]}"
