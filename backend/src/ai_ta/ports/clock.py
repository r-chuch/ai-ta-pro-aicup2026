"""時鐘介面。時間戳一律由伺服器產生（Asia/Taipei），不接受用戶端傳入。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def __init__(self, tz: str = "Asia/Taipei") -> None:
        self._tz = load_tz(tz)

    def now(self) -> datetime:
        t = datetime.now(self._tz)
        return t.replace(microsecond=t.microsecond // 1000 * 1000)  # 毫秒精度，序列化穩定


class FixedClock:
    """測試用：每次呼叫前進 step 秒。"""

    def __init__(self, start: datetime, step_s: float = 1.0) -> None:
        self._t = start
        self._step = timedelta(seconds=step_s)

    def now(self) -> datetime:
        t = self._t
        self._t = t + self._step
        return t


def load_tz(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:  # Windows 沒有 tzdata 時退回固定 +08:00
        return timezone(timedelta(hours=8), name)
