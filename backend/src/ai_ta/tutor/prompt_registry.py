"""Prompt 版本管理：prompts/<name>/ 下的模板、層級指示與示範對話池。

prompt_version = 目錄名 + 目錄內所有檔案內容雜湊的前 8 碼，例如 `v1+3fa2c9d1`，寫進每一輪紀錄。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from ai_ta.tutor.integrity import IntegrityRule, load_integrity_rules


@dataclass(frozen=True)
class TierSpec:
    tier: int
    name: str
    code_lines: int
    instruction: str
    fallback: str
    closing: str = ""  # 回覆沒有任何問句時補在最後（output_check.append_closing）
    # 有檢索到相關片段時的保底提示（output_check.fallback: grounded）：{ref} = 指向片段的說法，{question} = 反問句
    grounded: str = ""
    # Tier 3 的保底：片段裡有合規的短程式碼時改用這個，{code} = 片段裡的程式碼區塊
    grounded_code: str = ""
    # Tier 2、3 找到程式提示時：回覆的格式。{lead} = 模型寫的開頭，{name} = 講義那一節的標題，
    # {flow} = 只有流程架構（Tier 2），{body} = 整節（Tier 3）
    code_hint: str = ""
    # 寫開頭用的短 prompt 與示範（學生的想法 → 開頭）；模型沒有寫出合格的開頭時用 code_hint_lead
    code_hint_system: str = ""
    code_hint_examples: tuple[tuple[str, str], ...] = ()
    code_hint_lead: str = ""


@dataclass(frozen=True)
class ExampleTurn:
    tier: int
    kind: str
    question: str
    thinking: str
    reply: str
    context: str = ""


@dataclass(frozen=True)
class Example:
    id: str
    title: str
    phase: str  # Phase 值，或 "any"
    turns: tuple[ExampleTurn, ...]
    triggers: tuple[str, ...] = ()
    when_no_thinking: bool = False

    @property
    def tiers(self) -> set[int]:
        return {t.tier for t in self.turns}


@dataclass
class PromptSet:
    name: str
    version: str
    root: Path
    tiers: dict[int, TierSpec]
    examples: list[Example]
    manifest: dict[str, Any] = field(default_factory=dict)
    integrity: tuple[IntegrityRule, ...] = ()  # integrity.yaml；空的 = 沒有誠信閘門
    _env: Environment | None = None

    @property
    def env(self) -> Environment:
        if self._env is None:
            self._env = Environment(
                loader=FileSystemLoader(str(self.root)),
                undefined=StrictUndefined,
                autoescape=False,
                keep_trailing_newline=False,
                trim_blocks=False,
            )
        return self._env

    def render(self, template: str, **kw: Any) -> str:
        return self.env.get_template(template).render(**kw).strip()

    def tier(self, tier: int) -> TierSpec:
        return self.tiers[int(tier)]

    def has_template(self, template: str) -> bool:
        return (self.root / template).is_file()


def _hash_dir(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode())
            h.update(b"\0")
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
            h.update(b"\0")
    return h.hexdigest()[:8]


def _load_examples(root: Path) -> list[Example]:
    out = []
    for p in sorted((root / "examples").glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        turns = tuple(
            ExampleTurn(
                tier=int(t["tier"]),
                kind=str(t.get("kind", "ask")),
                question=str(t.get("question", "")),
                thinking=str(t.get("thinking", "")),
                reply=str(t["reply"]).strip(),
                context=str(t.get("context", "")).strip(),
            )
            for t in d["turns"]
        )
        out.append(
            Example(
                id=str(d["id"]),
                title=str(d.get("title", "")),
                phase=str(d.get("phase", "any")),
                turns=turns,
                triggers=tuple(d.get("triggers") or ()),
                when_no_thinking=bool(d.get("when_no_thinking", False)),
            )
        )
    return out


def load_prompt_set(root: Path) -> PromptSet:
    if not root.is_dir():
        raise FileNotFoundError(f"找不到 prompt 版本目錄：{root}")
    tiers_raw = yaml.safe_load((root / "tiers.yaml").read_text(encoding="utf-8"))
    tiers = {
        int(k): TierSpec(
            tier=int(k),
            name=str(v["name"]),
            code_lines=int(v.get("code_lines", 0)),
            instruction=str(v["instruction"]).strip(),
            fallback=str(v["fallback"]).strip(),
            closing=str(v.get("closing", "")).strip(),
            grounded=str(v.get("grounded", "")).strip(),
            grounded_code=str(v.get("grounded_code", "")).strip(),
            code_hint=str(v.get("code_hint", "")).strip(),
            code_hint_system=str(v.get("code_hint_system", "")).strip(),
            code_hint_examples=tuple((str(e["thinking"]).strip(), str(e["reply"]).strip())
                                     for e in v.get("code_hint_examples", ())),
            code_hint_lead=str(v.get("code_hint_lead", "")).strip(),
        )
        for k, v in tiers_raw.items()
    }
    manifest_file = root / "manifest.yaml"
    manifest = yaml.safe_load(manifest_file.read_text(encoding="utf-8")) if manifest_file.exists() else {}
    return PromptSet(
        name=root.name,
        version=f"{root.name}+{_hash_dir(root)}",
        root=root,
        tiers=tiers,
        examples=_load_examples(root),
        manifest=manifest or {},
        integrity=load_integrity_rules(root / "integrity.yaml"),
    )


class PromptRegistry:
    def __init__(self, prompts_dir: Path) -> None:
        self.prompts_dir = prompts_dir
        self._cache: dict[str, PromptSet] = {}

    def get(self, name: str) -> PromptSet:
        if name not in self._cache:
            self._cache[name] = load_prompt_set(self.prompts_dir / name)
        return self._cache[name]

    def reload(self) -> None:
        self._cache.clear()

    def list_versions(self) -> list[str]:
        return sorted(p.name for p in self.prompts_dir.iterdir() if p.is_dir() and (p / "tiers.yaml").exists())
