"""基準測試的自動指標：程式碼行數、反問次數、引用數、key_points 命中率、字數。"""

from __future__ import annotations

import re
from typing import Any

from ai_ta.tutor.output_check.code_extract import extract_code

_QUESTION = re.compile(r"[？?]")
_CITATION = re.compile(r"\[\d+(?:\s*[,，、]\s*\d+)*\]")
_KEEP = re.compile(r"[0-9a-z一-鿿]")


def _bigrams(text: str) -> set[str]:
    s = "".join(_KEEP.findall(text.lower()))
    return {s[i : i + 2] for i in range(len(s) - 1)} if len(s) > 1 else ({s} if s else set())


def key_point_hit(point: str, reply: str, threshold: float = 0.5) -> bool:
    """key point 的字元 bigram 有一半以上出現在回覆裡，就算命中（粗略但可重現）。"""
    kp = _bigrams(point)
    if not kp:
        return False
    return len(kp & _bigrams(reply)) / len(kp) >= threshold


def reply_metrics(text: str, key_points: list[str] | None = None) -> dict[str, Any]:
    ex = extract_code(text)
    kps = key_points or []
    hits = [kp for kp in kps if key_point_hit(kp, text)]
    return {
        "chars": len(re.sub(r"\s+", "", text)),
        "code_lines": ex.code_lines,
        "code_blocks": len(ex.blocks),
        "questions": len(_QUESTION.findall(ex.prose)),
        "citations": len(_CITATION.findall(ex.prose)),
        "key_points_hit": len(hits),
        "key_points_total": len(kps),
        "key_point_rate": round(len(hits) / len(kps), 3) if kps else None,
        "key_points_matched": hits,
    }
