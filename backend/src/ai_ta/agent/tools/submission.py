"""check_submission_json：檢查學生貼上的提交檔片段。

規則依〈官方評分說明〉第 3 節：最外層是「影像路徑 → 預測物件陣列」。只檢查格式，不判斷預測對不對，也不修改內容。
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

LABELS = ("solar_panel", "hotspot", "crack")
KEY = re.compile(r"^test/(EO|IR)/image/[^/\\]+\.\w+$")
MAX_COORD = 1_000_000
MAX_REASON = 500
MAX_PROBLEMS = 5


def _number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= MAX_COORD


def _object_problems(where: str, obj: Any) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where}要是 JSON 物件"]
    out = []
    label = obj.get("label")
    if label not in LABELS:
        out.append(f"{where}的 `label` 是 {label!r}，只能是 {'、'.join(LABELS)}（全小寫）")
    pts = obj.get("points")
    if not isinstance(pts, list) or not 2 <= len(pts) <= 100:
        out.append(f"{where}的 `points` 要有 2 到 100 個點")
    elif not all(isinstance(p, list) and len(p) == 2 and all(map(_number, p)) for p in pts):
        out.append(f"{where}的 `points` 每個點都要是兩個數值 [x, y]，不能是字串或 null")
    reason = obj.get("reason")
    if label in ("hotspot", "crack"):
        if reason is not None and not isinstance(reason, str):
            out.append(f"{where}的 `reason` 要是一個字串")
        elif isinstance(reason, str) and len(reason) > MAX_REASON:
            out.append(f"{where}的 `reason` 超過 {MAX_REASON} 字")
    return out


def _reject_constant(name: str) -> Any:
    raise ValueError(f"檔案裡不能出現 {name}")


def check_submission(text: str) -> list[str]:
    """回傳問題清單（最多 5 個）；沒有問題時是空的。"""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return ["沒有找到 JSON：最外層要是大括號包起來的物件"]
    try:
        data = json.loads(text[start: end + 1], parse_constant=_reject_constant)
    except ValueError as e:
        return [f"不是正確的 JSON：{e}"]
    problems: list[str] = []
    for key, value in data.items():
        if not KEY.match(key):
            problems.append(f"key `{key}` 要和 test_images.csv 的字串完全一樣，"
                            "例如 test/EO/image/檔名.jpg，前面不能加 ./")
        if not isinstance(value, list):
            problems.append(f"`{key}` 的內容要直接是物件陣列；沒有偵測結果時寫空陣列 []")
            continue
        for i, obj in enumerate(value, start=1):
            problems += _object_problems(f"`{key}` 的第 {i} 個物件", obj)
        if len(problems) >= MAX_PROBLEMS:
            break
    return problems[:MAX_PROBLEMS]


def looks_like_submission(text: str) -> bool:
    return "{" in text and '"' in text and bool(re.search(r"points|label|test/(?:EO|IR)", text))
