"""Markdown loader：依 H1–H4 切成節，保留章節路徑。

用 markdown-it-py 找標題，所以程式碼區塊裡以 # 開頭的註解不會被誤認為標題。
常見問題寫成粗體段落（「**Q18. ……？**」）而不是標題時，每一題也各自成為一節，一題一塊（見 faq_item_spans）。
"""

from __future__ import annotations

import re
from itertools import pairwise
from pathlib import Path

from markdown_it import MarkdownIt

from ai_ta.rag.loaders.base import LoadedDoc, Section

_MD = MarkdownIt("commonmark").enable("table")
_TITLE_SUFFIX = re.compile(r"[（(]原文[)）]\s*$")
_FAQ_ITEM = re.compile(r"^\*\*\s*(Q\d{1,3}[.．]\s*\S.*?)\s*\*\*\s*$")


def split_front_matter(text: str) -> tuple[str | None, str]:
    if text.startswith("---"):
        m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
        if m:
            return m.group(1), text[m.end() :]
    return None, text


def heading_spans(text: str, max_level: int = 4) -> list[tuple[int, int, str]]:
    """回傳 (起始行, 層級, 標題文字)，只含 level ≤ max_level 的標題。"""
    tokens = _MD.parse(text)
    out = []
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open" and tok.map is not None:
            level = int(tok.tag[1])
            if level <= max_level:
                title = tokens[i + 1].content.strip()
                out.append((tok.map[0], level, title))
    return out


def faq_item_spans(text: str) -> list[tuple[int, str]]:
    """回傳 (行號, 題目)：單獨一行、整行粗體、以「Q<數字>.」開頭的常見問題題目（程式碼區塊內的不算）。

    官方評分說明的常見問題是「**Q18. ……？**」接著答案，沒有標題。不拆開的話，一塊會擠進好幾題：
    主題多，向量相似度對很多問題都偏高而排在最前面，小模型再把其他題照著寫一遍（docs/dev_log.md 第 32 則）。
    """
    out: list[tuple[int, str]] = []
    in_fence = False
    for i, line in enumerate(text.splitlines()):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not in_fence and (m := _FAQ_ITEM.match(stripped)):
            out.append((i, m.group(1)))
    return out


def clean_title(title: str) -> str:
    return _TITLE_SUFFIX.sub("", title).strip()


class MarkdownLoader:
    def __init__(self, max_level: int = 4) -> None:
        self.max_level = max_level

    def load(
        self, path: Path, *, doc_id: str, title: str | None, doc_type: list[str], phases: list[str]
    ) -> LoadedDoc:
        raw = path.read_text(encoding="utf-8")
        _, body = split_front_matter(raw)
        return self.load_text(body, doc_id=doc_id, title=title, doc_type=doc_type, phases=phases,
                              source_path=str(path))

    def load_text(
        self,
        text: str,
        *,
        doc_id: str,
        title: str | None,
        doc_type: list[str],
        phases: list[str],
        source_path: str = "",
        atomic_level: int | None = None,
    ) -> LoadedDoc:
        lines = text.splitlines()
        heads = heading_spans(text, self.max_level)
        h1 = next((t for _, lvl, t in heads if lvl == 1), None)
        doc_title = title or clean_title(h1 or Path(source_path).stem)

        # 常見問題的每一題當成比所在標題低一層的小節，一題一塊（atomic）
        spans: list[tuple[int, int, str, bool]] = [(s, lvl, t, False) for s, lvl, t in heads]
        for line_no, question in faq_item_spans(text):
            parent = next((lvl for s, lvl, _ in reversed(heads) if s < line_no), 1)
            spans.append((line_no, parent + 1, question, True))
        spans.sort(key=lambda x: x[0])

        sections: list[Section] = []
        stack: list[tuple[int, str]] = []  # (level, title)
        bounds = [*spans, (len(lines), 0, "", False)]

        # 第一個標題之前的前言
        if spans and spans[0][0] > 0:
            pre = "\n".join(lines[: spans[0][0]]).strip()
            if pre:
                sections.append(self._section(doc_id, doc_title, doc_type, phases, [], 0, pre, source_path, False))

        for (start, level, htitle, faq_item), (nxt, _, _, _) in pairwise(bounds):
            if level == 0:
                break
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, clean_title(htitle) if level == 1 else htitle))
            body = "\n".join(lines[start + 1 : nxt]).strip()
            if not body:
                continue
            path_titles = [t for lvl, t in stack if lvl > 1]
            atomic = faq_item or (atomic_level is not None and level == atomic_level)
            sections.append(
                self._section(doc_id, doc_title, doc_type, phases, path_titles, level, body, source_path, atomic,
                              parent=" > ".join(t for lvl, t in stack[:-1] if lvl > 1))
            )
        if not heads:
            sections.append(self._section(doc_id, doc_title, doc_type, phases, [], 0, text.strip(), source_path, False))
        return LoadedDoc(doc_id=doc_id, title=doc_title, doc_type=doc_type, phases=phases, sections=sections)

    @staticmethod
    def _section(
        doc_id: str,
        doc_title: str,
        doc_type: list[str],
        phases: list[str],
        path_titles: list[str],
        level: int,
        body: str,
        source_path: str,
        atomic: bool,
        parent: str = "",
    ) -> Section:
        sp = " > ".join([doc_title, *path_titles]) if path_titles else doc_title
        return Section(
            doc_id=doc_id,
            doc_title=doc_title,
            doc_type=doc_type,
            phases=phases,
            section_path=sp,
            heading_level=level,
            parent_key=parent,
            text=body,
            atomic=atomic,
            source_path=source_path,
        )
