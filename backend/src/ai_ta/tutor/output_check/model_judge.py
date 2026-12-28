"""評審模型的第二意見：程式規則沒有擋下的程式碼，再問一次模型是不是完整解答。

預設關閉：3B 實測直接判斷 4/8、逐步核對 3/8（docs/實作計畫.md 第 3 節）。
換成較強的模型後在 agent.judge_second_opinion 打開。
"""

from __future__ import annotations

import json
import logging

from ai_ta.ports.llm import ChatMessage, GenerationOptions, LLMError, LLMProvider
from ai_ta.tutor.output_check.solution_judge import SolutionVerdict, code_of

log = logging.getLogger("ai_ta.tutor")
SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "complete": {"type": "boolean"}},
    "required": ["reason", "complete"],
}


class ModelJudge:
    def __init__(self, llm: LLMProvider, instruction: str, *, min_lines: int = 3,
                 context_window: int = 6144) -> None:
        self.llm = llm
        self.instruction = instruction
        self.min_lines = min_lines
        self.context_window = context_window

    async def judge(self, reply: str, task: str) -> SolutionVerdict:
        code = code_of(reply)
        if len(code.splitlines()) < self.min_lines:
            return SolutionVerdict(False)
        messages = [ChatMessage(role="system", content=self.instruction),
                    ChatMessage(role="user", content=f"學生的題目：{task[:300]}\n\n助教給的程式碼：\n{code[:1500]}")]
        opts = GenerationOptions(temperature=0.0, max_tokens=160, context_window=self.context_window,
                                 json_schema=SCHEMA)
        try:
            data = json.loads((await self.llm.chat(messages, opts)).text)
            return SolutionVerdict(bool(data["complete"]), f"評審模型：{data['reason']}")
        except (LLMError, ValueError, KeyError, TypeError) as e:
            log.warning("評審模型沒有給出結果，只採用程式規則：%s", e)
            return SolutionVerdict(False)
