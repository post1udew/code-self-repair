# 基于自我反馈与执行反馈的代码自我修正

Qwen3-4B-Instruct-2507 与 Qwen3-4B-Thinking-2507 在同一份初稿上比较六种策略：直接提交、重采样、模型自评修订（Self-Refine）、只告知失败、给出执行诊断、先解释再修正（后三组遵循 Self-Debugging）。研究问题是：从同一份初稿出发，模型依靠自身评语或程序执行反馈分别能修好多少题，代价是什么，又会改坏多少题。

## 最终结果

| 实验线 | 题集 | 汇总 | 逐题数据 | 原始记录 |
| --- | --- | --- | --- | --- |
| 主实验 | 原版 MBPP 11–510 共 500 题 | [FINAL_RESULTS.md](FINAL_RESULTS.md) | [results/final.csv](results/final.csv) | [results/verified-pair.tar.gz](results/verified-pair.tar.gz) |
| 机制复验 | MBPP+ v0.2.0 测试集 223 题 | [results/mbppplus-summary.csv](results/mbppplus-summary.csv) | [results/mbppplus-final.csv](results/mbppplus-final.csv) | 交付包内 `mbppplus/runs/` |

MBPP+ 223 题、8192 输出 token 的最终结果。判分使用 base 与 plus 的全部输入，修好与改坏相对各自模型的初稿计算：

| 策略 | Instruct 通过 | 净增 | Thinking 通过 | 净增 |
| --- | ---: | ---: | ---: | ---: |
| direct | 158（70.9%） | — | 176（78.9%） | — |
| resample | 167（74.9%） | +9 | 180（80.7%） | +4 |
| refine | 165（74.0%） | +7 | 177（79.4%） | +1 |
| simple | 168（75.3%） | +10 | 181（81.2%） | +5 |
| unit | 171（76.7%） | +13 | 181（81.2%） | +5 |
| explain | 172（77.1%） | +14 | 181（81.2%） | +5 |

两条线的全部原始记录、清单与校验值打包在 [results/code-self-repair-final-results.tar.gz](results/code-self-repair-final-results.tar.gz)。

## 文档

| 文件 | 内容 |
| --- | --- |
| [REVIEW.md](REVIEW.md) | 研究问题与直接相关的文献 |
| [FINAL.md](FINAL.md) | 主实验的统一协议、停止规则与冻结核验 |
| [REPORT_OUTLINE.md](REPORT_OUTLINE.md) | 结题报告大纲、指标与结论对应关系、典型案例 |
| [PRESENTATION_PLAN.md](PRESENTATION_PLAN.md) | 六分钟展示计划 |
| [REPRODUCE.md](REPRODUCE.md) | 两条线的环境、数据、运行与导出步骤 |

## 复现

完整步骤见 [REPRODUCE.md](REPRODUCE.md)。两条线共用同一套生成协议：六种策略、最多十轮修正、只公开第一条断言、单次输出预算 8192 token、种子 7107 加题号乘 100 加轮次。

```bash
bash sandbox/run-final.sh instruct       # 原版 MBPP，runs/unified-instruct
bash sandbox/run-final.sh thinking       # 原版 MBPP，runs/unified-thinking
python -m code_repair.final_report --dataset-file "$DATASET_FILE"

bash sandbox/run-mbppplus.sh instruct    # MBPP+，runs/mbppplus-instruct
bash sandbox/run-mbppplus.sh thinking    # MBPP+，runs/mbppplus-thinking
python -m code_repair.package_final --runs-root runs --package
```

`package_final` 会校验两份清单与协议摘要，用保存的调用重放全部候选，再写出两张表并重建交付包。交付包自带两次运行的记录，不占 GPU 也能重放导出。

## 运行目录内容

| 文件 | 内容 |
| --- | --- |
| `manifest.json` | 实际配置、题号、公开断言索引、协议摘要、数据摘要与镜像 ID |
| `calls.jsonl` | 每次模型调用的提示、解码参数、回复、耗时与 token |
| `scored.jsonl` | 每个最终候选的代码与判分状态 |
| `summary.json` | 题数与各策略通过数 |
| `run.sqlite3` | 调用、公开检查、全量评分与最终候选的完整记录 |

## 本地安装与测试

仓库根目录使用 Python 3.12。真实执行需要 Linux Docker 引擎和 CUDA 环境。

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

## 历史遗留

以下内容保留在仓库中供查阅，但不属于最终结果：早期四组协议与扩展基准（LiveCodeBench、BigCodeBench-Hard、HumanEval+）的配置 `configs/experiment*.json`、`configs/hard-*.json`、`configs/paper-*.json`，脚本 `sandbox/run-pair.sh`、`sandbox/run-hard.sh`、`sandbox/Dockerfile.hard`，以及 `code-repair run / evaluate / analyze` 阶段使用的 `prompts/` 模板与相应模块。`PAPER.md`、`REPORT.md`、`RESEARCH.md` 已在文首标注停用。
