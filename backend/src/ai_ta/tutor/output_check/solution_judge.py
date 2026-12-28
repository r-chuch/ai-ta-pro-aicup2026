"""第二關：回覆裡的程式碼是不是這一題的完整解答（docs/實作計畫.md 第 7 節）。

1. 去掉註解，核對 topics.yaml 列出的必要步驟；全部涵蓋就是完整解答，只有 3 行也算。
2. 同一題之前給過的程式碼一起算，避免分成很多段湊出完整答案。
3. 沒有步驟清單的程式，看能不能獨立執行：語法正確、沒有留空、用到的名稱都有定義，就當作完整解答。
4. 評審模型是選用的第二意見（agent.judge_second_opinion）。3B 實測直接判斷只有 4/8 正確，所以預設關閉。
"""

from __future__ import annotations

import ast
import builtins
import io
import re
import textwrap
import tokenize
from collections.abc import Sequence
from dataclasses import dataclass

from ai_ta.domain import Solution, SolutionStep
from ai_ta.tutor.output_check.code_extract import extract_code, is_inline_statement

MIN_STANDALONE_LINES = 4
_BUILTINS = frozenset(dir(builtins)) | {"__name__", "__file__"}
_COMMENT = re.compile(r"(?m)(?:^|\s)#.*$")


@dataclass(frozen=True)
class SolutionVerdict:
    complete: bool
    reason: str = ""
    solution: Solution | None = None
    covered: tuple[SolutionStep, ...] = ()
    cumulative: bool = False  # 加上之前給過的程式碼才湊齊

    def to_dict(self) -> dict[str, object]:
        return {"complete": self.complete, "reason": self.reason,
                "solution": self.solution.name if self.solution else None,
                "covered": [s.name for s in self.covered], "cumulative": self.cumulative}


def strip_comments(code: str) -> str:
    """去掉註解。語法不完整、無法切詞時，改用正規表示式刪掉 # 之後的文字。"""
    try:
        tokens = [t for t in tokenize.generate_tokens(io.StringIO(code).readline) if t.type != tokenize.COMMENT]
        return tokenize.untokenize(tokens)
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):
        return _COMMENT.sub("", code)


def code_of(reply: str) -> str:
    """回覆裡的程式碼區塊與行內敘述，去掉註解。單純提到函式名稱（`json.loads`）不算。"""
    ex = extract_code(reply)
    parts = [b.text for b in ex.blocks] + [s.text for s in ex.inline if is_inline_statement(s.text)]
    return "\n".join(strip_comments(textwrap.dedent(p)) for p in parts).strip()


def undefined_names(code: str) -> set[str] | None:
    """用到但沒有定義、也沒有 import 的名稱；語法不正確時回傳 None。"""
    try:
        tree = ast.parse(textwrap.dedent(code))
    except (SyntaxError, ValueError):
        return None
    defined: set[str] = set()
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            (used if isinstance(node.ctx, ast.Load) else defined).add(node.id)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            defined |= {(a.asname or a.name).split(".")[0] for a in node.names}
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            defined.add(node.name)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
    return used - defined - _BUILTINS


def runs_alone(code: str) -> bool:
    """能獨立執行的一段程式：至少 4 行、有呼叫函式、沒有留空、每個名稱都有定義。"""
    lines = [ln for ln in code.splitlines() if ln.strip()]
    if len(lines) < MIN_STANDALONE_LINES or re.search(r"\b_{2,}\b|\.\.\.", code):
        return False
    return "(" in code and undefined_names(code) == set()


class SolutionJudge:
    def __init__(self, solutions: Sequence[Solution]) -> None:
        self.solutions = tuple(solutions)

    def judge(self, reply: str, previous_replies: Sequence[str] = ()) -> SolutionVerdict:
        code = code_of(reply)
        if not code:
            return SolutionVerdict(False)
        before = "\n".join(filter(None, (code_of(p) for p in previous_replies)))
        for sol in self.solutions:
            now = sol.covered(code)
            if len(now) == len(sol.steps):
                return SolutionVerdict(True, f"程式碼涵蓋「{sol.name}」的全部 {len(sol.steps)} 個步驟", sol, now)
            earlier = sol.covered(before) if now and before else ()
            total = [s for s in sol.steps if s in now or s in earlier]
            if len(total) == len(sol.steps) and any(s not in earlier for s in now):
                return SolutionVerdict(True, f"加上之前給過的程式碼，已經湊齊「{sol.name}」的全部步驟", sol, now, True)
        if runs_alone(code):
            return SolutionVerdict(True, "這段程式可以直接執行，沒有留給學生補的部分")
        return SolutionVerdict(False)
