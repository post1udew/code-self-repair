# 基于自我反馈与执行反馈的代码自我修正

在 MBPP+ 上比较 Qwen3-4B 的直接生成、重采样、自我反馈和执行反馈。四组共享每题的一份初稿，最多修正两轮。仓库固定了 MBPP+ v0.2.0、EvalPlus 0.3.1、Qwen 模型 revision，以及互斥的 20 道开发题和 200 道正式题。 [MBPP+](https://github.com/evalplus/mbppplus_release/releases/tag/v0.2.0) · [EvalPlus](https://github.com/evalplus/evalplus/tree/v0.3.1) · [Qwen 模型](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)

| 组别 | 行为 |
| --- | --- |
| B0 Direct | 提交初稿 |
| B1 Resampling | 先检查初稿，再按需独立生成最多两份候选。提交第一个通过 base 的候选，或最后一份候选 |
| M1 Self-Refine | 用模型评语指导修订，评语为 `NO_CHANGE` 时停止。修订阶段只使用题面和该组自己的轨迹 |
| M2 Self-Debugging | 用首个 base 失败用例的诊断指导修订。通过 base 后停止 |

## 本地安装与验收

在仓库根目录使用 Python 3.12。分析图需要 `plots` 依赖，基础测试可用 `python -m pip install -e .` 安装核心包。

```text
python -m pip install -e ".[plots]"
python -m unittest discover -s tests -v
```

这些测试使用固定回复和模拟评分检查四组流程、恢复运行、候选网格、数据隔离与统计。真实执行需要 Linux Docker 引擎。Windows 可使用 Docker Desktop 的 Linux 容器模式，模型服务可放在 WSL2 或 Linux GPU 机器上。 [vLLM 平台要求](https://docs.vllm.ai/en/latest/getting_started/installation/gpu/)

## 运行实验

构建容器后执行 `prepare`。它校验官方压缩包的 SHA-256 和题目清单，并在容器内生成参考结果。已有官方压缩包时可传入 `--dataset-file`。

```text
docker build -f sandbox/Dockerfile -t code-self-repair-sandbox:0.1.0 .
code-repair prepare
```

在启用了 CUDA 的 Linux 环境安装 vLLM，从下面的配置启动模型。推理使用 OpenAI 兼容接口。可在 `configs/experiment.json` 中修改 `model.base_url`，服务需要密钥时通过环境变量 `CODE_REPAIR_API_KEY` 设置。

```bash
vllm serve Qwen/Qwen3-4B-Instruct-2507 \
  --revision cdbee75f17c01a7cc42f958dc650907174af0554 \
  --dtype bfloat16 --max-model-len 4096 --generation-config vllm
```

先用三道开发题做冒烟测试，再跑完整开发集。定下配置与提示词后，使用新的运行目录生成正式结果。

```text
code-repair run --split dev --limit 3 --run-dir runs/smoke
code-repair evaluate --run-dir runs/smoke
code-repair analyze --run-dir runs/smoke

code-repair run --split dev --run-dir runs/dev-001
code-repair evaluate --run-dir runs/dev-001
code-repair analyze --run-dir runs/dev-001

code-repair run --split eval --run-dir runs/eval-001
code-repair evaluate --run-dir runs/eval-001
code-repair analyze --run-dir runs/eval-001
```

运行中断时，使用相同的参数和运行目录重跑该命令。程序会复用已写入 SQLite 的调用、检查和评分。每个运行目录保存实际配置、提示词、数据文件摘要和 Docker 镜像 ID。更换提示词、模型或数据时，使用新的运行目录。只生成表格时给 `analyze` 传 `--no-plots`。

## 输出与口径

| 文件 | 内容 |
| --- | --- |
| `manifest.json` | 运行配置、提示词、数据摘要、镜像 ID 和题目清单 |
| `calls.jsonl` | 原始模型回复、提示词、解码参数、调用耗时与输入输出 token |
| `rounds.jsonl` | 每题每组每轮的代码、反馈和停止状态 |
| `base_checks.jsonl` | 按题及代码去重的公开测试执行结果 |
| `scored.jsonl` | 使用 EvalPlus 判分规则得到的 base、plus 和严格通过状态 |
| `table.csv`、`summary.json` | 分轮准确率、修复与改坏、调用成本和配对置信区间 |
| `trajectories.png`、`fixes_regressions.png`、`cost_accuracy.png` | 三张结果图 |

严格通过要求 base 和 plus 均通过。提前停止的题沿用已有候选，仍计入每轮的同一批题。修复率以初稿严格失败的题为分母，改坏率以初稿严格通过的题为分母。分析表中的比例为 0 到 1，分母为零时留空。每组的策略成本都计入一次共享初稿，`physical_model_cost` 统计实际保存的所有模型调用。公开测试次数按各组逻辑记录，实际去重后的容器调用次数和耗时也写入 `summary.json`。

生成阶段读取题面和 base 数据。候选全部落盘后，`evaluate` 才读取 plus 数据。每个候选在禁网、限时、限资源的 Linux 容器中执行。B1 和 M2 会保留通过 base 的初稿，因此报告需结合初稿 base 通过但 plus 失败的题数，以及 M1 和 M2 不同的停止规则与调用预算来解读。 [Self-Refine](https://arxiv.org/abs/2303.17651) · [Self-Debugging](https://arxiv.org/abs/2304.05128)

## 两人协作

- A 负责 `dataset.py`、`public_runner.py`、`worker.py` 和 `evaluate.py`，用真实测试容器核对反馈和判分。
- B 负责 `llm.py`、`methods.py`、`prompts/` 和 `analyze.py`，检查策略轨迹与图表。
- 共用 `schema.py` 和 `configs/experiment.json`。正式运行使用同一批冻结候选，两人从各组差异中选案例并互相复核。`data/prepared/` 和 `runs/` 保存本地产物，课程交付时从对应目录导出正式日志和结果。
