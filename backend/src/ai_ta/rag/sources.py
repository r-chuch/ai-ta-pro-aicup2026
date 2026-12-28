"""語料清單（knowledge/sources.yaml）：白名單制。

ingest 時遇到自己的解法或測試集相關路徑（aicup_pv_v4、aicup_pv_optim、實作紀錄……）直接拒絕（ADR-0003）。
"""

from __future__ import annotations

import glob as globlib
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

LoaderName = Literal["markdown", "curated", "slides", "text"]

# 一律拒絕的路徑片段：自己的解法、實驗紀錄、測試集衍生資訊
FORBIDDEN_PATH_PARTS: tuple[str, ...] = (
    "aicup_pv_v4",
    "aicup_pv_optim",
    "實作紀錄",
    "外部資源清單",
    "實驗紀錄",
    "/data/test/",    # 測試集影像與其衍生物
    "/submissions/",  # 自己的提交檔
)


class ForbiddenSourceError(ValueError):
    pass


class SourceSpec(BaseModel):
    id: str
    title: str | None = None  # 沒填時由文件 H1 或 front matter 取得
    path: str | None = None
    glob: str | None = None
    exclude: list[str] = Field(default_factory=list)
    loader: LoaderName = "markdown"
    doc_type: list[str]
    phases: list[str] = Field(default_factory=list)
    enabled: bool = True
    note: str = ""

    @model_validator(mode="after")
    def _one_of_path_glob(self) -> SourceSpec:
        if bool(self.path) == bool(self.glob):
            raise ValueError(f"來源 {self.id}：path 與 glob 必須擇一")
        return self


class SourcesFile(BaseModel):
    version: int = 1
    forbidden_path_parts: list[str] = Field(default_factory=list)
    sources: list[SourceSpec]


class ResolvedSource(BaseModel):
    spec: SourceSpec
    path: Path
    doc_id: str


def load_sources(path: Path) -> SourcesFile:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return SourcesFile.model_validate(data)


def check_allowed(path: Path, root: Path, extra_forbidden: list[str] | tuple[str, ...] = ()) -> None:
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as e:
        raise ForbiddenSourceError(f"{path} 不在語料根目錄 {root} 之內") from e
    norm = "/" + resolved.as_posix().lower() + "/"
    for part in (*FORBIDDEN_PATH_PARTS, *extra_forbidden):
        if part.lower() in norm:
            raise ForbiddenSourceError(
                f"拒絕收錄 {path}：路徑含「{part}」。知識庫不放自己的解法與測試集衍生資訊（ADR-0003）"
            )


def resolve_sources(sf: SourcesFile, root: Path) -> list[ResolvedSource]:
    """展開 glob、檢查白名單。停用的來源略過；被禁止的路徑直接丟錯。"""
    out: list[ResolvedSource] = []
    seen: set[Path] = set()
    for spec in sf.sources:
        if not spec.enabled:
            continue
        if spec.path:
            paths = [root / spec.path]
        else:
            assert spec.glob is not None
            paths = sorted(Path(p) for p in globlib.glob(str(root / spec.glob)))
            paths = [p for p in paths if not any(p.match(x) for x in spec.exclude)]
        for p in paths:
            check_allowed(p, root, sf.forbidden_path_parts)
            if not p.exists():
                raise FileNotFoundError(f"來源 {spec.id} 的檔案不存在：{p}")
            rp = p.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            doc_id = spec.id if spec.path else f"{spec.id}:{p.stem}"
            out.append(ResolvedSource(spec=spec, path=rp, doc_id=doc_id))
    return out
