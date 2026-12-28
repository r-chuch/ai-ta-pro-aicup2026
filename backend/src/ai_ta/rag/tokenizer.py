"""中文 BM25 用的斷詞：jieba（搜尋引擎模式）+ 自訂詞典 + 停用詞。"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

import jieba

jieba.setLogLevel(logging.WARNING)

# 自訂詞典的內建詞（knowledge/userdict.txt 可再補充）
BUILTIN_TERMS = [
    "tiou", "bertscore", "hotspot", "crack", "eo", "ir",
    "polygon", "labelme", "baseline", "prb-fpn", "qwen", "yolo", "submission.json",
    "test_images.csv", "train_groups.csv", "make_submission.py", "reason", "aidea", "iou", "nms",
    "偽彩色", "熱影像", "可見光", "熱點", "破裂", "太陽能板", "成因", "根因", "根因文字", "提交檔",
    "驗證集", "測試集", "訓練集", "類別不平衡", "資料增強", "排行榜", "門檻", "信心分數", "外部資料",
    "預訓練", "過採樣", "欠採樣", "多邊形", "標註", "灰階", "退件", "上傳次數",
]

STOPWORDS = frozenset([
    "的", "了", "是", "在", "和", "與", "及", "或", "我", "你", "他", "她", "它", "我們", "你們", "要", "會",
    "有", "嗎", "呢", "吧", "啊", "怎麼", "怎樣", "什麼", "為什麼", "如何", "這", "那", "這個", "那個",
    "一個", "一下", "可以", "能", "就", "也", "都", "還", "很", "再", "把", "被", "讓", "給", "對", "從",
    "到", "以", "為", "之", "中", "上", "下", "而", "但", "如果", "所以", "因為", "請問", "請", "想", "想要",
    "應該", "需要", "該", "自己", "一些", "哪些", "哪", "多少", "幾", "個", "時", "時候", "the", "a", "an",
    "of", "to", "and", "or", "is", "are", "be", "in", "on", "for", "with", "how", "what", "why", "do",
    "does", "i", "my", "you", "it", "this", "that",
])

_KEEP = re.compile(r"[0-9a-z\u4e00-\u9fff]")
# jieba 會在底線處切開，solar_panel、f1_tiou 這類識別字另外整個保留成一個詞
_IDENT = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+")


@lru_cache(maxsize=4)
def _tokenizer(user_dict: str | None) -> jieba.Tokenizer:
    tk = jieba.Tokenizer()
    for term in BUILTIN_TERMS:
        tk.add_word(term, freq=50000)
    if user_dict and Path(user_dict).exists():
        for line in Path(user_dict).read_text(encoding="utf-8").splitlines():
            term = line.split("#", 1)[0].strip()
            if term:
                tk.add_word(term.split()[0].lower(), freq=50000)
    return tk


class Tokenizer:
    def __init__(self, user_dict: str | Path | None = None) -> None:
        self._user_dict = str(user_dict) if user_dict else None

    def tokenize(self, text: str) -> list[str]:
        tk = _tokenizer(self._user_dict)
        lowered = text.lower()
        out = _IDENT.findall(lowered)
        for tok in tk.lcut_for_search(lowered):
            tok = tok.strip()
            if not tok or tok in STOPWORDS or not _KEEP.search(tok):
                continue
            out.append(tok)
        return out
