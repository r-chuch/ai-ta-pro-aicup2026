"""Token 估算與預算（num_ctx = 6144 時的分配見 configs/default.yaml 的 tutor.token_budget）。

沒有 Qwen 的 tokenizer 可用，採保守估計：中日韓字元每字 1 token，其他字元每 3.5 字 1 token，
每則訊息另加 4 token 的格式開銷。估得偏多，寧可少放一個片段也不要被 Ollama 默默截斷。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

_CJK = re.compile(r"[　-〿㐀-䶿一-鿿豈-﫿＀-￯]")
MESSAGE_OVERHEAD = 4


def estimate_tokens(text: str) -> int:
    cjk = len(_CJK.findall(text))
    other = len(text) - cjk
    return cjk + int(other / 3.5 + 0.999)


def estimate_messages(contents: Sequence[str]) -> int:
    return sum(estimate_tokens(c) + MESSAGE_OVERHEAD for c in contents)


@dataclass(frozen=True)
class TokenBudget:
    system: int = 600
    examples: int = 750
    context: int = 1400
    history: int = 1000
    user: int = 300
    context_window: int = 6144
    reply: int = 512

    @property
    def prompt_limit(self) -> int:
        """整個 prompt 的上限 = context_window - 回覆保留。"""
        return self.context_window - self.reply


def truncate_to_tokens(text: str, max_tokens: int, suffix: str = "……（略）") -> str:
    if estimate_tokens(text) <= max_tokens:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if estimate_tokens(text[:mid]) + estimate_tokens(suffix) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + suffix
