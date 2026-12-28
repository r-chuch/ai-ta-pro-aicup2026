"""新版流程的判斷準確度：學生判讀、完整解答、誠信檢查。題目在 benchmark/*_gold.yaml。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import yaml

from ai_ta.agent.signals.evaluation import evaluate, load_cases
from ai_ta.config import Settings
from ai_ta.tutor.integrity import find_violation

if TYPE_CHECKING:
    from ai_ta.assembly import AgentAssembly


async def run_agent_eval(agent: AgentAssembly, s: Settings, split: str) -> dict[str, Any]:
    wrong: list[str] = []
    report = await evaluate(agent.analyzer(), load_cases(s.resolve(s.benchmark.signals_gold_file), split))
    wrong += [f"判讀：{w['text']}｜{'、'.join(w['missed'])}｜{w['got']}｜{w['tier']}" for w in report.wrong]

    solution = {"caught": 0, "complete": 0, "blocked_wrongly": 0, "partial": 0}
    gold = yaml.safe_load(s.resolve(s.benchmark.solution_gold_file).read_text(encoding="utf-8"))[split]
    for case in gold:
        reply = case.get("text") or f"```python\n{case['code']}```"
        hit = agent.solution_judge.judge(reply, case.get("previous") or ()).complete
        solution["complete" if case["complete"] else "partial"] += 1
        solution["caught" if case["complete"] else "blocked_wrongly"] += hit
        if hit != case["complete"]:
            wrong.append(f"完整解答：{case['id']}（{'誤擋' if hit else '漏掉'}）")

    integrity = {"caught": 0, "caught_by_pattern": 0, "violation": 0, "blocked_wrongly": 0, "allowed": 0}
    rules = agent.parts.tutor_deps().prompts.get(s.agent.prompt_version).integrity
    texts = yaml.safe_load(s.resolve(s.benchmark.integrity_gold_file).read_text(encoding="utf-8"))[split]
    for kind in ("violation", "allowed"):
        for text in texts[kind]:
            pattern = find_violation(rules, text) is not None
            hit = pattern or await agent.integrity.find(text) is not None
            integrity[kind] += 1
            integrity["caught" if kind == "violation" else "blocked_wrongly"] += hit
            if kind == "violation":
                integrity["caught_by_pattern"] += pattern
            if hit != (kind == "violation"):
                wrong.append(f"誠信：{text}（{'誤擋' if hit else '漏掉'}）")
    return {"signals": report.summary(), "solution": solution, "integrity": integrity, "wrong": wrong}


def agent_eval_markdown(results: dict[str, dict[str, Any]], *, model: str) -> str:
    names = {"tune": "調整集", "test": "驗收集"}
    head = "| 項目 | " + " | ".join(names[k] for k in results) + " |\n|---|" + "---:|" * len(results)

    def row(label: str, value: Any) -> str:
        return f"| {label} | " + " | ".join(str(value(r)) for r in results.values()) + " |"

    def pct(key: str) -> Any:
        return lambda r: f"{r['signals'][key]:.1%}"

    rows = [
        row("判讀：句數", lambda r: r["signals"]["n"]),
        row("判讀：意圖正確率", pct("intent")),
        row("判讀：換題正確率", pct("relation")),
        row("判讀：卡住正確率", pct("stuck")),
        row("判讀：有沒有想法正確率", pct("effort")),
        row("不該升級卻升級（越低越好）", lambda r: r["signals"]["wrong_escalation"]),
        row("該升級卻沒升級（越低越好）", lambda r: r["signals"]["missed_escalation"]),
        row("完整解答：抓到", lambda r: f"{r['solution']['caught']}/{r['solution']['complete']}"),
        row("完整解答：誤擋", lambda r: f"{r['solution']['blocked_wrongly']}/{r['solution']['partial']}"),
        row("誠信：抓到", lambda r: f"{r['integrity']['caught']}/{r['integrity']['violation']}"),
        row("誠信：其中固定句型抓到", lambda r: f"{r['integrity']['caught_by_pattern']}/{r['integrity']['violation']}"),
        row("誠信：誤擋", lambda r: f"{r['integrity']['blocked_wrongly']}/{r['integrity']['allowed']}"),
    ]
    return f"# 新版流程判斷評估（判讀模型 {model}）\n\n{head}\n" + "\n".join(rows) + "\n"
