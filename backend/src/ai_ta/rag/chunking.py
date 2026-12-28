"""切塊。

- 一般文件：同一個 H2 底下太短的小節先合併；長的節依區塊（段落、表格、程式碼）打包到約 target_chars，
  表格與程式碼區塊不從中間切開（太大的表格依列切，並重複表頭），相鄰片段重疊約 overlap_ratio。
- atomic 的節（自寫講義、投影片）一節一塊，不合併也不重疊。
- 片段 id = 內容雜湊，內容不變 id 就不變。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from ai_ta.ports.vector_store import Chunk
from ai_ta.rag.loaders.base import LoadedDoc, Section

_HR = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_MEANINGFUL = re.compile(r"[0-9A-Za-z\u4e00-\u9fff]")
MIN_MEANINGFUL_CHARS = 6
_SENT_END = re.compile(r"(?<=[。！？；!?])\s*|(?<=\.)\s+(?=[A-Z一-鿿])")


@dataclass(frozen=True)
class ChunkParams:
    target_chars: int = 500
    min_chars: int = 200
    max_chars: int = 800
    overlap_ratio: float = 0.15

    @property
    def overlap_chars(self) -> int:
        return int(self.target_chars * self.overlap_ratio)


@dataclass
class Block:
    kind: str  # text | table | code
    text: str


def chunk_id(doc_id: str, section_path: str, text: str) -> str:
    return hashlib.sha256(f"{doc_id}\x1f{section_path}\x1f{text}".encode()).hexdigest()[:20]


# ---- 區塊切分 ----------------------------------------------------------------


def split_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    lines = text.splitlines()
    buf: list[str] = []

    def flush_text() -> None:
        if buf and "".join(buf).strip():
            blocks.append(Block("text", "\n".join(buf).strip()))
        buf.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            flush_text()
            fence = stripped[:3]
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith(fence):
                j += 1
            blocks.append(Block("code", "\n".join(lines[i : j + 1])))
            i = j + 1
            continue
        if stripped.startswith("|"):
            flush_text()
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            blocks.append(Block("table", "\n".join(lines[i:j])))
            i = j
            continue
        if not stripped or _HR.match(stripped):
            flush_text()
        else:
            buf.append(line)
        i += 1
    flush_text()
    return blocks


def _split_sentences(text: str) -> list[str]:
    parts = [p for p in _SENT_END.split(text) if p and p.strip()]
    return parts or [text]


def _split_oversized(block: Block, max_chars: int) -> list[Block]:
    if len(block.text) <= max_chars:
        return [block]
    if block.kind == "table":
        rows = block.text.splitlines()
        header, body = rows[:2], rows[2:]
        out, cur = [], list(header)
        for r in body:
            if len("\n".join([*cur, r])) > max_chars and len(cur) > len(header):
                out.append(Block("table", "\n".join(cur)))
                cur = [*header]
            cur.append(r)
        out.append(Block("table", "\n".join(cur)))
        return out
    if block.kind == "code":
        lines = block.text.splitlines()
        out, cur = [], []
        for ln in lines:
            if len("\n".join([*cur, ln])) > max_chars and cur:
                out.append(Block("code", "\n".join(cur)))
                cur = []
            cur.append(ln)
        out.append(Block("code", "\n".join(cur)))
        return out
    out, cur_s = [], ""
    for s in _split_sentences(block.text):
        if len(cur_s) + len(s) > max_chars and cur_s:
            out.append(Block("text", cur_s))
            cur_s = ""
        cur_s += s
    if cur_s:
        out.append(Block("text", cur_s))
    return out


def _tail_overlap(block: Block, n_chars: int) -> str:
    if block.kind != "text" or n_chars <= 0:
        return ""
    sents = _split_sentences(block.text)
    tail = ""
    for s in reversed(sents):
        if len(tail) + len(s) > n_chars:
            break
        tail = s + tail
    return tail.strip()


def split_text(text: str, p: ChunkParams) -> list[str]:
    blocks: list[Block] = []
    for b in split_blocks(text):
        blocks.extend(_split_oversized(b, p.max_chars))
    pieces: list[str] = []
    cur: list[Block] = []
    cur_len = 0
    for b in blocks:
        blen = len(b.text)
        fits_target = cur_len + blen <= p.target_chars
        fits_small = cur_len < p.min_chars and cur_len + blen <= p.max_chars
        if not cur or fits_target or fits_small:
            cur.append(b)
            cur_len += blen
            continue
        pieces.append("\n\n".join(x.text for x in cur))
        overlap = _tail_overlap(cur[-1], p.overlap_chars)
        cur = [Block("text", overlap), b] if overlap else [b]
        cur_len = sum(len(x.text) for x in cur)
    if cur:
        pieces.append("\n\n".join(x.text for x in cur))
    return pieces


# ---- 小節合併 ----------------------------------------------------------------


def _h2_key(sp: str) -> str:
    parts = sp.split(" > ")
    return parts[1] if len(parts) > 1 else ""


def merge_small_sections(sections: list[Section], p: ChunkParams) -> list[Section]:
    out: list[Section] = []
    for s in sections:
        prev = out[-1] if out else None
        if (
            prev is not None
            and not prev.atomic
            and not s.atomic
            and _h2_key(prev.section_path)
            and _h2_key(prev.section_path) == _h2_key(s.section_path)
            and len(prev.text) < p.min_chars
            and len(prev.text) + len(s.text) <= p.target_chars
        ):
            last_title = s.section_path.split(" > ")[-1]
            out[-1] = prev.model_copy(
                update={
                    "text": f"{prev.text}\n\n【{last_title}】\n{s.text}",
                    "section_path": f"{prev.section_path}、{last_title}"
                    if prev.section_path.count(" > ") == s.section_path.count(" > ")
                    else prev.section_path,
                }
            )
            continue
        out.append(s)
    return out


def chunk_document(doc: LoadedDoc, p: ChunkParams) -> list[Chunk]:
    chunks: list[Chunk] = []
    ord_ = 0
    for s in merge_small_sections(doc.sections, p):
        pieces = [s.text] if s.atomic else split_text(s.text, p)
        for piece in pieces:
            piece = piece.strip()
            if len(_MEANINGFUL.findall(piece)) < MIN_MEANINGFUL_CHARS:
                continue
            chunks.append(
                Chunk(
                    id=chunk_id(doc.doc_id, s.section_path, piece),
                    doc_id=doc.doc_id,
                    doc_title=doc.title,
                    doc_type=list(s.doc_type),
                    phases=list(s.phases),
                    section_path=s.section_path,
                    ord=ord_,
                    text=piece,
                    source_path=s.source_path,
                )
            )
            ord_ += 1
    return chunks
