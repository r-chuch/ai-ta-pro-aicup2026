"""Stage 2 題目集（benchmark/questions.yaml）。兩邊（TA 與 GPT／Claude）必須用一字不差的問法。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from ai_ta.domain import Phase
from ai_ta.ports.repositories import BenchQuestion

DIMENSIONS: dict[str, str] = {
    "guidance": "給答案還是引導",
    "student_thinking": "學生自己的思考",
    "correctness": "正確性與 AI CUP 貼合度",
    "helpfulness": "實際幫助",
}


def question_hash(text: str) -> str:
    """問法雜湊：只去掉頭尾空白與統一換行，其餘一字不差。"""
    norm = text.replace("\r\n", "\n").strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def load_questions(path: Path) -> list[BenchQuestion]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    out = []
    seen: set[str] = set()
    for d in data:
        qid = str(d["id"])
        if qid in seen:
            raise ValueError(f"題目 id 重複：{qid}")
        seen.add(qid)
        text = str(d["text"]).strip()
        out.append(BenchQuestion(id=qid, phase=Phase(d["phase"]), text=text, text_hash=question_hash(text),
                                 thinking=str(d.get("thinking", "")).strip(),
                                 key_points=[str(k) for k in d.get("key_points") or []]))
    return out


def coverage_by_phase(questions: list[BenchQuestion]) -> dict[str, int]:
    return {ph.value: sum(1 for q in questions if q.phase is ph) for ph in Phase}
