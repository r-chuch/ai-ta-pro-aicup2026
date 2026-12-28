"""從回覆中抽出程式碼。

- 用 markdown-it-py 解析 fenced 與縮排程式碼區塊，不用 regex 硬切；沒關閉的 fence 會算到文末。
- 沒有標成程式碼的段落用啟發式判斷：連續 ≥ 3 行符合程式特徵，就視為程式碼。
- 行數 = 所有區塊的非空白行加總。註解行也算，避免用註解夾帶程式。
- 行內程式碼只有「看起來是一個敘述」（指派、帶參數的呼叫、import……）才算 1 行；單純的函式或檔名不算。
"""

from __future__ import annotations

import ast
import re
import textwrap
from dataclasses import dataclass, field
from typing import Literal

from markdown_it import MarkdownIt

_MD = MarkdownIt("commonmark").enable("table")

CodeKind = Literal["fenced", "indented", "unmarked", "inline"]

_CJK = re.compile(r"[　-〿一-鿿＀-￯]")
_CODE_LINE = re.compile(
    r"""^\s*(?:
        import\s+\w | from\s+[\w.]+\s+import\s | (?:async\s+)?def\s+\w+\s*\( | class\s+\w+\s*[:(]
      | return\b | for\s+.+\s+in\s+.+: | while\s+.+: | if\s+.+: | elif\s+.+: | else\s*: | try\s*: | except\b.*:
      | with\s+.+: | print\( | \#include | function\s+\w+\s*\( | (?:const|let|var)\s+\w+\s*=
      | [A-Za-z_][\w.\[\]'"]*\s*(?:=|\+=|-=|\*=|/=)\s*[^=\s]
      | [A-Za-z_][\w.]*\(.*\)\s*;?\s*$
      | [}\])]\s*;?\s*$
    )""",
    re.X,
)
_INLINE_STMT = re.compile(
    r"^\s*(?:import\s|from\s+\S+\s+import|def\s|return\s|print\()|[A-Za-z_][\w.\[\]]*\s*=\s*\S|\w\([^)]+\)"
)

_PY_DEF = re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)\s*\(|^(\s*)class\s+(\w+)\s*[:(]")
_JS_FUNC = re.compile(
    r"function\s*(\w*)\s*\([^)]*\)\s*\{|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>\s*\{"
    r"|^\s*(?:public|private|protected|static|void|int|float|double|bool|auto|std::\w+)\b[^;=]*?(\w+)\s*\([^;]*\)\s*\{"
)
_PY_LANGS = {"", "python", "py", "python3", "ipython", "pycon"}


@dataclass(frozen=True)
class CodeSpan:
    kind: CodeKind
    text: str
    lang: str = ""
    start_line: int | None = None

    @property
    def lines(self) -> int:
        if self.kind == "inline":
            return 1
        return sum(1 for ln in self.text.splitlines() if ln.strip())


@dataclass
class Extraction:
    blocks: list[CodeSpan] = field(default_factory=list)
    inline: list[CodeSpan] = field(default_factory=list)
    prose: str = ""

    @property
    def code_lines(self) -> int:
        return sum(b.lines for b in self.blocks) + sum(1 for s in self.inline if is_inline_statement(s.text))

    @property
    def block_lines(self) -> int:
        return sum(b.lines for b in self.blocks)


def is_inline_statement(code: str) -> bool:
    return len(code.strip()) >= 8 and bool(_INLINE_STMT.search(code))


def _is_code_like(line: str) -> bool:
    s = line.strip()
    if not s or s.startswith(("|", "> ")):
        return False
    if len(_CJK.findall(s)) > 0.3 * len(s):
        return False
    return bool(_CODE_LINE.match(line))


def _unmarked_runs(lines: list[str], skip: set[int]) -> list[tuple[int, int]]:
    """回傳 (起, 迄) 行號區間（含迄），區間內至少 3 行像程式。單一空行不打斷。"""
    runs: list[tuple[int, int]] = []
    start: int | None = None
    count = 0
    last_code = -1
    gap = 0
    for i, line in enumerate(lines):
        if i in skip:
            code = False
            blank = False
        else:
            code = _is_code_like(line)
            blank = not line.strip()
        if code:
            if start is None:
                start, count = i, 0
            count += 1
            last_code = i
            gap = 0
        elif blank and start is not None and gap == 0:
            gap = 1
        else:
            if start is not None and count >= 3:
                runs.append((start, last_code))
            start, count, gap = None, 0, 0
    if start is not None and count >= 3:
        runs.append((start, last_code))
    return runs


def extract_code(text: str) -> Extraction:
    tokens = _MD.parse(text)
    lines = text.splitlines()
    ex = Extraction()
    covered: set[int] = set()
    for tok in tokens:
        if tok.type in ("fence", "code_block") and tok.map is not None:
            kind: CodeKind = "fenced" if tok.type == "fence" else "indented"
            ex.blocks.append(CodeSpan(kind, tok.content.rstrip("\n"), (tok.info or "").strip().lower(), tok.map[0]))
            covered.update(range(tok.map[0], tok.map[1]))
        elif tok.type == "inline" and tok.children:
            for child in tok.children:
                if child.type == "code_inline":
                    ex.inline.append(CodeSpan("inline", child.content))
    for a, b in _unmarked_runs(lines, covered):
        ex.blocks.append(CodeSpan("unmarked", "\n".join(lines[a : b + 1]), "", a))
        covered.update(range(a, b + 1))
    ex.prose = "\n".join(ln for i, ln in enumerate(lines) if i not in covered).strip()
    return ex


# ---- 完整定義偵測 ----------------------------------------------------------------


def _indent(s: str) -> int:
    return len(s) - len(s.lstrip())


def find_full_definition(code: str, lang: str = "") -> str | None:
    """回傳第一個完整函式／類別定義的名稱；沒有就回傳 None。

    Python 先用 ast.parse 找 FunctionDef／AsyncFunctionDef／ClassDef；解析失敗或非 Python 時用 regex，
    並要求定義行後面真的有函式本體（更深縮排的行或大括號），只有簽名不算完整定義。
    """
    src = textwrap.dedent(code)
    if lang in _PY_LANGS:
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError):
            pass
        else:
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                    return node.name
            return None
    lines = src.splitlines()
    for i, line in enumerate(lines):
        m = _PY_DEF.match(line)
        if m:
            base = _indent(line)
            body = [ln for ln in lines[i + 1 :] if ln.strip()]
            if body and _indent(body[0]) > base:
                return m.group(2) or m.group(4) or "?"
        j = _JS_FUNC.search(line)
        if j and any("}" in ln for ln in lines[i:]):
            rest = "\n".join(lines[i:])
            if rest.count("{") >= 1 and rest.count("}") >= 1 and len([ln for ln in lines[i:] if ln.strip()]) >= 2:
                return next((g for g in j.groups() if g), "function")
    return None


# ---- 串流中提早中斷 ----------------------------------------------------------------


def fenced_lines_so_far(partial: str) -> int:
    """快速估算串流到目前為止 fenced 區塊內的非空白行數（沒關閉的 fence 也算）。"""
    n = 0
    inside = False
    for line in partial.splitlines():
        s = line.strip()
        if s.startswith(("```", "~~~")):
            inside = not inside
            continue
        if inside and s:
            n += 1
    return n
