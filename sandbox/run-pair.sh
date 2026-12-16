#!/usr/bin/env bash
# Run the two checkpoints on separate idle devices and publish only a verified pair.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src"
: "${VLLM:?}" "${DATASET_FILE:?}" "${CONTROL_ROOT:?}" "${INSTRUCT_DIR:?}" "${THINKING_DIR:?}"
mkdir -p runs
instruct_gpu=${INSTRUCT_GPU:-0}
thinking_gpu=${THINKING_GPU:-1}
[[ "$instruct_gpu" != "$thinking_gpu" ]] || exit 2
run_model() {
    local name=$1
    export GPU="$2" MODEL_DIR="$3"
    for attempt in 1 2; do
        echo "Starting $name, GPU $GPU, attempt $attempt"
        if bash sandbox/run-final.sh "$name" >> "runs/$name.log" 2>&1; then
            echo "Scored $name"
            return 0
        fi
        echo "Failed $name, attempt $attempt"
        if [[ "$attempt" == 1 ]]; then sleep 60; fi
    done
    return 1
}
run_model instruct "$instruct_gpu" "$INSTRUCT_DIR" &
first=$!
run_model thinking "$thinking_gpu" "$THINKING_DIR" &
second=$!
failed=0
wait "$first" || failed=1
wait "$second" || failed=1
[[ "$failed" == 0 ]] || exit 1
python -m code_repair.final_report --dataset-file "$DATASET_FILE"
python -m unittest discover -s tests -p 'test_final_report.py'
tar -czf runs/verified-pair.tar.gz FINAL_RESULTS.md results/final.csv \
    runs/unified-{instruct,thinking}/{manifest.json,calls.jsonl,scored.jsonl,summary.json,run.sqlite3}
sha256sum runs/verified-pair.tar.gz
echo 'Both models verified'
