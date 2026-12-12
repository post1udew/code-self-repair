#!/usr/bin/env bash
# Run both models on one available GPU. Release the GPU during CPU scoring.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src" HF_HUB_OFFLINE=1
export PATH="$PWD/.venv/bin:$PATH"
mkdir -p runs
: "${MODEL_4B:?Set MODEL_4B to the local Qwen3 checkpoint}"
: "${MODEL_7B:?Set MODEL_7B to the local Coder checkpoint}"
bench=${1:?Specify livecodebench or bigcodebench-hard}
data="data/prepared-$bench"
test -f "$data/manifest.json"
stop_server() {
    if [[ -n "${server:-}" ]]; then
        kill "$server" 2>/dev/null || true
        wait "$server" || true
        server=
    fi
}
trap stop_server EXIT
for model in 4b 7b; do
    config="configs/hard-$model.json"
    checkpoint="$MODEL_4B"
    if [[ "$model" == 7b ]]; then checkpoint="$MODEL_7B"; fi
    name=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["model"]["name"])' "$config")
    while true; do
        gpu=$(nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits |
            awk -F, '$2 < 100 && $3 == 0 {print $1; exit}')
        if [[ -n "$gpu" ]]; then break; fi
        sleep 60
    done
    if curl -fsS http://127.0.0.1:8107/v1/models >/dev/null 2>&1; then exit 1; fi
    CUDA_VISIBLE_DEVICES="$gpu" "${VLLM:-vllm}" serve "$checkpoint" --served-model-name "$name" \
        --host 127.0.0.1 --port 8107 --dtype bfloat16 --max-model-len 8192 \
        --gpu-memory-utilization 0.82 --max-num-seqs 2 --generation-config vllm \
        > "runs/$model-$bench-server.log" 2>&1 &
    server=$!
    for attempt in {1..120}; do
        kill -0 "$server"
        if curl -fsS http://127.0.0.1:8107/v1/models >/dev/null 2>&1; then break; fi
        sleep 5
    done
    curl -fsS http://127.0.0.1:8107/v1/models >/dev/null
    for split in dev eval; do
        out="runs/$model-$bench-$split"
        python -m code_repair run --config "$config" --data-dir "$data" --run-dir "$out" --split "$split"
        if [[ "$split" == eval ]]; then stop_server; fi
        python -m code_repair evaluate --data-dir "$data" --run-dir "$out"
        python -m code_repair analyze --run-dir "$out"
    done
done
echo "Finished $bench"
