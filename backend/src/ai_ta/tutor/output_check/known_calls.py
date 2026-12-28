"""找出回覆的程式碼裡來路不明的函式。

小模型會編造看起來很像真的函式（`convert_to_aligned_rectangles`），學生照著查只會白費時間。
只檢查單獨呼叫的名稱：`model.train()` 這種物件的方法無法只看文字判斷，所以不檢查。
"""

from __future__ import annotations

import builtins
import keyword
import re

_BARE_CALL = re.compile(r"(?<![\w.])([A-Za-z_]\w*)\s*\(")
_OWN = re.compile(r"(?:def|class)\s+(\w+)|^\s*(\w+)\s*=(?!=)", re.M)
_STRING = re.compile(r"(\"\"\"|''').*?\1|\"[^\"\n]*\"|'[^'\n]*'", re.S)
_KEYWORDS = frozenset(keyword.kwlist)
# 講義和常用套件裡可以直接呼叫的名稱
_LIBRARY = frozenset(re.findall(r"\w+", """
Path Counter defaultdict OrderedDict namedtuple deepcopy copy sleep perf_counter partial tqdm glob choice shuffle sample
YOLO Polygon MultiPolygon Point box unary_union Image DataFrame Series read_csv concat ndarray array
DataLoader Dataset ConcatDataset Subset WeightedRandomSampler Tensor tensor Linear Conv2d CrossEntropyLoss FocalLoss
KFold GroupKFold StratifiedKFold StratifiedGroupKFold LeaveOneGroupOut GroupShuffleSplit train_test_split
precision_score recall_score f1_score confusion_matrix
Compose HorizontalFlip VerticalFlip RandomRotate90 Rotate RandomBrightnessContrast Normalize Resize KeypointParams
BboxParams
"""))


def unknown_calls(code: str, known_text: str = "") -> list[str]:
    """known_text：講義、參考資料和學生說過的話，裡面出現過的名稱都算有根據。"""
    text = _STRING.sub('""', code)
    bare = re.sub(r"#.*", "", text)
    own = {a or b for a, b in _OWN.findall(bare)}
    out: list[str] = []
    for name in _BARE_CALL.findall(bare):
        if (name in own or name in _KEYWORDS or name in _LIBRARY or hasattr(builtins, name) or name in out
                or re.search(rf"(?<!\w){re.escape(name)}(?!\w)", known_text)
                or re.search(rf"自己.*{re.escape(name)}", text)):  # 「# 自己補：score_class」是留給學生寫的
            continue
        out.append(name)
    return out
