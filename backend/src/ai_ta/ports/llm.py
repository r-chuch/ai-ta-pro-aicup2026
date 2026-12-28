"""LLM 介面。所有 provider（Ollama、OpenAI 相容、Fake）都實作 LLMProvider。

換 LLM 只改設定（configs/*.yaml 的 llm.provider），不改業務程式。見 docs/adr/ADR-0001-llm-port.md。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})

    def as_function(self) -> dict[str, Any]:
        """Ollama 與 OpenAI 相容 API 共用的格式。"""
        return {"type": "function", "function": self.model_dump()}


class GenerationOptions(BaseModel):
    temperature: float = 0.4
    top_p: float = 0.9
    max_tokens: int = 512  # 引導式回覆應該簡短，順便控制延遲
    context_window: int | None = None
    stop: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)  # 各 provider 專屬參數直接透傳
    # 要求模型只輸出符合這個 JSON Schema 的內容（判讀學生、評審用）；各 adapter 轉成自己的格式
    json_schema: dict[str, Any] | None = None
    tools: list[ToolSpec] = Field(default_factory=list)  # 可以呼叫的工具；只有 chat() 會回傳 tool_calls


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


FinishReason = Literal["stop", "length", "aborted"]


class ChatResult(BaseModel):
    text: str
    model: str
    finish_reason: FinishReason
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int
    tool_calls: list[ToolCall] = Field(default_factory=list)


class StreamChunk(BaseModel):
    """串流的一小段。最後一段 done=True，帶 token 數與結束原因。"""

    text: str = ""
    done: bool = False
    finish_reason: FinishReason | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ProviderHealth(BaseModel):
    ok: bool
    provider: str
    detail: str = ""
    version: str | None = None


class ModelInfo(BaseModel):
    name: str
    size_bytes: int | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult: ...

    def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]: ...

    async def health(self) -> ProviderHealth: ...

    async def list_models(self) -> list[ModelInfo]: ...

    @property
    def model(self) -> str: ...


# ---- 錯誤型別 ----------------------------------------------------------------


class LLMError(Exception):
    code = "llm_error"
    hint = ""


class LLMUnavailableError(LLMError):
    code = "llm_unavailable"
    hint = "Ollama 沒有在執行，請執行 `ollama serve`（或開啟 Ollama 應用程式）。"


class ModelNotFoundError(LLMError):
    code = "model_not_found"

    def __init__(self, model: str) -> None:
        super().__init__(f"找不到模型 {model}")
        self.model = model
        self.hint = f"請先下載模型：`ollama pull {model}`"


class LLMTimeoutError(LLMError):
    code = "llm_timeout"
    hint = "模型回應逾時。可以縮小 context_window、換較小的模型，或調高 llm.timeout_s。"


class ContextOverflowError(LLMError):
    code = "context_overflow"
    hint = "prompt 超過模型的 context 長度，請調高 llm.options.context_window 或減少 rag.retrieval.top_k。"
