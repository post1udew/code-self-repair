#!/usr/bin/env bash
# Run the six unified methods on the 224 MBPP+ test tasks for one checkpoint.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src" HF_HUB_OFFLINE=1
export PATH="$HOME/projects/repair-hard/.venv/bin:$PATH"
name=$1
case "$name" in
    instruct)
        port=8120
        gpu=${INSTRUCT_GPU:-0}
        model=/home/jiamin/projects/code-self-repair/models/Qwen3-4B-Instruct-2507
        ;;
    thinking)
        port=8121
        gpu=${THINKING_GPU:-1}
        model=/home/jiamin/projects/repair-final/Qwen3-4B-Thinking-2507
        ;;
    *) exit 2 ;;
esac
config="configs/mbppplus-$name.json"
vllm_bin="$HOME/projects/code-self-repair/.venv-vllm/bin/vllm"
served=$(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["model"]["name"])' "$config")
mkdir -p runs
server=""
if ! curl -fsS "http://127.0.0.1:$port/v1/models" >/dev/null 2>&1; then
    CUDA_VISIBLE_DEVICES="$gpu" "$vllm_bin" serve "$(realpath "$model")" --served-model-name "$served" \
        --dtype bfloat16 --host 127.0.0.1 --port "$port" --max-model-len 81920 --max-num-seqs 12 \
        --gpu-memory-utilization 0.87 --enforce-eager --generation-config vllm --disable-log-requests \
        > "runs/$name-server.log" 2>&1 &
    server=$!
fi
stop_server() {
    if [[ -n "$server" ]]; then
        kill "$server" 2>/dev/null || true
        wait "$server" 2>/dev/null || true
    fi
}
trap stop_server EXIT
for attempt in {1..120}; do
    if curl -fsS "http://127.0.0.1:$port/v1/models" >/dev/null 2>&1; then break; fi
    sleep 5
done
curl -fsS "http://127.0.0.1:$port/v1/models" >/dev/null
python -u -m code_repair.mbppplus \
    --prepared-dir "$HOME/projects/code-self-repair-4238516/data/prepared-mbpp-full" \
    --dataset-file "$HOME/projects/code-self-repair/.bootstrap/codex-mbppplus-v0.2.0.jsonl.gz" \
    --config "$config" --run-dir "runs/mbppplus-$name"
