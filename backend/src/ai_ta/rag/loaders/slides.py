"""課程投影片文字版 loader（SlideTextLoader）：一頁一塊。

這份文字是 PDF 抽出來的：
- 頁與頁之間以換頁字元 \\f 分隔；頁首是「兩位數頁碼＋全形空白＋章節名」，例如「04　比賽在做什麼」。
- 章節名的下一行才是這頁的標題。
- 有字母間距被拆開的文字（「A I   CU P   2 0 2 6」），以及被斷行切碎的句子。
"""

from __future__ import annotations

import re
from pathlib import Path

from ai_ta.rag.loaders.base import LoadedDoc, Section

_MARKER = re.compile(r"^(\d{2})　(.+)$")
_PART = re.compile(r"^P\s*A\s*R\s*T\s+(\d+)\s*$")
_SPACED = re.compile(r"^(?:\S{1,2} )+\S{1,2}$")
_JOIN_AFTER = ("、", "，", "（", "(", "：", "／", "＋", "→")
MIN_PAGE_CHARS = 40


def despace(line: str) -> str:
    """把「A I   CU P   2 0 2 6」還原成「AI CUP 2026」。"""
    words = re.split(r"\s{2,}", line.strip())
    if len(words) >= 1 and all(_SPACED.match(w) or len(w) <= 2 for w in words) and any(" " in w for w in words):
        return " ".join(w.replace(" ", "") for w in words)
    return line.strip()


def normalize_page(text: str) -> str:
    lines = [despace(x) for x in text.splitlines()]
    lines = [x for x in lines if x]
    out: list[str] = []
    for line in lines:
        if out and out[-1].endswith(_JOIN_AFTER):
            out[-1] += line
        else:
            out.append(line)
    return "\n".join(out)


class SlideTextLoader:
    def load(
        self, path: Path, *, doc_id: str, title: str | None, doc_type: list[str], phases: list[str]
    ) -> LoadedDoc:
        raw = path.read_text(encoding="utf-8")
        doc_title = title or "課程投影片"
        pages = raw.split("\f")
        sections: list[Section] = []
        part = ""
        for idx, page in enumerate(pages, start=1):
            body = normalize_page(page)
            if not body:
                continue
            first, _, rest = body.partition("\n")
            m = _MARKER.match(first)
            if m:
                num, part = m.group(1), m.group(2).strip()
                headline, _, content = rest.partition("\n")
            elif _PART.match(first):
                num = f"{idx:02d}"
                headline, _, content = rest.partition("\n")
                part = headline
            else:
                num, headline, content = f"{idx:02d}", first, rest
            text = f"{headline}\n{content}".strip()
            if len(text) < MIN_PAGE_CHARS:
                continue
            label = f"投影片 {num}：{headline}"
            sp = f"{doc_title} > {part} > {label}" if part else f"{doc_title} > {label}"
            sections.append(
                Section(
                    doc_id=doc_id, doc_title=doc_title, doc_type=doc_type, phases=phases,
                    section_path=sp, heading_level=2, parent_key=part, text=text,
                    atomic=True, source_path=str(path),
                )
            )
        return LoadedDoc(doc_id=doc_id, title=doc_title, doc_type=doc_type, phases=phases, sections=sections)
