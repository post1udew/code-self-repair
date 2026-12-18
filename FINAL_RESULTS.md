# Qwen3-4B 两个版本的代码修正表现

原版 MBPP 正式集 500 题。三条断言全部通过计为成功。每行成本含该模型的共享初稿。截断和空答按调用次数计，修好和改坏相对各自初稿计算。[实验协议](FINAL.md)

| 模型 | 策略 | 通过 | 通过率 | 修好 | 改坏 | 调用 | 输出 token | 截断 | 空答 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| instruct | direct | 318 | 63.6% | 0 | 0 | 500 | 115491 | 0 | 0 |
| instruct | resample | 333 | 66.6% | 15 | 0 | 758 | 204579 | 0 | 0 |
| instruct | refine | 348 | 69.6% | 37 | 7 | 2230 | 600856 | 10 | 0 |
| instruct | simple | 343 | 68.6% | 25 | 0 | 2029 | 544957 | 5 | 0 |
| instruct | unit | 347 | 69.4% | 29 | 0 | 1972 | 391951 | 0 | 0 |
| instruct | explain | 343 | 68.6% | 25 | 0 | 3492 | 1147203 | 0 | 0 |
| thinking | direct | 366 | 73.2% | 0 | 0 | 500 | 1592214 | 31 | 29 |
| thinking | resample | 389 | 77.8% | 23 | 0 | 636 | 2397235 | 78 | 74 |
| thinking | refine | 370 | 74.0% | 7 | 3 | 1087 | 3187478 | 61 | 59 |
| thinking | simple | 389 | 77.8% | 23 | 0 | 1499 | 6233798 | 195 | 188 |
| thinking | unit | 399 | 79.8% | 33 | 0 | 1408 | 5452051 | 130 | 127 |
| thinking | explain | 399 | 79.8% | 33 | 0 | 2274 | 6680433 | 115 | 108 |

## 逐题配对差异

双侧精确 McNemar 检验，十项比较统一用 Bonferroni 校正。

| 比较 | 仅前者通过 | 仅后者通过 | 差值（百分点） | 校正 p |
|---|---:|---:|---:|---:|
| instruct unit 对 simple | 16 | 12 | +0.8 | 1 |
| instruct explain 对 unit | 7 | 11 | -0.8 | 1 |
| thinking unit 对 simple | 13 | 3 | +2.0 | 0.2127 |
| thinking explain 对 unit | 5 | 5 | +0.0 | 1 |
| direct Thinking 对 Instruct | 69 | 21 | +9.6 | 3.882e-06 |
| resample Thinking 对 Instruct | 73 | 17 | +11.2 | 1.948e-08 |
| refine Thinking 对 Instruct | 47 | 25 | +4.4 | 0.1277 |
| simple Thinking 对 Instruct | 60 | 14 | +9.2 | 6.222e-07 |
| unit Thinking 对 Instruct | 67 | 15 | +10.4 | 5.257e-08 |
| explain Thinking 对 Instruct | 70 | 14 | +11.2 | 4.068e-09 |

## Self-Refine 停止与提交

每题按终止原因归入一行。修好和改坏均相对共享初稿。格式或空答中止时保留当前候选，不记为主动停止。

| 模型 | 终止原因 | 题数 | 提交有变化 | 修好 | 改坏 |
|---|---|---:|---:|---:|---:|
| instruct | 自评通过 | 491 | 387 | 36 | 7 |
| instruct | 达到上限 | 9 | 8 | 1 | 0 |
| instruct | 自评为空 | 0 | 0 | 0 | 0 |
| instruct | 自评格式错误 | 0 | 0 | 0 | 0 |
| instruct | 修订为空 | 0 | 0 | 0 | 0 |
| instruct | 修订格式错误 | 0 | 0 | 0 | 0 |
| thinking | 自评通过 | 455 | 32 | 6 | 2 |
| thinking | 达到上限 | 0 | 0 | 0 | 0 |
| thinking | 自评为空 | 28 | 2 | 1 | 1 |
| thinking | 自评格式错误 | 10 | 0 | 0 | 0 |
| thinking | 修订为空 | 2 | 0 | 0 | 0 |
| thinking | 修订格式错误 | 5 | 0 | 0 | 0 |
