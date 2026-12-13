"""Create the course report only from the two complete, matched formal runs."""
from collections import Counter
from pathlib import Path

from code_repair.audit import exact_pair
from code_repair.course import lines, require
from code_repair.reproduce import METHODS, REFINEMENTS, TURNS
from code_repair.store import read_json, write_text

IDS = set(range(11, 511))


def load_run(model):
    path = Path("runs") / f"final-{model}"
    manifest = read_json(path / "manifest.json")
    require(manifest["config"] == read_json(Path(f"configs/final-{model}.json")), "Config mismatch")
    require(manifest["split"] == "test" and manifest["task_ids"] == sorted(IDS)
            and manifest["methods"] == list(METHODS) and manifest["debug_turns"] == TURNS
            and manifest["refine_rounds"] == REFINEMENTS, "Invalid formal split or protocol")
    rows = lines(path / "scored.jsonl")
    expected = {(i, m) for i in IDS for m in METHODS}
    require(len(rows) == len(expected) and {(r["task_id"], r["method"]) for r in rows} == expected,
            "Missing or duplicate outcomes")
    require(all(r["status"] in {"pass", "fail", "timeout"} for r in rows), "Unknown score")
    passed = {m: {r["task_id"] for r in rows if r["method"] == m and r["status"] == "pass"} for m in METHODS}
    require(read_json(path / "summary.json") == {"n": len(IDS), "passes": {m: len(v) for m, v in passed.items()}},
            "Summary differs from individual scores")
    costs = {m: Counter() for m in METHODS}
    seen = set()
    for call in lines(path / "calls.jsonl"):
        key = call["task_id"], call["method"], call["turn"], call["phase"]
        require(key not in seen and key[:2] in expected and call["model"] == manifest["config"]["model"]["name"],
                "Unexpected call identity")
        seen.add(key)
        costs[call["method"]].update(tokens=call["completion_tokens"], calls=1,
                                     truncated=int(call["finish_reason"] == "length"),
                                     empty=int(call["missing_answer"]))
    for i in IDS:
        require((i, "direct", 0, "generate") in seen, "Missing initial generation")
        for turn in range(1, REFINEMENTS + 1):
            for phase in ("feedback", "revise"):
                require((i, "refine", turn, phase) in seen, "Missing refinement")
        for method in ("simple", "unit", "explain"):
            require(any((i, method, 1, phase) in seen for phase in ("repair", "verify")), "Missing debug call")
    return manifest, passed, costs


def main():
    runs = {name: load_run(name) for name in ("instruct", "thinking")}
    for field in ("protocol_sha256", "image_id", "dataset_sha256"):
        require(runs["instruct"][0][field] == runs["thinking"][0][field], f"Different {field}")
    report = ["# Qwen3-4B 两个版本的代码修正表现", "",
              "原版 MBPP 正式集 500 题。三条断言全部通过计为成功。每行成本含该模型的共享初稿。"
              "截断和空答按调用次数计，修好和改坏相对各自初稿计算。[实验协议](FINAL.md)", "",
              "| 模型 | 策略 | 通过 | 通过率 | 修好 | 改坏 | 调用 | 输出 token | 截断 | 空答 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    pairs = []
    for model, (_, passed, costs) in runs.items():
        base = passed["direct"]
        for method in METHODS:
            group = passed[method]
            cost = costs[method] if method == "direct" else costs[method] + costs["direct"]
            report.append(f"| {model} | {method} | {len(group)} | {len(group)/len(IDS):.1%} | "
                          f"{len(group-base)} | {len(base-group)} | {cost['calls']} | {cost['tokens']} | "
                          f"{cost['truncated']} | {cost['empty']} |")
        for a, b in (("unit", "simple"), ("explain", "unit")):
            pairs.append((f"{model} {a} 对 {b}", passed[a], passed[b]))
    for method in METHODS:
        pairs.append((f"{method} Thinking 对 Instruct", runs["thinking"][1][method], runs["instruct"][1][method]))
    report.extend(["", "## 逐题配对差异", "", "双侧精确 McNemar 检验，十项比较统一用 Bonferroni 校正。", "",
                   "| 比较 | 仅前者通过 | 仅后者通过 | 差值（百分点） | 校正 p |", "|---|---:|---:|---:|---:|"])
    for name, a, b in pairs:
        wins, losses = len(a-b), len(b-a)
        adjusted = min(1, len(pairs) * exact_pair(wins, losses))
        report.append(f"| {name} | {wins} | {losses} | {(wins-losses)/5:+.1f} | {adjusted:.4g} |")
    write_text(Path("FINAL_RESULTS.md"), "\n".join(report) + "\n")


if __name__ == "__main__":
    main()
