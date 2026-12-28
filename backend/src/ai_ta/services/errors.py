"""把各層錯誤轉成使用者看得懂的 (code, message, hint)。API 與 CLI 共用。"""

from __future__ import annotations

from dataclasses import dataclass

from ai_ta.domain import DomainError
from ai_ta.ports.llm import LLMError


@dataclass(frozen=True)
class UserFacingError:
    code: str
    message: str
    hint: str = ""
    status: int = 500


def to_user_error(e: BaseException) -> UserFacingError:
    if isinstance(e, LLMError):
        status = 503 if e.code in ("llm_unavailable", "model_not_found") else 504 if e.code == "llm_timeout" else 502
        return UserFacingError(e.code, str(e) or e.__class__.__name__, getattr(e, "hint", ""), status)
    if isinstance(e, DomainError):
        status = {"not_found": 404, "thread_closed": 409, "tier_limit_reached": 409}.get(e.code, 400)
        return UserFacingError(e.code, str(e), "", status)
    if isinstance(e, FileNotFoundError):
        return UserFacingError("file_not_found", str(e), "", 404)
    return UserFacingError("internal_error", f"{e.__class__.__name__}: {e}", "請查看後端 log", 500)
