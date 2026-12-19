# 结题报告主线与支撑材料（协作版）

> 本文件是报告的**施工图**，不是报告本身。用途：锁定主线、小标题、每节结论、支撑指标、可视化方案和典型样例，供两人分工写作。
> 所有数字均由 `results/final.csv`、`runs/unified-*/calls.jsonl`、`runs/unified-*/scored.jsonl` 复算得出，可按文末方法重跑核对。
> 状态：**待队友认领**。每节末尾的「@」是建议负责人。

---

## 0　主线

**一句话结论**

> 反馈确实能修好一部分代码，但瓶颈不在反馈的信息量，而在**测试覆盖**与**预算分配**。

这条主线的好处是：它把一个阴性结果（反馈信息量无显著收益）转化成了两个可操作的正面发现（覆盖不足、预算错配），不会让报告停在"我们什么都没测出来"。

**三层递进**

| 层 | 问题 | 结论 | 强度 |
|---|---|---|---|
| 一 | 反馈能不能修好代码？ | 能，但净收益有限：Instruct +15~+30 题，Thinking +4~+33 题 | 强（配对检验支持） |
| 二 | 更多信息（诊断、解释）有没有用？ | **没有可测的边际价值** | 阴性，但干净（十项校正后全不显著） |
| 三 | 那瓶颈在哪？ | ① 公开断言覆盖不足　② 十轮预算错配 | 强（数据直接支撑） |

**为什么这样组织**：课程报告最怕"做了一堆实验但没有结论"。把阴性结果放在第二层、作为"排除一个假设"的证据，第三层再给出真正发现，叙事是完整的。

**建议标题**：《小模型能把自己的代码改好吗？——反馈信息量、测试覆盖与预算分配的实证》

---

## 1　报告结构与小标题

### 1　研究问题与实验设计

- 三个研究问题：能否修好 / 信息量是否有边际价值 / 瓶颈在哪。
- 实验规模：原版 MBPP 测试集 500 题（题号 11–510）× 2 个模型 × 6 种策略 = 6,000 个最终候选。
- 每题每模型共享一份初稿，六个策略从同一初稿出发——**配对设计**是全部结论的基础。
- 协议要点：只公开第一条断言，冻结全部候选后要求三条全过；参考解容器预检。
- 六种策略一句话定义表（direct / resample / refine / simple / unit / explain）。
- 引用：Austin 等（MBPP）、Madaan 等（Self-Refine）、Chen 等（Self-Debugging）、Huang 等（不能自我纠错）、Liu 等（EvalPlus）。

**本节结论**：实验设计支持同题配对比较；结论适用于"整个策略 + 当前协议"，不归因于单一因素。

@待认领

### 2　反馈能修好多少？——净收益与成本

- 主表：六策略 × 两模型的通过数、通过率、修好、改坏、净增。
- **修好来源分解**（关键，勿省）：把初稿失败拆成"公开可见错误"和"公开通过但全测失败"两类，分别算修复率。
- 成本表：调用数、输出 token、**每净增一题的 token 成本**。
- 配对检验：十项双侧精确 McNemar + Bonferroni。

**本节结论**

1. 五种修正策略在两个模型上都有正净收益，改坏集中在 refine（Instruct 7 题、Thinking 3 题），其余四组改坏为 0——因为 simple/unit/explain 有"公开通过后复核失败则回退"的保护，refine 没有。
2. **可见错误的修复率远高于隐藏错误**：Instruct 26.1%（refine 最高）vs 4.5%（unit 最高）；Thinking 40.8%（explain 最高）vs 6.9%。
3. 成本效率差异巨大：Instruct 上 resample 每净增一题 5,939 token，unit 9,533，explain 41,268；Thinking 上 resample 35,001，unit 116,965，refine 398,816。

@待认领

### 3　更多信息没有可测的边际价值（阴性结果）

- 四项预注册比较：unit vs simple、explain vs unit × 两模型。
- 原始胜负：Instruct 16:12 与 7:11；Thinking 13:3 与 5:5。校正后 p 分别为 1、1、0.2127、1。
- explain 的成本代价：Instruct 上 explain 比 unit 多花 3.7 倍输出 token（1,031,712 vs 276,460），净增反而少 4 题。
- 复核波动：公开通过的题上，simple 与 unit 的首次复核请求完全相同，但两次独立解码有 4.7%（Instruct 17/362）和 5.2%（Thinking 22/424）的题文本不同——**这部分是解码噪声，不是策略差异**。

**本节结论**

> 在当前协议下，把"测试失败"细化为"具体诊断"、或在反馈前加"逐行解释"，都没有带来统计上可测的收益；explain 的额外成本是 unit 的 3.7 倍。

**写作提醒**：必须主动框定为"排除假设"，不要写成"我们失败了"。阴性结果 + 成本对比 = 有价值的结论。

**与原论文的交叉验证（答辩时最有力的回应）**

Chen 等表 1(b) 在 MBPP 上用 Codex 的结果：baseline 72.2 (n=10) → Simple 73.6 → UT 75.2 → **UT + Expl. 75.6**。UT+Expl 相对 UT 只多 0.4 个百分点。本研究"explain vs unit 校正后不显著"与原论文自身数字方向一致，**不是实现偏差**。若被质疑实现有问题，直接引用这组数字。

@待认领

### 4　瓶颈一：公开断言覆盖不足

- 漏斗：Instruct 初稿失败 182 题中，138 题公开可见（75.8%），**44 题公开通过但全测失败（24.2%）**；Thinking 初稿失败 134 题中，76 题可见，**58 题隐藏（43.3%）**。
- 隐藏错误的失败类型几乎全是 `test_AssertionError`（Instruct 42/44，Thinking 57/58）——不是崩溃，是逻辑不对。
- 隐藏错误几乎修不好：六种策略中最好的也只修好 Instruct 2/44、Thinking 4/58。
- 全方法失败：Instruct 41 题、Thinking 53 题的隐藏错误，六种策略**无一通过**。

**本节结论**

> 公开断言通过只说明局部错误消失。Thinking 有 43% 的初稿错误是公开测试看不见的，且这些题几乎无法通过反馈修复——**机制仍在运行，但拿不到可反馈的信号**：公开测试没有报错，模型收到的只有一句"再检查一遍"。这与 Liu 等关于测试覆盖的讨论一致，但本研究未使用 EvalPlus 增强测试。

**机制细节（写作时勿写错）**

协议只向模型公开第 1 条断言（`reproduce.py:179`），另外 2 条仅用于最终评分。隐藏错误的题并非"跳过反馈"，三条路径分别是：

| 策略 | 隐藏错误题上的实际行为 | 修好（Instruct / Thinking） |
|---|---|---|
| resample | 公开通过即 `break`，不重采样 | 0/44 · 0/58 |
| refine | 自评不获得任何执行结果 | 1/44 · 4/58 |
| simple / unit / explain | 走 `verify` 分支，提示仅 "Check this solution again. Correct any remaining errors and return the Python solution."（`reproduce.py:120`），无异常、无输入、无期望值 | 最多 2/44 · 4/58 |

**准确表述**：不是"反馈机制不触发"，而是"机制运行了，但公开测试未报错，无信号可反馈"。这是协议必然结果——隐藏测试的定义就是不能给模型看。结论应写成"**公开断言的覆盖度决定了反馈机制的能力上限**"。

**协议来源（勿写错归属）**

只公开第 1 条断言是 **Chen 等人的设定，且他们明确说明是沿用前人工作**。ICLR 2024 正式版 §4：

> "each problem has 3 unit tests. We follow prior work (Shi et al., 2022; Ni et al., 2023) in including the first unit test in the prompt as part of the problem description, and keeping the remaining 2 unit tests hidden for full evaluation."

即该做法源自 MBR-Exec（Shi 等）与 LEVER（Ni 等），**不是 Austin 等人的数据集规定**——MBPP 本身每题就是 3 条测试，官方 README 指定 task 11–510 为测试集。

**设计动机**（原文）：

> "the model still needs to infer the code correctness even if the predicted Python code passes the given unit test."

若 3 条全公开，"公开测试通过"即等于"正确"，模型无需自我判断，rubber duck debugging 的核心场景就消失了。保留隐藏测试是为了测量"外部信号消失后模型能否自我纠错"——这正是 `verify` 阶段存在的理由。**因此隐藏错误不是协议漏洞，而是刻意制造的测量对象。**

@待认领

### 5　瓶颈二：十轮预算的错配

**本节是报告最有新意的部分，建议重点写。**

- 耗尽十轮预算的题：Instruct 93–101 题，Thinking 35–47 题（视策略而定）。
- 这些题**几乎全部失败**（Instruct simple 0/101、unit 3/93、explain 1/97；Thinking simple 0/47、unit 3/39、explain 0/35）。
- 但它们吃掉了调试阶段 **68%–87% 的输出 token**（Instruct simple 86.7%、unit 79.2%、explain 86.7%；Thinking simple 80.6%、unit 80.6%、explain 67.7%）。
- 修复发生的轮次分布（Instruct unit）：第 1 轮 8 题、第 2 轮 5 题、第 3 轮 4 题、第 4 轮 5 题，之后合计 5 题。
- 反事实（**描述性分析，非新实验**）：

| 模型 | 策略 | K=2 保留修复 / 省 token | K=3 | K=4 |
|---|---|---|---|---|
| Instruct | simple | 50% / 71% | 67% / 62% | 67% / 51% |
| Instruct | unit | 48% / 59% | 63% / 50% | 81% / 40% |
| Instruct | explain | 56% / 64% | 80% / 54% | 84% / 45% |
| Thinking | simple | 75% / 53% | 85% / 45% | 85% / 37% |
| Thinking | unit | 79% / 47% | 90% / 40% | 90% / 33% |
| Thinking | explain | 81% / 42% | 94% / 35% | 97% / 29% |

**本节结论**

> 反馈机制的算力绝大部分花在修不好的题上。把十轮砍到三轮，可保住 63%–94% 的修复，同时省下 35%–62% 的输出 token。省下的预算可用于重采样或多次独立尝试——这是下一轮实验最值得做的事。

**表述红线**：这是对已观测轮次数据的事后反事实，不是新实验。必须写明"描述性分析"，不能写成"我们证明了截断更好"。

**与原论文的交叉验证**

Chen 等 §5 原文："We set the maximum number of debugging turns to be 10, though empirically **the successful debugging processes mostly end within 3 turns.**"（ICLR 2024 正式版）。原论文用 Codex 观察到同样的现象，本研究的轮次衰减不是实现偏差。写作时应引用这句话，并说明本研究进一步给出了成本侧的量化（耗尽十轮的题占用 68%–87% token）。

@待认领

### 6　自我反馈为什么不可靠

- **自评认可 ≠ 正确**：Instruct 主动 STOP 的 491 题中有 145 题最终未通过（**误判率 29.5%**）；Thinking 455 题中 96 题（**21.1%**）。
- **改了不等于修好**：Instruct refine 最终代码变化 395 题，其中修好 37、改坏 7、**改了仍错 129**。
- **Thinking 上 refine 几乎不工作**：466/500 题零修订（第一轮就 STOP），45 题因空答或格式错误中止，最终只有 34 题代码发生变化，净增仅 +4 题。
- **改坏的机制**：Instruct 7 题、Thinking 3 题。典型原因是模型"顺手简化"时删掉了接口必需的参数（见 case 3）。
- **模型自带断言的双刃剑**（重要发现）：Instruct 有 **291/500（58.2%）** 的初稿自带顶层 `assert`，Thinking **0/500**。Instruct 的 65 题加载阶段失败中，**63 题由自带断言触发**。这些断言多数正确暴露了真实 bug，但在协议里被记为"加载失败"而非"测试失败"。

**本节结论**

> 自我反馈的停止判断与实际正确性存在系统性偏差；模型自带的自测断言是有价值的错误信号，但当前协议把它记为加载失败，掩盖了它作为自我验证的价值。

@待认领

### 7　结论、局限与下一步

**结论**（三条，对应主线三层）

1. 反馈能带来净收益，但幅度有限，且几乎全部来自"公开测试已经暴露"的错误。
2. 在当前协议下，增加反馈信息量（诊断、解释）没有可测的边际价值。
3. 真正的瓶颈是公开断言覆盖不足与十轮预算错配，而非反馈本身的信息量。

**局限**（必须写全，这是可信度的来源）

- 每个模型只运行一次，无种子方差。
- Thinking 的推理计入 8192 token 预算：direct 有 29 题空答、refine 有 45 题格式/空答中止，跨模型差异不能单独归因于推理模式。
- 两个检查点的训练方式不同，官方推荐采样参数也不同。
- 三条断言不足以证明程序普遍正确；题 37、337、508 含逐字重复断言。
- 策略之间同时变化了多个因素（温度、停止规则、是否保护已通过初稿），差距不能全部归因于反馈文本。

**下一步**（按优先级）

1. 在公开失败的题上，把十轮预算改为三轮 + 用省下的预算做重采样，做配对比较。
2. 引入更强测试（EvalPlus 增强）重测隐藏错误池，验证"覆盖不足"假设。
3. 对 refine 做正负对照：人工植入错误，盲化混排，测检出率与误报率。

@待认领

---

## 2　宏观结果：指标 → 结论映射

写作时按此表取数，不要临时算。

| 结论 | 需要的指标 | 数据来源 | 关键数值 |
|---|---|---|---|
| 反馈有正净收益 | 通过数、修好、改坏、净增 | `final.csv` | Instruct +15/+30/+25/+29/+25；Thinking +23/+4/+23/+33/+33 |
| 改坏只发生在 refine | 改坏数按策略 | `final.csv` | refine 7 / 3，其余四组全 0 |
| 信息量无边际价值 | 配对胜负、McNemar p | `final.csv` | 16:12、7:11、13:3、5:5；校正 p 1 / 1 / 0.2127 / 1 |
| explain 成本倒挂 | 输出 token、净增 | `calls.jsonl` + `final.csv` | Instruct explain 1,031,712 vs unit 276,460（3.7×），净增 25 vs 29 |
| 覆盖不足 | 公开通过但全测失败数、占比 | `final.csv` 的 `initial_public` 与 `direct` | Instruct 44/182（24.2%）；Thinking 58/134（43.3%） |
| 隐藏错误修不好 | 隐藏错误池上的修复率 | `final.csv` | 最好：Instruct 2/44，Thinking 4/58 |
| 隐藏错误是逻辑错不是崩溃 | 隐藏错误失败类型分布 | `final.csv` | `test_AssertionError` 占 42/44 与 57/58 |
| 预算错配 | 耗尽十轮题数、其 token 占比、修复数 | `calls.jsonl` 轮次 | Instruct simple 101 题 0 修复占 86.7% token |
| 截断可省预算 | 修复轮次分布、逐轮 token | `calls.jsonl` | K=3 保留 63–94% 修复，省 35–62% token |
| 自评不可靠 | STOP 题数、其中未通过数 | `final.csv` 的 `refine_reason` | Instruct 145/491（29.5%）；Thinking 96/455（21.1%） |
| Thinking refine 失效 | 修订份数分布、代码变化数 | `final.csv` | 466/500 零修订；仅 34 题代码变化 |
| 自带断言普遍 | 初稿含顶层 assert 的题数 | `scored.jsonl` 代码 AST | Instruct 291/500（58.2%）；Thinking 0/500 |
| 加载失败源于自带断言 | load 失败题中含 assert 的比例 | `scored.jsonl` + `final.csv` | Instruct 63/65 |
| 复核波动是解码噪声 | `verify_text_differs` | `final.csv` | Instruct 17/362（4.7%）；Thinking 22/424（5.2%） |
| 跨模型差异显著 | 逐策略配对检验 | `final.csv` | 五项校正 p < 1e-5；refine 0.1277 不显著 |
| Thinking 预算受限 | 空答数、截断数 | `calls.jsonl` | direct 空答 29；refine 45 题中止 |

**未使用的指标**（不要写进报告，避免被追问）：`refine_revisions` 的完整分布已在第 6 节用上；`summary.json` 只有通过数，信息量低于 `final.csv`。

---

## 3　可视化方案

按报告节奏排 5 张，编号对应章节。

### 图 1　六策略通过率对比（第 2 节）

- 形式：分组条形图，x = 六策略，y = 通过率，双色 = 两模型。
- y 轴从 55% 起（**必须标注截断轴**，否则差异被放大）。
- 数据：Instruct 63.6 / 66.6 / 69.6 / 68.6 / 69.4 / 68.6；Thinking 73.2 / 77.8 / 74.0 / 77.8 / 79.8 / 79.8。
- 用途：让读者一眼看到"修正策略都涨了，但涨幅不大"。

### 图 2　修复漏斗（第 2 节）

- 形式：漏斗或桑基图。
- 路径：500 题 → 初稿通过 / 初稿失败 → 公开可见错误 / 隐藏错误 → 各策略修好数。
- Instruct：500 → 318 通过 + 182 失败 → 138 可见 + 44 隐藏 → 可见修复 15–36，隐藏修复 0–2。
- Thinking：500 → 366 + 134 → 76 可见 + 58 隐藏 → 可见修复 3–31，隐藏修复 0–4。
- **这是全报告信息密度最高的一张图**，建议做成主图。

### 图 3　成本—收益散点（第 2、3 节）

- 形式：散点图，x = 额外输出 token（对数轴），y = 净增题数，点 = 策略×模型。
- 标注每个点的方法名。
- 用途：直观展示 explain 的成本倒挂和 resample 的高效率。
- 数据：Instruct (89k,+15) (485k,+30) (429k,+25) (276k,+29) (1032k,+25)；Thinking (805k,+23) (1595k,+4) (4642k,+23) (3860k,+33) (5088k,+33)。

### 图 4　轮次收益衰减（第 5 节）

- 形式：双轴组合图，x = 轮次 1–10，柱 = 该轮修复题数，线 = 累计 token 占比。
- 用途：展示"修复集中在前 3 轮，成本却线性累积"。
- 数据（Instruct unit）：修复 8 / 5 / 4 / 5 / 0 / 1 / 0 / 1 / 2 / 1。
- 建议同时画"耗尽十轮题数"作为注释。

### 图 5　失败类型分布（第 4、6 节）

- 形式：堆叠条形图，x = 模型，y = 初稿失败题数，分段 = load_ / test_ / empty / timeout。
- Instruct：182 = load 65 + test 116 + timeout 1；Thinking：134 = load 3 + test 102 + empty 29。
- 配合第 6 节的"自带断言"发现，标注 Instruct 的 63 题 load_AssertionError。

### 可选图 6　自评可靠性（第 6 节）

- 形式：混淆矩阵或堆叠条，STOP / 未通过 / 修好 / 改坏。
- Instruct：STOP 491 → 通过 346、未过 145。

---

## 4　典型样例（case）清单

全部已核对原始代码与轨迹。**建议报告正文用 4 个，附录留 2 个。**

### case 1　公开断言只给正例，隐藏错误全法失败 ★★★（第 4 节主 case）

- **题 16**，两个模型都失败。
- 题面：`text_lowercase_underscore("aab_cbbbc")==('Found a match!')`——**只给了匹配时的返回值**。
- Instruct 初稿用 `re.match(r'^[a-z]+_[a-z]+$', text)` 锚定整串；Thinking 初稿用 `re.search(r'[a-z]+_[a-z]+', text)`，不匹配时返回 `None`。
- 两个模型都公开通过、全测失败（`test_AssertionError`），**六种策略无一通过**。
- **讲点**：模型对"不匹配时该返回什么"无从推断。这不是模型能力问题，是公开断言无法约束接口契约。

### case 2　具体诊断修好了仅告知失败修不好的题 ★★★（第 3 节，Thinking 侧）

- **题 24**，Thinking，unit 与 explain 通过，simple / refine / resample 全部失败。
- 题面：`binary_to_decimal(100) == 4`——入参是**整数**。
- 初稿 `def binary_to_decimal(s)` 直接遍历 `s`，整数不可迭代 → `test_TypeError`。
- unit 诊断出 TypeError 后改成 `s = str(s)`，修好。
- **讲点**：这是 unit 对 simple 的 13:3 里的一例。具体诊断在个别题上确实有价值，但整体不显著——**用它说明"为什么阴性结果不等于方法无用"**。

### case 3　自评改坏：删掉接口必需参数 ★★★（第 6 节主 case）

- **题 25**，Instruct，direct 通过、refine 改坏。
- 初稿 `def find_Product(arr, n)` 正确（n 未使用但保留），带自测断言。
- refine 修订后变成 `def find_Product(arr)`——**删掉了 n**。
- 隐藏测试按签名调用 → `test_TypeError`。
- **讲点**：refine 的修订提示明确要求 "Keep the required function name, parameters"，模型没有遵守。**self-refine 不检查测试结果，改坏了也不会回退**——这正是它改坏 7 题而其他策略改坏 0 题的机制。

### case 4　自带断言正确暴露了真实 bug ★★（第 6 节）

- **题 42**，Instruct。初稿末尾自带 `assert find_Sum([1,2,3,1,1,4,5,6], 8) == 3`，函数返回 `1×(3-1)=2`，断言在**加载阶段**失败 → `load_AssertionError`。
- 同样 **题 50**：函数返回 `[0]` 而断言期望 `(1, [0])`，加载阶段失败；unit 修好（改为返回元组）。
- **讲点**：模型的自测断言**正确地抓住了自己的 bug**，但协议把它记为"加载失败"。这支撑"自带断言是有价值的错误信号"这一发现。
- 关联统计：Instruct 291/500 题初稿带顶层 assert，65 题 load 失败中 63 题由它触发；Thinking 0/500。

### case 5　耗尽十轮仍失败（第 5 节）

- 从 Instruct simple 的 101 题耗尽预算题中任选 1 题，展示十轮轨迹的重复性。
- **待补**：需从 `calls.jsonl` 抽取具体题号与十轮文本，核对是否出现"相同请求重复"（RESEARCH.md 记录过早期 7B 的这一现象）。
- @待认领

### case 6　推理耗尽预算导致空答（第 7 节局限）

- **题 100 / 110**，Thinking，refine 的 feedback 阶段 `finish_reason=length`、输出 8192 token、`text` 为空。
- **讲点**：Thinking 的空答不是格式问题，是推理吃掉了全部预算。跨模型比较必须声明这一限制。

---

## 5　表述红线

写作时逐条自查。

1. **不能写"解释/诊断没用"**。只能写"在当前协议下没有可测的边际价值"，并给出 p 值。
2. **不能写"隐藏错误题上反馈机制没触发"**。机制运行了，只是公开测试未报错、无信号可反馈。正确说法是"公开断言的覆盖度决定了反馈机制的能力上限"。
2. **不能把跨模型差异归因于推理模式**。两个检查点训练方式不同，官方推荐采样参数也不同，且 Thinking 有 29 题空答。
3. **不能写"截断到三轮更好"**。这是事后反事实，只能写"描述性分析显示……"。
4. **不能把 refine 与其他策略的差距归因于反馈文本**。它们同时在温度、停止规则、是否保护已通过初稿上不同。
5. **不能把 load 失败全部归因于判题器**。63/65 是模型自带断言触发的，且这些断言多数是对的。
6. **不能写"单次运行"以外的复现性**。每个模型只跑一次。
7. **不能引用 MBPP+ / HumanEval+ / LiveCodeBench / BigCodeBench 的数字**。那些是已停用的历史实验，与统一协议无关。
8. **不能省略 Bonferroni 校正**。十项比较统一校正，阈值 0.05。

---

## 6　分工建议

| 部分 | 内容 | 建议负责人 |
|---|---|---|
| A | 第 1、2 节 + 图 1、图 2、图 3 | @待认领 |
| B | 第 3、4 节 + 图 5 + case 1、case 2 | @待认领 |
| C | 第 5、6 节 + 图 4、图 6 + case 3、case 4 | @待认领 |
| D | 第 7 节 + case 5、case 6 + 全文统稿 | @待认领 |

**协作约定**

- 所有数字从 `results/final.csv` 和归档复算，不手抄 `FINAL_RESULTS.md`。
- 新增分析脚本放 `scripts/`，不要改 `src/code_repair/`。
- 图表统一用 `plots` 依赖（matplotlib），输出到 `docs/figures/`。
- 改动本文件请在对应行标注「已确认」并 @队友。

---

## 附录　数据来源与复算方式

**归档解包**

```bash
tar -xzf results/verified-pair.tar.gz
# 得到 runs/unified-instruct、runs/unified-thinking（含 calls.jsonl / scored.jsonl / manifest.json / summary.json / run.sqlite3）
```

**字段说明**

- `final.csv`（1000 行 = 500 题 × 2 模型）：`initial_public` 是初稿公开测试状态，六个策略列是**全测**状态。取值 `pass` / `empty` / `timeout` / `load_*` / `test_*`。
- `calls.jsonl`：`method` / `turn` / `phase`（generate、feedback、revise、repair、verify）/ `completion_tokens` / `finish_reason` / `missing_answer` / `messages`（含题面与公开断言）。
- `scored.jsonl`：3000 行/模型，`code` 字段是最终候选代码全文。

**本文件所有数字的复算要点**

1. 通过/修好/改坏：直接对 `final.csv` 按 `model` 分组计数。
2. 可见/隐藏错误：按 `initial_public` 与 `direct` 交叉分组。
3. 成本：`calls.jsonl` 按 `method` 累加 `completion_tokens` 与行数；策略成本需加上共享初稿 `direct` 的成本。
4. 轮次：按 `(method, task_id)` 取 `turn` 最大值；最后一次 `phase` 为 `verify` 时，修复轮次记为 `turn-1`。
5. 顶层 assert：对 `scored.jsonl` 的 `code` 做 `ast.parse`，检查 `tree.body` 中是否有 `ast.Assert`。
6. McNemar：`p = 2 × Σ C(n,k) / 2^n`（k 从 0 到 min(胜,负)），再乘 10 做 Bonferroni 校正。
