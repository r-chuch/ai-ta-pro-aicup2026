"""自寫講義 loader：讀 YAML front matter（id、title、doc_type、phases），以 `##` 為單位「一節一塊」。"""

from __future__ import annotations

from pathlib import Path

import yaml

from ai_ta.rag.loaders.base import LoadedDoc
from ai_ta.rag.loaders.markdown import MarkdownLoader, split_front_matter

MIN_INTRO_CHARS = 80  # H1 底下的前言太短（只有一行出處說明）就不收


class CuratedLoader:
    def __init__(self) -> None:
        self._md = MarkdownLoader(max_level=2)

    def load(
        self, path: Path, *, doc_id: str, title: str | None, doc_type: list[str], phases: list[str]
    ) -> LoadedDoc:
        raw = path.read_text(encoding="utf-8")
        fm_text, body = split_front_matter(raw)
        fm = (yaml.safe_load(fm_text) or {}) if fm_text else {}
        doc_id = str(fm.get("id") or doc_id)
        title = str(fm.get("title") or title or path.stem)
        fm_type = fm.get("doc_type")
        if fm_type:
            doc_type = [fm_type] if isinstance(fm_type, str) else list(fm_type)
        phases = list(fm.get("phases") or phases)
        doc = self._md.load_text(
            body, doc_id=doc_id, title=title, doc_type=doc_type, phases=phases,
            source_path=str(path), atomic_level=2,
        )
        doc.sections = [
            s for s in doc.sections if s.atomic or (s.heading_level <= 1 and len(s.text) >= MIN_INTRO_CHARS)
        ]
        for s in doc.sections:
            s.atomic = True
        return doc
