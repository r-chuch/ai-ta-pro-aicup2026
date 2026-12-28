"""Generate：串流生成，在後端內部累積（不直接送到前端）。

提早中斷：累積的程式碼行數已超過目前層級的上限時，立刻停止生成並進入重答，省下本機 GPU 的等待時間。
關閉串流（aclose）會讓 httpx 斷開連線，Ollama 隨即停止生成。
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from contextlib import aclosing
from dataclasses import dataclass

from ai_ta.ports.llm import ChatMessage, GenerationOptions, LLMProvider
from ai_ta.tutor.output_check.code_extract import fenced_lines_so_far


@dataclass(frozen=True)
class Draft:
    text: str
    finish_reason: str
    aborted_early: bool
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None


async def generate_draft(
    llm: LLMProvider,
    messages: Sequence[ChatMessage],
    opts: GenerationOptions,
    *,
    abort_over_code_lines: int | None,
) -> Draft:
    t0 = time.perf_counter()
    buf: list[str] = []
    finish = "stop"
    aborted = False
    p_tok: int | None = None
    c_tok: int | None = None
    async with aclosing(llm.stream(messages, opts)) as stream:  # type: ignore[type-var]
        async for chunk in stream:
            if chunk.text:
                buf.append(chunk.text)
            if chunk.done:
                finish = chunk.finish_reason or "stop"
                p_tok, c_tok = chunk.prompt_tokens, chunk.completion_tokens
                break
            if abort_over_code_lines is not None and fenced_lines_so_far("".join(buf)) > abort_over_code_lines:
                aborted = True
                finish = "aborted"
                break
    return Draft(
        text="".join(buf),
        finish_reason=finish,
        aborted_early=aborted,
        latency_ms=int((time.perf_counter() - t0) * 1000),
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
    )
