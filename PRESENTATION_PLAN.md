# 展示 PPT 与结题报告设计（v2：章节式结构，与报告统一）

> 定位：展示 6 分钟、11 页（含封面与参考文献），章节顺序与报告一致：**引言 → 相关工作 → 方法 → 实验 → 结论**。
> 标题用**章节名**，不用断言式标题；每页一句副标题说明这一节讲什么、用什么数据；页面底部保留一句小结。
> 所有数字取自 `results/final.csv`、`runs/unified-*`、`runs/mbppplus-*`（远端 223 题 MBPP+ 实验，Instruct 已完成、Thinking 进行中）。

---

## 0　一页纸总览

**题目**：LLM 写代码时的自修正：反馈信息量、测试覆盖与预算的实证

**主问题**：LLM 写代码时的自修正有没有用、在什么条件下有用？
**三个子问题**：

| RQ | 问题 | 结论 | 主证据 | 对应章节 |
|---|---|---|---|---|
| RQ1 | 自修正能不能修好代码？ | 能，但净收益有限 | 500 题：direct 63.6% → 最高 69.6%（Instruct）；73.2% → 79.8%（Thinking） | 5 实验一 |
| RQ2 | 给更多信息（诊断、逐行解释）有没有用？ | 没有可测的边际价值 | 校正后 p = 1 / 1 / 0.21 / 1；explain 花 3.7 倍 token | 6 实验二 |
| RQ3 | 那是什么在限制它？ | 测试能提供的信号 | 隐藏错误 24.2% / 43.3% 修不好；题 16、134、37 | 7 实验三 |
| 延伸 | 把测试修好之后，自修正会变好吗？ | 净增变大，explain 变为最高 | MBPP+ 223 题：explain +14、unit +13；12.3% 的 base 通过候选在 plus 上失败 | 8 实验四 |

**时间预算（6:00）**：P1 0:15｜P2 0:35｜P3 0:25｜P4 0:35｜P5 0:35｜P6 0:40｜P7 0:40｜P8 0:45｜P9 0:55｜P10 0:35｜P11 0:00（不口播）

---

## A　PPT 逐页设计（11 页，章节式）

### P1　封面（0:15）

- 左上：`课程名称`
- 主标题：`LLM 写代码时的自修正`
- 副标题：`反馈信息量、测试覆盖与预算的实证`
- 右侧一句话：`同一个初稿，六种修正方式——收益从哪里来，又被什么卡住？`
- 左下：`课程项目汇报`
- 视觉：极简线稿（初稿 → 六条修正路径 → 评分）

### P2　1　引言：研究问题（0:35）

- 标题：`1　引言：研究问题`
- 副标题：`自修正是"让模型自己改代码"，已有工作报告了提升，但没说清提升从哪来、上限在哪。`
- 左（三行问题卡）：
  - RQ1　自修正能修好代码吗？净收益多大？
  - RQ2　给更多信息（诊断、逐行解释）有用吗？
  - RQ3　如果没用，是什么在限制它？
  - 延伸　把测试修好之后，结果会变吗？
- 右（一张实验设计示意）：`500 题 MBPP × 2 个模型 × 6 种策略 = 6,000 个候选`；六策略**共享同一份初稿**；只公开第 1 条断言，评分用全部 3 条
- 底部小结：`配对设计：同一道题、同一份初稿，六种策略各自修正——差异只来自修正方式。`

### P3　2　相关工作（0:25）

- 标题：`2　相关工作`
- 副标题：`四条研究线：自我反馈、执行反馈修复、自修正的收益边界、测试与评价。`
- 四栏（每条线：代表工作 + 一句话 + 与本文关系）
  - **自我反馈与语言反思**：Madaan et al., *Self-Refine*（NeurIPS 2023），模型生成反馈并迭代修改答案；Shinn et al., *Reflexion*（NeurIPS 2023），把环境反馈转成语言反思并保存到跨轮记忆。本文的 `refine` 对应前者，不包含 Reflexion 的跨轮记忆。
  - **执行反馈与代码修复**：Zhang et al., *Self-Edit*（ACL 2023），把执行结果交给故障感知编辑器；Chen et al., *Self-Debugging*（ICLR 2024），比较简单反馈、单元测试诊断和解释。本文的 `simple / unit / explain` 对应后者的三个变体。
  - **自修正的收益边界**：Olausson et al., *Is Self-Repair a Silver Bullet for Code Generation?*（ICLR 2024），发现计入成本后收益常常有限，反馈质量是瓶颈；Huang et al.（ICLR 2024）指出无外部反馈的自我纠错可能损害原答案。二者支撑本文的重采样对照、成本分析及修好/改坏指标。
  - **测试与评价**：B. Chen et al., *CodeT*（ICLR 2023），生成测试并依据执行一致性选择候选；Liu et al., *EvalPlus*（NeurIPS 2023），增强测试以暴露原基准漏判。CodeT 是候选选择而非修复方法，EvalPlus 对应本文修正测试后的复验。
- 底部小字：`MBR-Exec（Shi et al., EMNLP 2022）与 LEVER（Ni et al., ICML 2023）属于执行验证与候选选择，也是本文公开测试设置的文献背景。`
- 底部小结：`本文重点复现 Self-Refine 与 Self-Debugging 两条代表路线，其余工作用于界定成本、反馈和测试问题。`

### P4　3　方法：实验设置（0:35）

- 标题：`3　方法：实验设置`
- 副标题：`500 道 MBPP 题、两个 4B 模型、六种修正策略，统一协议、配对比较。`
- 左：数据与协议
  - 数据：MBPP 测试集 500 题（题号 11–510），每题 3 条断言
  - 公开：只给第 1 条；评分：3 条全过
  - 生成：最多 10 轮调试、8192 输出 token、温度 0 / 重采样 0.7
  - 模型：Qwen3-4B-Instruct-2507、Qwen3-4B-Thinking-2507
- 右：指标与检验
  - 通过率、修好、改坏、净增
  - 可见 / 隐藏错误拆分
  - 双侧精确 McNemar + Bonferroni（十项比较）
  - 成本：调用数、输出 token、每净增一题的 token
- 底部小结：`先冻结 6,000 个候选，再统一用全部断言评分——避免边生成边改评分的偏差。`

### P5　4　方法：六种修正策略（0:35）

- 标题：`4　方法：六种修正策略`
- 副标题：`六种策略的差别，在于模型能看到什么信息。`
- 主体：横向阶梯图（六个节点，箭头从左到右）

| 节点 | 模型看到什么 | 出处 |
|---|---|---|
| direct | 只看题面，一次成稿 | 基线 |
| resample | 公开测试没过就重采样 | 项目自加对照 |
| refine | 自评（STOP / REVISE），**无任何执行结果** | Self-Refine |
| simple | "错了" | Chen 等 · Simple |
| unit | 异常类型 + 输入 + 期望值 | Chen 等 · UT |
| explain | 诊断 + 逐行解释 | Chen 等 · UT+Expl. |

- 底部小结：`resample / refine 拿不到外部信号；simple / unit / explain 拿到的是同一条公开断言的执行结果，区别只在"给多少"。`

### P6　5　实验一：自修正的净收益（0:40）

- 标题：`5　实验一：自修正的净收益`
- 副标题：`六种策略在两个模型上的通过率、修好、改坏与成本。`
- 图 1：分组条形图，x = 六策略，y = 通过率，双色 = 两模型；**y 轴从 55% 起并标注截断**
  - Instruct：63.6 / 66.6 / 69.6 / 68.6 / 69.4 / 68.6
  - Thinking：73.2 / 77.8 / 74.0 / 77.8 / 79.8 / 79.8
- 旁注：净增 Instruct +15 ~ +30，Thinking +4 ~ +33；改坏只发生在 refine（7 / 3 题）
- 底部小结：`收益几乎全部来自"公开测试已经报错"的题：可见错误修复率 26%–41%，隐藏错误只有 4%–7%。`

### P7　6　实验二：反馈信息量的作用（0:40）

- 标题：`6　实验二：反馈信息量的作用`
- 副标题：`simple / unit / explain 三组的配对比较，以及各自的成本。`
- 图 2：配对胜负 + 成本
  - unit vs simple：Instruct 16:12，Thinking 13:3
  - explain vs unit：Instruct 7:11，Thinking 5:5
  - 校正后 p：1 / 1 / 0.2127 / 1（McNemar，Bonferroni ×10）
  - 成本：explain 输出 token 是 unit 的 3.7 倍（1,031,712 vs 276,460），净增反而少 4 题
- 底部小结：`在当前协议下，把"错了"细化成诊断、或加逐行解释，都没有带来可测的收益。`
- 来源：`检验：双侧精确 McNemar + Bonferroni；成本：runs/unified-*/calls.jsonl`

### P8　7　实验三：失败来源分析（0:45）

- 标题：`7　实验三：失败来源分析`
- 副标题：`哪些错误被修好了、哪些修不好，以及为什么。`
- 左图（图 3，漏斗）：500 → 初稿失败 182 → 可见 138 / 隐藏 44 → 六策略修复 0–2（Instruct）；Thinking：134 → 76 / 58 → 0–4
- 右（三条观察）
  - **隐藏错误修不好**：失败类型 42/44、57/58 为 `test_AssertionError`（逻辑错，不是崩溃）；六策略最好只修好 2/44、4/58
  - **机制在跑但没信号**：公开测试没报错，模型收到的只有"再检查一遍"
  - **预算错配**：耗尽十轮的题吃掉调试阶段 68%–87% 的 token，只修好 0–3 题；K=3 截断可省 35%–62%（描述性）
- case（题 16）：公开断言 `text_lowercase_underscore("aab_cbbbc") == 'Found a match!'` 只给正例 → 模型返回 `None`，参考解要 `'Not matched!'` → 六策略全败
- 底部小结：`公开断言的覆盖度决定了反馈机制的能力上限。`

### P9　8　实验四：修正测试后的复验（0:55）

- 标题：`8　实验四：修正测试后的复验`
- 副标题：`用 EvalPlus 的 MBPP+ 改写题面、把 3 条断言扩到 109 条，在 223 题上重跑六种策略。`
- 左（图 4，瀑布）：Instruct 223 题
  - 原题面 + 3 条原测试：**76.2%**
  - MBPP+ 题面 + 3 条 base：**80.3%**（题面改写 +9 题）
  - MBPP+ 题面 + 109 条：**70.9%**（测试增强 −21 题）
- 右（图 5，净增对比）：新 vs 原版同题集
  - explain **+14**（原 +7）、unit +13（+11）、simple +10（+7）、resample +9（+7）、refine +7（+8，改坏 5 题）
- 关键数字：通过 3 条 base 的 1,141 个候选里，**140 个（12.3%）在 plus 上失败**
- 底部小结：`测试更严后，通过率降了 5pp，修复净增反而变大；explain 从并列变成第一。`
- 来源：`MBPP+ v0.2.0（EvalPlus）；223 题 = 500 题 ∩ MBPP+，剔除 255（plus 载荷 3.29GB）`

### P10　9　结论与讨论（0:35）

- 标题：`9　结论与讨论`
- 副标题：`主要发现、自修正何时有用、局限。`
- 三栏（对应三层）
  1. **能修，但有限**：500 题上最好也只多修 30 题；收益几乎全部来自公开测试已报错的题
  2. **信息量不是瓶颈**：simple / unit / explain 差异不可测，explain 贵 3.7 倍
  3. **瓶颈是信号**：公开断言只覆盖一半契约；修好测试（109 条）后，净增变大、explain 变第一
- 中间一句话（大字）：`自修正的上限，不是模型能想多深，而是测试能告诉它多少。`
- 底部小字：`局限：每模型只跑一次；Thinking 推理占用 8192 token 预算（29 题空答）；MBPP+ 仅覆盖 224/500 题。`

### P11　参考文献（不口播）

- Austin et al. *Program Synthesis with Large Language Models*（MBPP）. 2021. https://arxiv.org/abs/2108.07732
- Madaan et al. *Self-Refine: Iterative Refinement with Self-Feedback*. NeurIPS 2023. https://arxiv.org/abs/2303.17651
- Shinn et al. *Reflexion: Language Agents with Verbal Reinforcement Learning*. NeurIPS 2023. https://arxiv.org/abs/2303.11366
- Zhang et al. *Self-Edit: Fault-Aware Code Editor for Code Generation*. ACL 2023. https://aclanthology.org/2023.acl-long.45/
- Chen et al. *Teaching Large Language Models to Self-Debug*. ICLR 2024. https://arxiv.org/abs/2304.05128
- Olausson et al. *Is Self-Repair a Silver Bullet for Code Generation?* ICLR 2024. https://openreview.net/forum?id=y0GJXRungR
- Huang et al. *Large Language Models Cannot Self-Correct Reasoning Yet*. ICLR 2024. https://arxiv.org/abs/2310.01798
- Shi et al. *Natural Language to Code Translation with Execution*（MBR-Exec）. EMNLP 2022. https://aclanthology.org/2022.emnlp-main.231/
- Ni et al. *LEVER: Learning to Verify Language-to-Code Generation with Execution*. ICML 2023.
- B. Chen et al. *CodeT: Code Generation with Generated Tests*. ICLR 2023. https://arxiv.org/abs/2207.10397
- Liu et al. *Is Your Code Generated by ChatGPT Really Correct?*（EvalPlus）. NeurIPS 2023. https://arxiv.org/abs/2305.01210

---

## B　六分钟口播要点（每页 2–3 句）

| 页 | 口播 |
|---|---|
| P1 | 我们问一个很朴素的问题：模型写错了代码，自己改一改，到底有没有用。 |
| P2 | 三个子问题：能不能修好、给更多信息有没有用、如果没用是什么在限制它。500 道题、两个模型、六种策略，从同一份初稿出发。 |
| P3 | 相关工作从 Self-Refine、Reflexion 的自我反馈，到 Self-Edit、Self-Debugging 的执行反馈修复；Olausson 等与 Huang 等说明收益有限且可能改坏，CodeT 与 EvalPlus 则关注测试和评价。本文复现两条代表性修复路线，重点研究反馈与测试如何限制修复。 |
| P4 | 方法是 500 道 MBPP 题，每题只公开第 1 条断言，六个策略共享同一份初稿，最后统一用 3 条断言评分。 |
| P5 | 六种策略的差别只在模型能看到什么：从什么都不看，到给异常、给输入、给逐行解释。 |
| P6 | 实验一：都能修，但涨幅不大——63.6% 到 69.6%，多修 30 题左右；改坏只发生在 refine。 |
| P7 | 实验二有点反直觉：把"错了"细化成异常、输入、期望值，甚至加逐行解释，都没有测出差异；explain 还贵了 3.7 倍。 |
| P8 | 实验三看失败来源：四分之一到四成的初稿错误，公开断言根本没报错——题 16 就是：公开断言只给了正例，模型返回 None，参考解要 'Not matched!'，六种策略全败。 |
| P9 | 实验四：用 MBPP+ 修测试，题面改写、断言从 3 条扩到 109 条。通过率降了 5 个百分点，但修复净增变大了，explain 变成第一。 |
| P10 | 结论：自修正有用，但上限由测试决定——不是模型能想多深，而是测试能告诉它多少。 |

---

## C　结题报告大纲（与 PPT 章节一一对应，可展开，不写工程细节）

> 原则：按 Intro → Related Work → Methods → Experiments → Conclusion 写；不出现 docker / sqlite / 脚本路径；协议细节与复算方法放附录。

### 1　Introduction
- 1.1 背景：LLM 写代码会出错；"自修正"（self-repair / self-refine / self-debug）是一条低成本路线
- 1.2 两条路线：无外部反馈（Self-Refine）与执行反馈（Self-Debugging）；已有工作报告提升，但提升从哪来、上限在哪并不清楚
- 1.3 研究问题：RQ1–RQ3 + 延伸（修正测试后是否改变）
- 1.4 贡献：① 统一协议下的 500 题配对对照（6 策略 × 2 模型）；② 信息量假设的阴性检验；③ 失败来源与测试缺陷的量化；④ MBPP+ 修正测试后的复验

### 2　Related Work

#### 2.1　自我反馈与语言反思

- **Madaan et al., *Self-Refine: Iterative Refinement with Self-Feedback*, NeurIPS 2023**：让同一模型生成反馈并据此迭代修改输出，不依赖外部执行器。本文的 `refine` 直接对应这一路线，用于检验纯自评能否提高代码正确性。
- **Shinn et al., *Reflexion: Language Agents with Verbal Reinforcement Learning*, NeurIPS 2023**：把环境中的二值或标量反馈转化为语言反思，并写入跨试验的情景记忆。它说明反馈既可以来自模型内部，也可以来自外部环境，但其跨轮记忆机制不在本文复现范围内。
- **写作落点**：二者共同构成“以语言反馈推动后续生成”的研究背景，本文只选择 Self-Refine 作为纯自评代表，避免把不同记忆与交互机制混为一谈。

#### 2.2　执行反馈与代码修复

- **Zhang et al., *Self-Edit: Fault-Aware Code Editor for Code Generation*, ACL 2023**：先执行生成代码，再把错误或输出信息提供给故障感知编辑器进行修改。它代表了“生成—执行—编辑”的后处理路线，与本文利用公开测试反馈修改代码的总体框架相近。
- **Chen et al., *Teaching Large Language Models to Self-Debug*, ICLR 2024**：系统比较简单反馈、单元测试执行反馈以及结合解释的反馈。本文的 `simple / unit / explain` 分别对应这三种机制，是执行反馈部分的直接复现对象。
- **Shi et al., *Natural Language to Code Translation with Execution*（MBR-Exec）, EMNLP 2022**：根据候选程序在测试输入上的执行一致性进行 MBR 解码与选择。
- **Ni et al., *LEVER: Learning to Verify Language-to-Code Generation with Execution*, ICML 2023**：训练验证器结合程序、题目与执行结果，对候选程序进行重排。
- **写作落点**：MBR-Exec 与 LEVER 是“执行验证与候选选择”，不是迭代修复算法；本文引用它们说明执行信号的使用背景及公开测试设置的来源，不宣称复现其方法。

#### 2.3　自修正的收益、成本与反馈瓶颈

- **Olausson et al., *Is Self-Repair a Silver Bullet for Code Generation?*, ICLR 2024**：在 HumanEval 与 APPS 上研究 Code Llama、GPT-3.5 和 GPT-4，发现考虑采样成本后，自修复收益往往有限，且在不同任务子集上差异明显；更强的外部反馈能显著提高修复效果。该文直接支撑本文设置 `resample` 对照、报告 token 成本，并把反馈阶段作为重点分析对象。
- **Huang et al., *Large Language Models Cannot Self-Correct Reasoning Yet*, ICLR 2024**：指出缺乏外部反馈时，模型自我纠错并不稳定，甚至可能把原本正确的答案改错。虽然任务并非代码生成，但它支撑本文区分“修好、改坏、保持不变”，而不是只报告修正后的通过率。
- **写作落点**：本文不只问“修复是否提升分数”，还问“在相同初稿与明确成本下，修复相对重采样有多少净收益”。

#### 2.4　测试生成与评价可靠性

- **B. Chen et al., *CodeT: Code Generation with Generated Tests*, ICLR 2023**：利用模型同时生成代码候选和测试用例，再根据代码与测试、代码与代码之间的执行一致性选择答案。CodeT 属于测试辅助的候选选择而非自修正，但它说明测试数量与质量会直接改变代码系统的最终表现。
- **Liu et al., *Is Your Code Generated by ChatGPT Really Correct?*（EvalPlus）, NeurIPS 2023**：通过更强测试揭示 HumanEval 与 MBPP 原测试可能漏判错误程序。本文据此使用修正后的题面和增强测试复验自修正策略，考察测试环境变化是否改变修复收益及策略排序。
- **Austin et al., *Program Synthesis with Large Language Models*, 2021**：提供 MBPP 数据集及任务划分，是本文主要实验的数据基础，而不是自修正方法来源。

#### 2.5　本文位置

本文不提出新的修复算法，而是在统一条件下比较两条代表性路线——Self-Refine 的纯自评和 Self-Debugging 的执行反馈——并结合 Olausson 等关于成本与反馈瓶颈的分析、Huang 等关于改坏风险的观点，以及 CodeT、EvalPlus 对测试作用的讨论，研究**自修正的净收益及其可观察性边界**。引用这些工作不等于全部复现：实验直接对应 Madaan 等与 Chen 等，其余论文用于研究设计、结果解释或评测构造。

### 3　Methods
- 3.1 数据与任务：MBPP 测试集 500 题（题号 11–510），每题 3 条断言
- 3.2 六种策略（表 1 + 图 0 框架图）；配对设计（共享初稿）
- 3.3 协议：公开第 1 条断言；最多 10 轮；8192 token；温度 0 / 重采样 0.7；参考解预检
- 3.4 指标：通过率、修好、改坏、净增；可见 / 隐藏错误拆分；McNemar + Bonferroni（十项）；成本
- 3.5 MBPP+ 修正实验设置：223 题（MBPP+ ∩ 11–510，剔除 255）；题面改写；3 → 109 条断言；公开断言对应输入（题 162 特殊）

### 4　Experiments
- 4.1 实验一：自修正的净收益与成本（表 2 + 图 1；修好来源分解；每净增一题 token）
- 4.2 实验二：反馈信息量的作用（四项预注册比较；explain 成本倒挂；复核波动 4.7%/5.2%；与原论文交叉验证 UT+Expl 75.6 vs UT 75.2）
- 4.3 实验三：失败来源分析
  - 隐藏错误 24.2% / 43.3%；最好只修好 2/44、4/58；失败类型是逻辑错
  - 三条路径：resample 直接 break；refine 不看执行结果；simple/unit/explain 走 verify 但无信息
  - 自评不可靠（STOP 误判 29.5% / 21.1%）；refine 改坏（题 25）
  - 预算错配：耗尽十轮占 68%–87% token；K=3 截断省 35%–62%（描述性）
  - 自带断言：Instruct 291/500 带顶层 assert，63/65 加载失败由它触发（题 42/50）
  - 测试缺陷：题 16（只给正例）、题 134（题面 vs 参考解）、题 37/337/508（断言重复）
- 4.4 实验四：MBPP+ 修正测试后的复验
  - 设计：223 题；题面改写 114/224；断言 3 → 109
  - 结果（Instruct，Thinking 待补）：70.9%（direct）/ 77.1%（explain）；净增 +9/+7/+10/+13/+14
  - 分解：题面改写 +9 题；测试增强 −21 题；12.3% base 通过候选在 plus 上失败
  - 讨论：explain 变第一（描述性，不声称显著）

### 5　Conclusion and Discussion
- 5.1 主要发现（三条，对应 RQ1–RQ3 + 延伸）
- 5.2 自修正何时有用：有可触发的信号 + 反馈与错误类型匹配；对实践：先修测试，再谈方法
- 5.3 局限：单次运行无种子方差；Thinking 29 题空答；两检查点训练方式不同；MBPP+ 只覆盖 224/500；修正实验同时改了题面与测试
- 5.4 未来工作：单变量对照（只改题面 / 只改测试）；公开断言数量 1 vs 2；预算截断的配对实验

### 附录
- A 复算方法（同 REPORT_OUTLINE 附录）
- B Thinking 空答敏感性分析
- C MBPP+ 题面改写与残余歧义 12 题清单
- D 复现与数据归档说明（不写进正文）

---

## D　图表与素材清单

| 编号 | 用在哪 | 形式 | 数据 |
|---|---|---|---|
| 图 0 | P2 / 报告 3.2 | 框架图 | 题面 → 初稿 → 六策略 → 评分 |
| 图 1 | P6 | 分组条形（截断轴） | 六策略通过率 × 两模型 |
| 图 2 | P7 | 配对胜负 + 成本 | 16:12 / 7:11 / 13:3 / 5:5；explain 3.7× |
| 图 3 | P8 | 漏斗 | 500 → 182 → 138/44 → 0–2 |
| 图 4 | P9 左 | 瀑布 | 76.2 → 80.3 → 70.9 |
| 图 5 | P9 右 | 净增对比条 | 新 +9/+7/+10/+13/+14 vs 原 +7/+8/+7/+11/+7 |
| 图 6 | 报告 4.3 | 轮次衰减双轴 | 修复轮次分布 + 累计 token |
| case | P8 / 报告 4.3 | 代码块 | 题 16、题 134、题 37 |

**待补**
- Thinking 的 MBPP+ 结果（生成中，预计 18:35 前完成）→ 填 P9 右侧、报告 4.4
- 图 4 的 Thinking 版本（若有）
- 封面线稿（可选）

---

## E　与模板的对应关系

| 模板页 | 模板作用 | 我们的对应页 |
|---|---|---|
| 1 | 封面 | P1 |
| 2–3 | 场景 + 流程 | P2 引言 |
| 4–5 | 方法 | P3 相关工作、P4–P5 方法 |
| 6 | 结果（收益） | P6 实验一 |
| 7–8 | 风险 / 反例 | P7 实验二、P8 实验三 |
| 9–16 | 更多方法与结果 | P9 实验四 |
| 17–18 | 总结 | P10 结论与讨论 |
| 19 | 参考文献 | P11 |
