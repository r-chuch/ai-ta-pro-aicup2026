"""匯出對話紀錄。

- JSONL：機器可讀。第一行是 meta（含 head_hash 與驗證指令），其餘每行一個稽核事件，永遠是完整的雜湊鏈。
- Markdown／HTML：給人看，依 Phase 分節；可只匯出某個 Phase。
每份匯出檔都附雜湊鏈最後一個雜湊值與驗證指令。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from markdown_it import MarkdownIt

from ai_ta.domain import PHASE_LABELS, TIER_LABELS, Phase, QuestionThread, Turn
from ai_ta.ports.audit import AuditEvent

KIND_LABELS = {"ask": "提問", "followup": "追問", "more_hints": "更多提示"}
STATUS_LABELS = {"open": "進行中", "resolved": "已解決", "abandoned": "已結束"}


def _fmt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else "—"


def export_meta(*, env: str, exported_at: datetime, count: int, head_hash: str, head_seq: int,
                filename: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "kind": "meta",
        "app": "ai-ta",
        "env": env,
        "exported_at": exported_at.isoformat(timespec="seconds"),
        "event_count": count,
        "head_seq": head_seq,
        "head_hash": head_hash,
        "verify": f"ai-ta audit verify --file {filename}",
        **(extra or {}),
    }


def to_jsonl(events: Iterable[AuditEvent], meta: dict[str, Any]) -> str:
    lines = [json.dumps(meta, ensure_ascii=False)]
    for ev in events:
        d = ev.model_dump(mode="json")
        d["ts"] = ev.ts.isoformat(timespec="milliseconds")
        lines.append(json.dumps(d, ensure_ascii=False))
    return "\n".join(lines) + "\n"


def _check_label(t: Turn) -> str:
    if t.gate == "integrity":
        return f"IntegrityGate：要求違反競賽規則（{t.params.get('rule', '')}），回固定說明（未呼叫模型）"
    if t.gated:
        return "ThinkingGate：請學生先寫想法（未呼叫模型）"
    if t.fallback_used:
        return f"輸出檢查：嘗試 {t.attempt_count} 次仍不通過，改用保底提示"
    if t.rewritten:
        return f"輸出檢查：草稿被擋下，第 {t.attempt_count} 次嘗試通過（已重新回答）"
    return "輸出檢查：通過"


def _quote(text: str) -> str:
    return "\n".join("> " + ln if ln.strip() else ">" for ln in text.splitlines())


def to_markdown(
    *,
    threads: Sequence[QuestionThread],
    turns_by_thread: dict[str, list[Turn]],
    meta: dict[str, Any],
    phase: Phase | None = None,
    title: str = "AI TA 對話紀錄",
) -> str:
    out = [f"# {title}", ""]
    out += [
        f"- 匯出時間：{meta['exported_at']}（環境：{meta['env']}）",
        f"- 稽核事件數：{meta['event_count']}；雜湊鏈最後一個雜湊值（seq {meta['head_seq']}）：`{meta['head_hash']}`",
        f"- 驗證方式：匯出 JSONL 後執行 `{meta['verify'].replace('.md', '.jsonl').replace('.html', '.jsonl')}`",
        "- 時間戳由伺服器產生（Asia/Taipei），紀錄只能新增、不能修改。",
    ]
    if phase:
        out.append(f"- 本檔只含 Phase：{phase.label}（{phase.value}）")
    out.append("")
    phases = [phase] if phase else list(Phase)
    for ph in phases:
        ph_threads = [t for t in threads if t.phase is ph]
        out += [f"## Phase：{PHASE_LABELS[ph]}（{ph.value}）", ""]
        if not ph_threads:
            out += ["（沒有紀錄）", ""]
            continue
        for th in ph_threads:
            turns = turns_by_thread.get(th.id, [])
            out += [
                f"### 問題串：{th.title}",
                "",
                f"狀態：{STATUS_LABELS[th.status.value]}｜開啟：{_fmt(th.opened_at)}｜結束：{_fmt(th.closed_at)}"
                f"｜最高層級：Tier {max((int(t.tier) for t in turns), default=1)}｜輪數：{len(turns)}",
                "",
            ]
            for t in turns:
                out += [
                    f"#### 第 {t.seq} 輪 · {KIND_LABELS.get(t.kind.value, t.kind.value)} · "
                    f"Tier {int(t.tier)}（{TIER_LABELS[t.tier]}） · {_fmt(t.created_at)}",
                    "",
                ]
                if t.user_text:
                    out += [f"**學生的問題**：{t.user_text}", ""]
                out += [f"**我的想法／已嘗試**：{t.user_thinking or '（沒有填寫）'}", ""]
                out += [f"**AI TA**（{_check_label(t)}；prompt {t.prompt_version}；模型 {t.model or '—'}）", ""]
                out += [_quote(t.assistant_text), ""]
                if t.retrieved:
                    refs = "；".join(f"[{r.rank}] {r.doc_title} › {r.section_path.split(' > ')[-1]}"
                                    for r in t.retrieved)
                    out += [f"<sub>來源：{refs}</sub>", ""]
    return "\n".join(out).rstrip() + "\n"


_HTML_CSS = """
body{font-family:"Noto Sans TC","Microsoft JhengHei",system-ui,sans-serif;max-width:860px;margin:2rem auto;
padding:0 1rem;line-height:1.7;color:#1f2328}
h1{border-bottom:2px solid #d0d7de;padding-bottom:.3rem}h2{margin-top:2.2rem;border-bottom:1px solid #d0d7de}
h3{margin-top:1.6rem}h4{color:#57606a;font-size:.95rem;margin-bottom:.2rem}
blockquote{margin:.4rem 0;padding:.4rem .9rem;background:#f6f8fa;border-left:4px solid #8c959f}
code{background:#eff1f3;padding:.1rem .3rem;border-radius:4px}pre code{display:block;padding:.6rem;overflow:auto}
sub{color:#57606a}
"""


def to_html(markdown_text: str, title: str = "AI TA 對話紀錄") -> str:
    body = MarkdownIt("commonmark", {"html": False}).enable("table").render(markdown_text)
    return (f'<!DOCTYPE html>\n<html lang="zh-Hant"><head><meta charset="utf-8"><title>{title}</title>'
            f"<style>{_HTML_CSS}</style></head><body>\n{body}</body></html>\n")
