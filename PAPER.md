> 历史版本，已停用。当前实验见[统一协议](FINAL.md)。

# 原版 MBPP 的机制复现

先验证运行协议，旧项目的 EvalPlus 结果只作探索记录。新入口独立使用 Google Research 原版 MBPP 的 11–510 共 500 题。验证取 511–530。题面包含第一条断言，生成过程只允许反馈这一条。所有候选冻结后，执行三条断言判定最终通过。参考解预检在 Docker 内执行，测试夹具在程序定义后初始化。原始文件 SHA-256 固定为 ccf64ceae9c5403bf50a044cb6d505bfd2a2963ee58338ba268fd65beab92a9f。[原始数据与划分](https://github.com/google-research/google-research/tree/master/mbpp)

结题数据来自 f347ae6 的验证运行。此后已修正模块加载失败时的提示措辞，后续运行请用新目录。详见[结题报告](REPORT.md)。

## 协议对应

Chen 等第 4、5 节及附录 G.5–G.7 的零样本聊天实验是复现目标。direct 为单次贪心初稿。simple 只告知测试失败，unit 额外给出执行诊断，explain 每轮先逐行解释，再给执行反馈。保留所有用户和助手消息。调试与解释均使用温度 0、top_p 1，最多十轮，每轮一次代码更新。进入一轮时如已通过公开测试，允许一次复核，复核后仍通过才替换原解，随后停止。第十轮修订用尽预算后直接评分。提示词按原意改写。验证题 511 的首次试跑出现长篇推导，达到 1536 token 仍未提交完整代码。试跑单独保留，正式验证为所有分组统一增加代码单块输出约束，解释和评语允许简明文本。原论文另有轨迹反馈、少样本和多候选选择分支，此处选取三个聊天协议。[Teaching Large Language Models to Self-Debug](https://arxiv.org/pdf/2304.05128)

refine 是 Madaan 等公式 4 的正确性迁移。每轮生成可操作评语，结合所有历史版本和反馈修订，固定三轮取末稿。论文代码优化任务衡量效率，图 4 报告三轮轨迹，第 3 节同时提到 greedy 和 0.7，本项目按数值采用温度 0.7、top_p 1，使用共享贪心初稿和零样本指令。resample 是项目对照，初稿失败后最多两次温度 0.7 重采样，通过即停。两者分别报告。[Self-Refine](https://arxiv.org/pdf/2303.17651)

本地替代模型为两款 Qwen，使用各自聊天模板。每条回复上限 1536 token，种子基于题号与轮次生成。原始消息、参数、截断原因、模型版本配置及镜像 ID 随运行保存。仅提取首个 Python 或无标签围栏，保留顶层语句。检查截断和抽取问题后再解释结果。模型、提示措辞、输出上限、执行环境和评测实现均可能影响分数。

## 运行

从仓库根目录使用 Python 3.12 和已安装依赖的项目镜像。模型服务绑定本机 8119 端口，按配置设置模型名，建议上下文 32768。两个模型依次运行。将验证命令中的 validation 改为 test 并使用独立目录启动正式集。中断后使用相同参数恢复。

```bash
curl -fL https://raw.githubusercontent.com/google-research/google-research/master/mbpp/mbpp.jsonl -o data/mbpp.jsonl
docker build -f sandbox/Dockerfile -t repair-mbpp:paper-v1 .
PYTHONPATH=src python -m code_repair.reproduce --config configs/paper-4b.json --dataset-file data/mbpp.jsonl --split validation --run-dir runs/paper-4b-validation
```

每个目录的 summary.json 给出各方法通过数，scored.jsonl 提供逐题代码和判定，calls.jsonl 提供完整请求轨迹。验证重点包括首条断言隔离、成功复核与回退、失败历史、十轮上限、三轮自审和实际采样设置。
