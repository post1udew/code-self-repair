# 复现最终结果

仓库里有两条实验线，都以同一套生成协议运行：六种策略、最多十轮修正、只公开第一条断言、单次输出预算 8192 token、种子 7107 加题号乘 100 加轮次。

| 线 | 题集 | 入口 | 导出 |
| --- | --- | --- | --- |
| 主实验 | 原版 MBPP 11–510 共 500 题 | `code_repair.reproduce` | `results/final.csv`、`FINAL_RESULTS.md` |
| 机制复验 | MBPP+ v0.2.0 测试集 223 题 | `code_repair.mbppplus` | `results/mbppplus-final.csv`、`results/mbppplus-summary.csv` |

两条线的原始记录汇总在 `results/code-self-repair-final-results.tar.gz`。

## 环境

Linux、CUDA GPU、Docker、Python 3.12 和 vLLM。Instruct 使用 8120 端口，Thinking 使用 8121 端口，正式运行各占一张卡。

```bash
python -m pip install -e .            # 或 export PYTHONPATH="$PWD/src"
docker build -f sandbox/Dockerfile -t repair-mbpp:final-2507 .
```

正式运行的镜像 ID 为 `sha256:781ad75f88ffc069ba4472e6f9ce892f1a54fa0c3a79a1fd7cfe6c347c364107`，两次运行清单记录了同一个值。

## 数据

| 线 | 文件 | SHA-256 |
| --- | --- | --- |
| 原版 MBPP | `mbpp.jsonl` | `ccf64ceae9c5403bf50a044cb6d505bfd2a2963ee58338ba268fd65beab92a9f` |
| MBPP+ | `MbppPlus.jsonl.gz`（v0.2.0） | `af43697e8791c4c149bdfd6b489d8b5412507551ac20e28a439f650b8225db63` |

```bash
curl -fL https://raw.githubusercontent.com/google-research/google-research/master/mbpp/mbpp.jsonl -o data/mbpp.jsonl
code-repair prepare --benchmark mbpp --all-tasks \
  --dataset-file /path/to/MbppPlus.jsonl.gz --data-dir data/prepared-mbpp-full
```

`prepare` 校验官方压缩包摘要，并在容器内生成 tasks、base、plus 三份数据。MBPP+ 驱动会再次核对 `dataset_sha256`，不一致即停止。

## 主实验：原版 MBPP 500 题

协议细节见 [FINAL.md](FINAL.md)。配置为 `configs/final-instruct.json` 与 `configs/final-thinking.json`，并行 12 题。

```bash
export PYTHONPATH="$PWD/src" MODEL_DIR=<模型目录> GPU=0 VLLM=<vllm 可执行文件> DATASET_FILE="$PWD/data/mbpp.jsonl"
bash sandbox/run-final.sh instruct      # runs/unified-instruct
bash sandbox/run-final.sh thinking      # runs/unified-thinking
python -m code_repair.final_report --dataset-file "$DATASET_FILE"
```

`final_report` 会校验两份清单与协议摘要，重放每个候选的公开与全量检查，再写 `results/final.csv` 和 `FINAL_RESULTS.md`。只想重做导出时，把 `results/verified-pair.tar.gz` 解到仓库根目录即可得到两个 `runs/unified-*`。

## 机制复验：MBPP+ 223 题

与主实验的差别只有题面和判分来源：prompt 用 MBPP+ 原样题面，公开检查执行 prompt 中那条断言对应的输入，最终判分执行 base 与 plus 的全部输入。配置为 `configs/mbppplus-instruct.json` 与 `configs/mbppplus-thinking.json`，并行 8 题，并为超大题单独放宽评分容器内存与时限。

```bash
bash sandbox/run-mbppplus.sh instruct  # runs/mbppplus-instruct
bash sandbox/run-mbppplus.sh thinking  # runs/mbppplus-thinking
python -m code_repair.package_final --runs-root runs --package
```

等价的直接调用：

```bash
python -u -m code_repair.mbppplus \
  --prepared-dir data/prepared-mbpp-full --dataset-file /path/to/MbppPlus.jsonl.gz \
  --config configs/mbppplus-instruct.json --run-dir runs/mbppplus-instruct
```

- 公开断言对应的输入由驱动按断言行序算出：题 162 是 `base_input[1]`，其余 222 题是 `base_input[0]`。
- 题 255 被排除：plus 载荷约 3.29 GB，参考解评分在 20 GB 内存限制下被杀。排除集合写在 `mbppplus.EXCLUDED` 和两份运行清单里。
- `sandbox/run-mbppplus.sh` 里的模型目录、vllm 路径、prepared 目录和数据集路径是运行机器上的绝对路径，换机器需要改；脚本不设置 `PYTHONPATH`，需先导出或安装本包。

## 导出与校验

`code_repair.package_final` 依次做四件事，任何一项不一致都会中止：

1. 校验两份清单与 `configs/mbppplus-*.json`、协议摘要、题号集合、排除题和评分网格一致。
2. 重放：用保存下来的模型调用和公开测试结果重新执行 `trajectory()`，要求 2,676 个最终候选逐字一致，且每题保存的调用恰好全部消耗。
3. 写出 `results/mbppplus-final.csv` 与 `results/mbppplus-summary.csv`。
4. 加 `--package` 时重建交付压缩包，并同步写出 `results/final-results-manifest.json`。

交付包里已经带有两次运行的 `calls.jsonl`、`scored.jsonl`、`manifest.json`、`summary.json` 和 `run.sqlite3`，因此不占 GPU 也能重放和导出：

```bash
tar xzf results/code-self-repair-final-results.tar.gz
python -m code_repair.package_final --runs-root code-self-repair-final-results/mbppplus/runs --package
```

## 口径提醒

- `results/mbppplus-summary.csv` 的成本只计各策略自身的调用，共享初稿记在 `direct` 行；`FINAL_RESULTS.md`（原版 MBPP）则把共享初稿计入每个策略。
- 两条线都以 8192 输出 token 为准。曾尝试的 16k 重跑已弃用，其专用的 `--only-ids` 选项不在最终代码里；仓库中的 `mbppplus.py` 与两份正式清单的 `protocol_sha256` 一致。
- MBPP+ 的两张表使用 CRLF 行尾，与已交付文件保持一致。
