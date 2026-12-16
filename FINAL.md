# Qwen3-4B 两个版本的代码自我修正比较

运行记录：两组最初使用 49,152 token 的服务端上下文上限。Instruct 在题 385 和 493 遇到上下文溢出，续跑时提升至 81,920，保留完整历史、已有候选及单次 8,192 token 输出预算。复跑脚本统一使用较大的服务端容量。

正式实验固定为原版 MBPP 11–510 全部 500 题 × Qwen3-4B-Instruct-2507 与 Qwen3-4B-Thinking-2507 × 六个策略，合计 6,000 个最终候选。以同一题为配对单位。每个模型独立生成一份初稿供该题六组共享。只向模型公开第一条断言，冻结全部候选后要求三条断言全部通过。参考解在容器中预检，失败即停。所有题都计入分母。[MBPP](https://github.com/google-research/google-research/tree/master/mbpp)

| 策略 | 规则 |
|---|---|
| direct | 贪心初稿 |
| resample | 公开失败后最多重采样两次，温度 0.7 |
| refine | 少样本自评，按反馈停止，初稿在内最多四份代码，自评与修订均贪心，保留完整历史 |
| simple | 只告知失败，要求修正 |
| unit | 给出公开测试执行诊断，加载失败注明发生阶段 |
| explain | 先逐行解释，再按执行结果修正 |

后三组遵循 Chen 等附录 G.5–G.7 的零样本对话机制，贪心解码，最多十轮代码更新，公开通过后在剩余轮次内复核一次，改坏则回退。refine 迁移 Madaan 等公式 4 的反馈历史机制，将优化目标改为正确性。模型、提示措辞、预算和容器属于本项目实现。[Self-Debugging](https://arxiv.org/pdf/2304.05128) · [Self-Refine](https://arxiv.org/pdf/2303.17651)

两组均采用 BF16，top_p 1，种子 7107 加题号乘 100 加轮次，每条回复最多 8192 token。Thinking 的预算包含推理，只有结束标记后的最终回答进入历史和判题。推理耗尽预算时保留空回答并统计，按相同策略继续。比较目标是固定协议下两个检查点的表现，模型训练差异和有限预算都会影响结果。各自的官方推荐采样参数不同，不能将差值单独解释为推理的因果效果。[Instruct](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [Thinking](https://huggingface.co/Qwen/Qwen3-4B-Thinking-2507)

主要指标为每组最终通过数、相对各自初稿的修好数与改坏数、同题配对胜负和含初稿的输出开销。主要比较 unit 与 simple、explain 与 unit、同方法跨模型差异。报告截断和无最终回答次数。每个模型各运行一次，按题解释结果。运行时设置 MODEL_DIR、GPU、VLLM 和 DATASET_FILE 后执行 bash sandbox/run-final.sh instruct 或 bash sandbox/run-final.sh thinking。镜像用 docker build -f sandbox/Dockerfile -t repair-mbpp:final-2507 . 构建。

## Self-Refine 的停止与提交规则

[论文算法 1 和式 4](https://arxiv.org/pdf/2303.17651)允许按步数或按反馈停止。正文描述温度 0.7。[作者的 PIE 运行示例](https://github.com/madaan/self-refine#pie)指定四次尝试，[对应代码](https://github.com/madaan/self-refine/blob/main/src/pie/run.py)默认温度 0.0，首次尝试生成初稿，每次都自评。因此这里沿用作者 PIE 命令的计数与温度，保留论文所述完整反馈历史。将效率优化迁移到代码正确性，沿用本项目的共享初稿。自评、修订各提供两个自编示例，未取用正式题答案。[完整提示与决策代码](src/code_repair/self_refine.py)

1. 自评只看题面、最初公开的示例与已有对话，不获得任何执行结果。空初稿也进入自评，可要求生成完整答案。初稿计为第一个候选。
2. 去除首尾空白后，自评仅含 STOP 时停止。REVISE 后须有冒号和非空建议，剩余预算允许时才修订。标记忽略大小写。第四份代码也会自评，不能产生第五份代码。
3. 每次修订须有且仅有一个可识别的非空代码块（Python、py 或未标语言）。提取其中代码，无论能否编译、运行或通过测试都接收。无测试选择、重试或挑选最优版本。
4. 自评或修订为空、格式不符时即中止，保留当前候选。四种异常分别计数，与模型主动停止和达到上限分开。不会将文字回答当程序，也不会将空初稿从分母中删除。若所有尝试均没有产生代码，记未通过。
5. 每题最多四次自评和三次改写，含共享初稿最多八次模型调用。停止仅表示模型的判断。评测结束后按停止原因列出提交变化、修好与改坏。

## 冻结与核验

本次对两个模型各运行全部 500 道 Self-Refine。其余五种策略的调用、最终候选、评分通过只读归档导入。导入前逐题回放，要求数据、模型配置、题号和沙箱镜像完全一致。新目录不导入任何旧自评或修订，只有相同题号、相同代码哈希的参考解或对照组全测结果可以复用。程序在导入、续跑、评分和报告阶段校验五组摘要。新协议哈希覆盖评测流程与自评提示。任何混用、缺项或回放不一致都将阻止发布。

设置 CONTROL_ROOT 指向包含 final-instruct 和 final-thinking 的只读归档父目录。各模型仍使用各自的 MODEL_DIR 和 GPU。省略 CONTROL_ROOT 时从头生成全部六组。运行目录为 runs/unified-instruct 和 runs/unified-thinking。模型服务使用 81,920 上下文，单次输出预算仍为 8,192。

```bash
export PYTHONPATH="$PWD/src"
# 在各模型对应的环境内运行
bash sandbox/run-final.sh instruct
bash sandbox/run-final.sh thinking
# 两个模型均评分完成后
python -m code_repair.final_report --dataset-file "$DATASET_FILE"
```

十项主要对比仍采用同题双侧精确 McNemar 检验，统一做 Bonferroni 校正，阈值 0.05。其余分解仅作描述。逐题状态、停止原因及提交变化写入 results/final.csv，汇总与检验写入 FINAL_RESULTS.md。
