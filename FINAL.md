# Qwen3-4B 两个版本的代码自我修正比较

运行记录：两组最初使用 49,152 token 的服务端上下文上限。Instruct 在题 385 和 493 遇到上下文溢出，续跑时提升至 81,920，保留完整历史、已有候选及单次 8,192 token 输出预算。复跑脚本统一使用较大的服务端容量。

正式实验固定为原版 MBPP 11–510 全部 500 题 × Qwen3-4B-Instruct-2507 与 Qwen3-4B-Thinking-2507 × 六个策略，合计 6,000 个最终候选。以同一题为配对单位。每个模型独立生成一份初稿供该题六组共享。只向模型公开第一条断言，冻结全部候选后要求三条断言全部通过。参考解在容器中预检，失败即停。所有题都计入分母。[MBPP](https://github.com/google-research/google-research/tree/master/mbpp)

| 策略 | 规则 |
|---|---|
| direct | 贪心初稿 |
| resample | 公开失败后最多重采样两次，温度 0.7 |
| refine | 自我评语和修订交替三轮，温度 0.7，保留完整历史 |
| simple | 只告知失败，要求修正 |
| unit | 给出公开测试执行诊断，加载失败注明发生阶段 |
| explain | 先逐行解释，再按执行结果修正 |

后三组遵循 Chen 等附录 G.5–G.7 的零样本对话机制，贪心解码，最多十轮代码更新，公开通过后在剩余轮次内复核一次，改坏则回退。refine 迁移 Madaan 等公式 4 的反馈历史机制，将优化目标改为正确性。模型、提示措辞、预算和容器属于本项目实现。[Self-Debugging](https://arxiv.org/pdf/2304.05128) · [Self-Refine](https://arxiv.org/pdf/2303.17651)

两组均采用 BF16，top_p 1，种子 7107 加题号乘 100 加轮次，每条回复最多 8192 token。Thinking 的预算包含推理，只有结束标记后的最终回答进入历史和判题。推理耗尽预算时保留空回答并统计，按相同策略继续。比较目标是固定协议下两个检查点的表现，模型训练差异和有限预算都会影响结果。各自的官方推荐采样参数不同，不能将差值单独解释为推理的因果效果。[Instruct](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [Thinking](https://huggingface.co/Qwen/Qwen3-4B-Thinking-2507)

主要指标为每组最终通过数、相对各自初稿的修好数与改坏数、同题配对胜负和含初稿的输出开销。主要比较 unit 与 simple、explain 与 unit、同方法跨模型差异。报告截断和无最终回答次数。每个模型各运行一次，按题解释结果。运行时设置 MODEL_DIR、GPU、VLLM 和 DATASET_FILE 后执行 bash sandbox/run-final.sh instruct 或 bash sandbox/run-final.sh thinking。镜像用 docker build -f sandbox/Dockerfile -t repair-mbpp:final-2507 . 构建。
