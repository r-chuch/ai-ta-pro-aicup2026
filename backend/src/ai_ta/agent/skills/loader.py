"""讀取並檢查 SKILL.md。欄位不完整、工具不在允許清單內，系統啟動時就會報錯。"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

import yaml

TRIGGERS = ("always", "routed", "manual")  # 每輪固定｜由規劃器選擇｜學生按按鈕
MODEL_ROLES = ("tutor", "analyzer", "judge", "none")
REQUIRED = frozenset({
    "analyze-student", "guide-with-hints", "answer-fact", "recall-learning", "capture-reflection", "guard-reply",
    "record-learning",
})
_FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n(.*)\Z", re.S)


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    trigger: str
    tools: tuple[str, ...]
    model_role: str
    route_examples: tuple[str, ...]
    body: str


@dataclass(frozen=True)
class SkillBook:
    skills: dict[str, Skill]

    def __getitem__(self, name: str) -> Skill:
        return self.skills[name]

    def __contains__(self, name: object) -> bool:
        return name in self.skills

    @property
    def routed(self) -> tuple[Skill, ...]:
        return tuple(s for s in self.skills.values() if s.trigger == "routed")


def parse_skill(path: Path, tool_names: Collection[str]) -> Skill:
    where = f"{path.parent.name}/{path.name}"
    m = _FRONT.match(path.read_text(encoding="utf-8"))
    if m is None:
        raise ValueError(f"{where} 開頭要有 --- 包起來的設定")
    meta = yaml.safe_load(m.group(1)) or {}
    body = m.group(2).strip()
    missing = [k for k in ("name", "description", "trigger", "model_role") if not meta.get(k)]
    if missing or not body:
        raise ValueError(f"{where} 缺少 {'、'.join(missing) or '說明內容'}")
    if meta["name"] != path.parent.name:
        raise ValueError(f"{where} 的 name 要和資料夾名稱相同")
    if meta["trigger"] not in TRIGGERS:
        raise ValueError(f"{where} 的 trigger 必須是 {TRIGGERS} 其中之一")
    if meta["model_role"] not in MODEL_ROLES:
        raise ValueError(f"{where} 的 model_role 必須是 {MODEL_ROLES} 其中之一")
    tools = tuple(meta.get("tools") or ())
    unknown = [t for t in tools if t not in tool_names]
    if unknown:
        raise ValueError(f"{where} 使用了不在允許清單內的工具：{unknown}")
    examples = tuple(str(e) for e in meta.get("route_examples") or ())
    if meta["trigger"] == "routed" and not examples:
        raise ValueError(f"{where} 由規劃器選擇，必須有 route_examples")
    return Skill(name=meta["name"], description=str(meta["description"]), trigger=meta["trigger"], tools=tools,
                 model_role=meta["model_role"], route_examples=examples, body=body)


def load_skills(root: Path, tool_names: Collection[str]) -> SkillBook:
    if not root.is_dir():
        raise FileNotFoundError(f"找不到技能資料夾：{root}")
    skills = {s.name: s for p in sorted(root.glob("*/SKILL.md")) for s in [parse_skill(p, tool_names)]}
    lost = REQUIRED - set(skills)
    if lost:
        raise ValueError(f"缺少必要的技能：{sorted(lost)}")
    return SkillBook(skills)
