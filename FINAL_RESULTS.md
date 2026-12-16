# Qwen3-4B 两个版本的代码修正表现

原版 MBPP 正式集 500 题。三条断言全部通过计为成功。每行成本含该模型的共享初稿。截断和空答按调用次数计，修好和改坏相对各自初稿计算。[实验协议](FINAL.md)

| 模型 | 策略 | 通过 | 通过率 | 修好 | 改坏 | 调用 | 输出 token | 截断 | 空答 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| instruct | direct | 318 | 63.6% | 0 | 0 | 500 | 115491 | 0 | 0 |
| instruct | resample | 333 | 66.6% | 15 | 0 | 758 | 204579 | 0 | 0 |
| instruct | refine | 324 | 64.8% | 19 | 13 | 3500 | 1216073 | 1 | 0 |
| instruct | simple | 343 | 68.6% | 25 | 0 | 2029 | 544957 | 5 | 0 |
| instruct | unit | 347 | 69.4% | 29 | 0 | 1972 | 391951 | 0 | 0 |
| instruct | explain | 343 | 68.6% | 25 | 0 | 3492 | 1147203 | 0 | 0 |
| thinking | direct | 366 | 73.2% | 0 | 0 | 500 | 1592214 | 31 | 29 |
| thinking | resample | 389 | 77.8% | 23 | 0 | 636 | 2397235 | 78 | 74 |
| thinking | refine | 323 | 64.6% | 9 | 52 | 3500 | 9902403 | 243 | 234 |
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
| refine Thinking 对 Instruct | 52 | 53 | -0.2 | 1 |
| simple Thinking 对 Instruct | 60 | 14 | +9.2 | 6.222e-07 |
| unit Thinking 对 Instruct | 67 | 15 | +10.4 | 5.257e-08 |
| explain Thinking 对 Instruct | 70 | 14 | +11.2 | 4.068e-09 |
