"""支援工具呼叫的模型用的規劃器：由模型選技能和查詢內容，仍受固定步驟、允許清單與次數限制。

模型沒有呼叫工具、選了不存在的技能或連線失敗時，改用 routed 的結果，所以最差和小模型的流程一樣。
"""

from __future__ import annotations

import logging
from dataclasses import replace

from ai_ta.agent.planner.base import INTENT_OF_SKILL, Plan
from ai_ta.agent.planner.routed import RoutedPlanner
from ai_ta.agent.tools import Toolbox
from ai_ta.domain import Intent, TurnSignals
from ai_ta.ports.llm import ChatMessage, GenerationOptions, LLMError, LLMProvider, ToolSpec

log = logging.getLogger("ai_ta.agent")
_FIXED = (Intent.CHAT, Intent.VIOLATION, Intent.RESOLVED, Intent.ANSWER)  # 規則已經很確定，不再問模型


class ToolCallingPlanner:
    name = "tool_calling"

    def __init__(self, fallback: RoutedPlanner, toolbox: Toolbox, llm: LLMProvider, *,
                 context_window: int = 6144) -> None:
        self.fallback = fallback
        self.toolbox = toolbox
        self.llm = llm
        self.context_window = context_window

    def _use_skill(self) -> ToolSpec:
        skills = self.fallback.skills.routed
        listed = "；".join(f"{s.name}：{s.description}" for s in skills)
        return ToolSpec(
            name="use_skill", description=f"選擇這一輪要用的技能。{listed}",
            parameters={"type": "object", "properties": {"name": {"type": "string", "enum": [s.name for s in skills]}},
                        "required": ["name"]})

    async def plan(self, text: str, signals: TurnSignals) -> Plan:
        base = await self.fallback.plan(text, signals)
        if signals.intent in _FIXED or base.skill == "check-submission":
            return base
        system = ("你是競賽助教的規劃器。先用 use_skill 選一個技能，需要查資料時再呼叫 kb_search。"
                  "不要回答學生，只呼叫工具。")
        opts = GenerationOptions(temperature=0.0, max_tokens=200, context_window=self.context_window,
                                 tools=[self._use_skill(), *self.toolbox.specs(["kb_search"])])
        try:
            res = await self.llm.chat([ChatMessage(role="system", content=system),
                                       ChatMessage(role="user", content=text[:600])], opts)
        except LLMError as e:
            log.warning("工具呼叫失敗，改用預設規劃：%s", e)
            return base
        skill = next((str(c.arguments.get("name")) for c in res.tool_calls if c.name == "use_skill"), base.skill)
        if skill not in {s.name for s in self.fallback.skills.routed}:
            return base
        query = next((str(c.arguments.get("query") or "") for c in res.tool_calls if c.name == "kb_search"), "")
        picked = base.signals or signals
        intent = INTENT_OF_SKILL.get(skill, Intent.HELP)
        if skill != base.skill:
            picked = replace(picked, intent=intent, reasons=(*picked.reasons, f"技能：模型選了 {skill}"))
        return Plan(skill, self.fallback.skills[skill].tools, query=query.strip(), signals=picked,
                    reason=f"模型選了 {skill}" if res.tool_calls else base.reason)
