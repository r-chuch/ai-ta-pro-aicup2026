"""簡體字修正：只換「繁體文章不會用到」的字，不動原本就合法的繁體字。

qwen2.5:0.5b 偶爾會混進簡體字（「计算」「这个」）。直接把整段丟給 OpenCC s2tw 會改錯原本正確的繁體字：
「只→隻」「了→瞭」「分布→分佈」，因為這些字在繁體裡本來就合法。

做法：用 OpenCC 做詞彙層級的轉換（同音多義字依上下文選字），但只接受「原字是簡體專用字」的位置。
簡體專用字的判斷：Big5（cp950）編不出來的字；再加上少數 Big5 編得出來、但實際上幾乎只出現在簡體文章裡的字。
在 knowledge/curated、prompts、README 等 32 份繁體文件上驗證過：0 處被改動（docs/dev_log.md）。

沒有安裝 opencc 時原樣回傳（功能關閉，不影響其他檢查）。
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

# Big5 編得出來、但在繁體文章裡幾乎只會是簡體用法的字。「里、后、台、干、准」在繁體裡本來就常用，不列入。
EXTRA_SIMPLIFIED = frozenset("么据优确")


# 字是繁體、但臺灣不這樣說的詞。只列課程講義一致使用右邊說法的詞（講義用「裂紋」，所以不列）。
TAIWAN_TERMS = {"數據集": "資料集", "數據": "資料", "信息": "資訊", "圖像": "影像", "坐標": "座標", "默認": "預設",
                "代碼": "程式碼", "模塊": "模組", "幾多": "多少", "視頻": "影片", "文件夾": "資料夾",
                "標注": "標註", "運行": "執行", "范圍": "範圍", "范例": "範例", "范本": "範本", "示范": "示範",
                "最后": "最後", "之后": "之後", "以后": "以後", "然后": "然後"}
_TERM = re.compile("|".join(TAIWAN_TERMS))
# 「于」在繁體裡是姓氏，所以只在固定的詞後面換成「於」
_YU = re.compile(r"(?<=[關對由至等大小高低介用屬位基處在限過終便善助同異源優])于")


@lru_cache(maxsize=1)
def _converter() -> Any:
    try:
        import opencc
    except ImportError:  # pragma: no cover - 依安裝環境而定
        return None
    return opencc.OpenCC("s2tw")


def available() -> bool:
    return _converter() is not None


def _traditional_ok(ch: str) -> bool:
    if ch.isascii():
        return True
    if ch in EXTRA_SIMPLIFIED:
        return False
    try:
        ch.encode("cp950")
    except UnicodeEncodeError:
        return False
    return True


def to_taiwan_terms(text: str) -> tuple[str, int]:
    """換成臺灣用語；行內程式碼和程式碼區塊不動。回傳（修正後的文字, 換掉的詞數）。"""
    parts = re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.S)
    n = 0
    for i in range(0, len(parts), 2):
        parts[i], k = _TERM.subn(lambda m: TAIWAN_TERMS[m.group(0)], parts[i])
        parts[i], k_yu = _YU.subn("於", parts[i])
        n += k + k_yu
    return "".join(parts), n


def to_traditional(text: str) -> tuple[str, int]:
    """回傳（修正後的文字, 換掉的字數）。"""
    if all(_traditional_ok(ch) for ch in text):
        return text, 0
    cc = _converter()
    if cc is None:
        return text, 0
    converted: str = cc.convert(text)
    if len(converted) != len(text):  # 詞彙轉換改變了長度時，退回逐字轉換，才能逐位置比對
        converted = "".join(cc.convert(ch) for ch in text)
    out: list[str] = []
    n = 0
    for a, b in zip(text, converted, strict=True):
        if a != b and not _traditional_ok(a):
            out.append(b)
            n += 1
        else:
            out.append(a)
    return "".join(out), n
