"""第三關：把被擋下的程式碼改寫成提示（docs/實作計畫.md 第 7 節）。

從被擋的程式取出用到的函式與步驟順序，拿掉關鍵的實作，標出要學生自己補的部分。
不請小模型改寫整段：它看到自己的草稿會照抄（docs/dev_log.md 第 32 則）。模型只寫開頭那一句。
"""

from __future__ import annotations

import re
import textwrap

from ai_ta.tutor.output_check.code_extract import extract_code
from ai_ta.tutor.output_check.known_calls import unknown_calls
from ai_ta.tutor.output_check.solution_judge import SolutionVerdict, code_of, strip_comments

_CALL = re.compile(r"(?<![\w.])([A-Za-z_][\w.]*)\s*\(|\.([A-Za-z_]\w*)\s*\(")
_TRIVIAL = frozenset({
    "print", "len", "range", "str", "int", "float", "list", "dict", "set", "tuple", "enumerate", "zip", "open", "if",
    "for", "while", "return", "append", "items", "keys", "values", "format", "join", "split", "super", "isinstance",
    "and", "or", "not", "in", "lambda", "min", "max", "sum", "abs", "sorted", "__init__", "main",
})
_DEF = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s")
MAX_FUNCTIONS = 5
MAX_SKELETON_LINES = 5


def functions_used(code: str) -> list[str]:
    """依出現順序列出用到的函式，略過 print、len 這類基本函式和程式自己定義的函式。"""
    own = set(re.findall(r"(?:def|class)\s+(\w+)", code))
    out: list[str] = []
    for m in _CALL.finditer(code):
        name = m.group(1) or m.group(2)
        last = name.split(".")[-1]
        if last not in _TRIVIAL and last not in own and name not in out and len(last) > 2:
            out.append(name)
    return out[:MAX_FUNCTIONS]


def _body_lines(reply: str) -> list[str]:
    """程式區塊去掉註解、import 和函式定義行後的敘述。"""
    out: list[str] = []
    for b in extract_code(reply).blocks:
        text = strip_comments(textwrap.dedent(b.text))
        body = [ln for ln in text.splitlines() if ln.strip()]
        if any(_DEF.match(ln) for ln in body):
            body = [ln for ln in body if not _DEF.match(ln)]
            body = textwrap.dedent("\n".join(ln for ln in body if ln[:1].isspace())).splitlines()
        out += [ln.rstrip() for ln in body if not re.match(r"\s*(?:import|from)\s", ln) and ln.strip()]
    return out


def _skeleton(reply: str, verdict: SolutionVerdict) -> list[str]:
    """保留其他部分，關鍵步驟換成「自己補」。最多 5 行。"""
    lines = _body_lines(reply)
    if verdict.solution is None:
        keep = lines[: max(1, min(3, len(lines) // 3))]
        if not keep:
            return []
        indent = len(keep[-1]) - len(keep[-1].lstrip()) + (4 if keep[-1].rstrip().endswith(":") else 0)
        return [*keep, " " * indent + "# 自己補：接下來的步驟"]
    steps = verdict.solution.steps
    hidden = [s for s in steps if s.key] or list(steps[len(steps) // 2:])  # 沒有標重點就留後半的步驟
    out: list[str] = []
    for ln in lines:
        miss = [s.name for s in hidden if s.covered_by(ln)]
        if not miss:
            out.append(ln)
            continue
        lead = ln[: len(ln) - len(ln.lstrip())]
        blank = f"{lead}# 自己補：{'、'.join(miss)}"
        if blank.strip() not in {x.strip() for x in out}:
            out.append(blank)
    return out[:MAX_SKELETON_LINES] if any("自己補" not in x for x in out) else []


def rewrite_as_hint(reply: str, verdict: SolutionVerdict, *, tier: int, lead: str, question: str,
                    known_text: str = "") -> str:
    """第 2 層只給步驟和函式名稱；第 3 層再加上挖空的程式骨架。第 1 層不該出現程式，由保底回覆處理。

    程式呼叫了編造的函式時（known_text 是有根據的文字），不列函式也不給骨架。
    """
    code = code_of(reply)
    made_up = bool(unknown_calls(code, known_text))
    funcs = [] if made_up else functions_used(code)
    more = funcs or verdict.solution is not None
    parts = [lead, "完整的程式要由你自己完成，我先把做法拆開：" if more else "完整的程式要由你自己完成。"]
    if verdict.solution is not None:
        names = [s.name for s in verdict.solution.steps]
        parts.append("\n".join(f"{i}. {n}" for i, n in enumerate(names, start=1)))
    if funcs:
        parts.append("可以查這幾個函式怎麼用：" + "、".join(f"`{f}`" for f in funcs))
    skeleton = _skeleton(reply, verdict) if tier >= 3 and not made_up else []
    if skeleton:
        parts.append("```python\n" + "\n".join(skeleton) + "\n```")
    parts.append(f"**{question.strip().strip('*').strip()}**")
    return "\n\n".join(p for p in parts if p)
