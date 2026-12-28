"""領域錯誤。API 層把它們轉成使用者看得懂的訊息。"""

from __future__ import annotations


class DomainError(Exception):
    """所有領域規則違反的基底類別。"""

    code = "domain_error"


class ThreadClosedError(DomainError):
    code = "thread_closed"

    def __init__(self, thread_id: str) -> None:
        super().__init__(f"問題串 {thread_id} 已結束，請按「新問題」開始新的問題串。")
        self.thread_id = thread_id


class TierLimitReachedError(DomainError):
    code = "tier_limit_reached"

    def __init__(self) -> None:
        super().__init__("已經是最高層級（Tier 3）。先執行看看，把結果或錯誤訊息貼上來。")


class NotFoundError(DomainError):
    code = "not_found"

    def __init__(self, kind: str, ident: str) -> None:
        super().__init__(f"找不到{kind}：{ident}")
        self.kind = kind
        self.ident = ident


class ValidationError(DomainError):
    code = "validation_error"
