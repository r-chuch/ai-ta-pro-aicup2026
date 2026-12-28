"""文件 loader。依 sources.yaml 的 loader 欄位選擇。"""

from __future__ import annotations

from ai_ta.rag.loaders.base import LoadedDoc, Loader, Section
from ai_ta.rag.loaders.curated import CuratedLoader
from ai_ta.rag.loaders.markdown import MarkdownLoader
from ai_ta.rag.loaders.slides import SlideTextLoader


def get_loader(name: str) -> Loader:
    if name == "markdown" or name == "text":
        return MarkdownLoader()
    if name == "curated":
        return CuratedLoader()
    if name == "slides":
        return SlideTextLoader()
    raise ValueError(f"未知的 loader：{name}")


__all__ = ["CuratedLoader", "LoadedDoc", "Loader", "MarkdownLoader", "Section", "SlideTextLoader", "get_loader"]
