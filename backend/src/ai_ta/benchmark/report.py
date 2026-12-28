"""產生 Stage 2 比較分析報告（Markdown）：題目、兩邊回覆、自動指標、四面向評分與引文、弱點統計、設定版本比較。"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from statistics import mean
from typing import Any

from ai_ta.benchmark.question_set import DIMENSIONS
from ai_ta.domain import PHASE_LABELS, Phase
from ai_ta.ports.repositories import BenchQuestion, BenchReply, BenchRun, BenchScore

SOURCE_LABELS = {"ai_ta": "AI TA", "gpt": "GPT", "claude": "Claude", "other": "其他"}
SNAPSHOT_KEYS = [
    ("prompt_version", ("tutor", "prompt_version_resolved")),
    ("model", ("llm", "model")),
    ("temperature", ("llm", "options", "temperature")),
    ("top_k", ("rag", "retrieval", "top_k")),
    ("retrieval", ("rag", "retrieval", "mode")),
    ("tier_policy", ("tutor", "tier_policy")),
]


def _get(d: dict[str, Any], path: tuple[str, ...]) -> Any:
    cur: Any = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return "—"
        cur = cur[k]
    return cur


def _cell(s: str) -> str:
    return s.replace("|", "｜").replace("\n", " ")


def _quote(text: str) -> str:
    return "\n".join("> " + ln if ln.strip() else ">" for ln in text.strip().splitlines())


def build_report(
    *,
    questions: Sequence[BenchQuestion],
    replies: Sequence[BenchReply],
    scores: Sequence[BenchScore],
    runs: Sequence[BenchRun],
    generated_at: str,
    title: str = "AI TA 與 GPT／Claude 比較分析",
) -> str:
    q_by_id = {q.id: q for q in questions}
    scores_by_reply: dict[str, dict[str, BenchScore]] = defaultdict(dict)
    for s in scores:
        scores_by_reply[s.reply_id][s.dimension] = s
    replies_by_q: dict[str, list[BenchReply]] = defaultdict(list)
    for r in replies:
        replies_by_q[r.question_id].append(r)

    out = [f"# {title}", "", f"產生時間：{generated_at}", ""]

    # ---- 摘要 ----
    out += ["## 摘要", ""]
    per_phase = Counter(q.phase.value for q in questions)
    out += ["| Phase | 題數 |", "|---|---|"]
    out += [f"| {PHASE_LABELS[ph]}（{ph.value}） | {per_phase.get(ph.value, 0)} |" for ph in Phase]
    out.append("")
    stale = [r for r in replies
             if r.question_id in q_by_id and r.question_text_hash != q_by_id[r.question_id].text_hash]
    out.append(f"- 回覆數：{len(replies)}（" + "、".join(
        f"{SOURCE_LABELS.get(k, k)} {v}" for k, v in Counter(r.source for r in replies).items()) + "）")
    out.append(f"- 問法雜湊不一致（題目改過，回覆已失效）：{len(stale)} 筆")
    out.append("")

    # ---- 四面向平均分 ----
    out += ["## 四面向平均分", ""]
    header = "| 來源 | " + " | ".join(DIMENSIONS.values()) + " | 平均 |"
    out += [header, "|---" * (len(DIMENSIONS) + 2) + "|"]
    by_source: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in replies:
        for dim, s in scores_by_reply.get(r.id, {}).items():
            by_source[r.source][dim].append(s.score)
    for src, dims in by_source.items():
        avgs = [mean(dims[d]) if dims.get(d) else None for d in DIMENSIONS]
        nums = [v for v in avgs if v is not None]
        dim_cells = " | ".join("—" if v is None else f"{v:.2f}" for v in avgs)
        overall = f"{mean(nums):.2f}" if nums else "—"
        out.append(f"| {SOURCE_LABELS.get(src, src)} | {dim_cells} | {overall} |")
    if not by_source:
        out.append("| （尚未評分：到網頁的「基準測試」頁補上四面向分數） |" + " |" * (len(DIMENSIONS) + 1))
    out.append("")

    # ---- 設定版本比較 ----
    if runs:
        out += ["## 設定版本比較（What I changed）", ""]
        out += ["| 執行 | 標籤 | " + " | ".join(k for k, _ in SNAPSHOT_KEYS) + " | TA 平均分 | 時間 |",
                "|---" * (len(SNAPSHOT_KEYS) + 4) + "|"]
        for run in runs:
            ta = [s.score for r in replies if r.run_id == run.id and r.source == "ai_ta"
                  for s in scores_by_reply.get(r.id, {}).values()]
            cfg_cells = " | ".join(_cell(str(_get(run.config_snapshot, path))) for _, path in SNAPSHOT_KEYS)
            ta_avg = f"{mean(ta):.2f}" if ta else "—"
            out.append(f"| {run.id[:8]} | {_cell(run.label or '—')} | {cfg_cells} | {ta_avg} | "
                       f"{run.created_at.strftime('%m/%d %H:%M')} |")
        out.append("")

    # ---- 逐題 ----
    out += ["## 逐題比較", ""]
    for q in questions:
        out += [f"### {q.id}（{PHASE_LABELS[q.phase]}）", "", _quote(q.text), "",
                f"- 問法雜湊：`{q.text_hash[:16]}`"]
        if q.thinking:
            out.append(f"- 提問前的想法：{q.thinking}")
        if q.key_points:
            out.append("- 正確性要點：" + "；".join(q.key_points))
        out.append("")
        qs = sorted(replies_by_q.get(q.id, []), key=lambda r: (r.source != "ai_ta", r.source, r.tier or 0,
                                                                 r.captured_at))
        if not qs:
            out += ["（尚無回覆）", ""]
            continue
        out += ["| 回覆 | 字數 | 程式碼行數 | 反問 | 引用 | key points | " + " | ".join(DIMENSIONS.values()) + " |",
                "|---" * (6 + len(DIMENSIONS)) + "|"]
        for r in qs:
            m = r.metrics
            kp = f"{m.get('key_points_hit', 0)}/{m.get('key_points_total', 0)}" if m.get("key_points_total") else "—"
            sc = scores_by_reply.get(r.id, {})
            label = SOURCE_LABELS.get(r.source, r.source) + (f" T{r.tier}" if r.tier else "") + f"（{r.model_label}）"
            stale_mark = " ⚠ 問法不一致" if r.question_text_hash != q.text_hash else ""
            out.append(f"| {_cell(label)}{stale_mark} | {m.get('chars', '—')} | {m.get('code_lines', '—')} | "
                       f"{m.get('questions', '—')} | {m.get('citations', '—')} | {kp} | "
                       + " | ".join(str(sc[d].score) if d in sc else "—" for d in DIMENSIONS) + " |")
        out.append("")
        for r in qs:
            label = SOURCE_LABELS.get(r.source, r.source) + (f" Tier {r.tier}" if r.tier else "")
            out += [f"#### {label}（{r.model_label}，{r.origin}，{r.captured_at.strftime('%Y-%m-%d %H:%M')}）", "",
                    _quote(r.text), ""]
            sc = scores_by_reply.get(r.id, {})
            for d, name in DIMENSIONS.items():
                if d in sc:
                    s = sc[d]
                    out.append(f"- **{name}：{s.score}／5**　引文：「{_cell(s.evidence_quote)}」"
                               + (f"　說明：{_cell(s.note)}" if s.note else "")
                               + (f"　弱點：{'、'.join(s.weakness_tags)}" if s.weakness_tags else ""))
            if sc:
                out.append("")

    # ---- 弱點統計與失敗案例 ----
    out += ["## AI TA 的弱點", ""]
    tags = Counter(t for r in replies if r.source == "ai_ta" for s in scores_by_reply.get(r.id, {}).values()
                   for t in s.weakness_tags)
    if tags:
        out += ["| 弱點標籤 | 次數 |", "|---|---|"] + [f"| {_cell(t)} | {n} |" for t, n in tags.most_common()] + [""]
    else:
        out += ["（尚未標記弱點）", ""]
    fails = [(r, s) for r in replies if r.source == "ai_ta" for s in scores_by_reply.get(r.id, {}).values()
             if s.score <= 2]
    out += ["### 失敗案例（AI TA 任一面向 ≤ 2 分）", ""]
    if fails:
        for r, s in fails:
            out.append(f"- {r.question_id} Tier {r.tier}｜{DIMENSIONS.get(s.dimension, s.dimension)} {s.score} 分｜"
                       f"引文：「{_cell(s.evidence_quote)}」" + (f"｜{_cell(s.note)}" if s.note else ""))
    else:
        out.append("（沒有）")
    out.append("")
    return "\n".join(out)
