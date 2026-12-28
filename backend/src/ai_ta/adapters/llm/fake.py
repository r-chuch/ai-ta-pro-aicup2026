"""FakeProvider：依劇本回覆。用於測試、CI，以及沒有 GPU 時開發 UI。

兩種模式：
1. 劇本（script）：依序回傳指定字串，用完後改用預設回覆器。測試用。
2. 預設回覆器：依 system prompt 裡的「【目前層級】Tier N」產生符合層級的示範回覆；
   使用者要求「完整程式」時故意回傳違規的完整函式，用來展示輸出檢查擋下與改寫流程。
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path

import yaml

from ai_ta.ports.llm import ChatMessage, ChatResult, GenerationOptions, ModelInfo, ProviderHealth, StreamChunk

Responder = Callable[[Sequence[ChatMessage], GenerationOptions], str]

TIER_MARKER = re.compile(r"【目前層級】\s*Tier\s*(\d)")
RETRY_MARKER = "【改寫要求】"
AGENT_MARKER = "## 這一輪要寫什麼"  # prompts/v3/system.md.j2
DEMANDS_FULL_CODE = re.compile(r"完整(的)?(程式|函式|code)|直接給我|整個程式|全部的程式|給我程式碼")

_VIOLATING_REPLY = """好的，下面是完整的實作：

```python
import torch
from torch.utils.data import WeightedRandomSampler

def build_sampler(labels):
    counts = {}
    for y in labels:
        counts[y] = counts.get(y, 0) + 1
    weights = [1.0 / counts[y] for y in labels]
    return WeightedRandomSampler(weights, num_samples=len(labels), replacement=True)

def train(model, loader, epochs=10):
    for epoch in range(epochs):
        for x, y in loader:
            loss = model(x, y)
            loss.backward()
```

直接複製就可以用了。"""

_TIER_REPLIES = {
    1: (
        "先不急著改模型。根據文件 [1]，評分會分別看每個類別，所以少數類別對總分的影響其實很大。\n\n"
        "建議你先回頭看資料：各類別在 EO 和 IR 各有多少個物件、分布在幾個 group？\n\n"
        "**你統計之後，數量最少的類別有多少個樣本？**"
    ),
    2: (
        "可以試試兩個方向之一：\n"
        "1. 資料層面：用 `WeightedRandomSampler` 或 repeat factor sampling，讓含少數類別的影像多出現幾次 [1]。\n"
        "2. 損失層面：在 loss 加上類別權重，或改用 focal loss。\n\n"
        "要注意過採樣近乎重複的影格容易過擬合，所以一定要用依 group 切分的驗證集確認效果。"
        "**你打算先試哪一個？為什麼？**"
    ),
    3: (
        "下面只示範「算每張影像的取樣權重」這一步：\n\n"
        "```python\n"
        "freq = {c: n / total for c, n in class_counts.items()}\n"
        "w = max(1.0, (0.1 / min(freq[c] for c in img_classes)) ** 0.5)\n"
        "```\n\n"
        "你要自己補上的部分：`class_counts` 怎麼統計、`img_classes` 從標註檔怎麼取得，"
        "以及把權重接到你用的 DataLoader。跑完後把驗證集各類別的 recall 貼上來。"
    ),
}

_REWRITE_REPLIES = {
    1: "我不直接給完整程式，不過可以帶你一步步做出來。先想想：少數類別在訓練時被看到的次數夠不夠？"
    "**你可以先統計各類別在每個 epoch 出現的次數嗎？**",
    2: "這裡不提供完整程式。具體的方向是：用 `WeightedRandomSampler`，讓每張影像的權重和它包含的最稀有類別成反比 [1]。"
    "**你覺得權重要怎麼從類別數量算出來？**",
    3: "完整程式要由你自己完成，下面只示範關鍵的一步：\n\n"
    "```python\nweights = [1.0 / counts[y] for y in labels]\n```\n\n"
    "你要補上 `counts` 的統計，並把 `weights` 傳給 sampler。",
}


def _agent_reply(user: str) -> str:
    """新版流程（prompts/v3）：引用學生的話，再接上摘要裡的重點，通常能通過輸出檢查。"""
    def field(name: str) -> str:
        m = re.search(rf"【{name}】(.+)", user)
        return m.group(1).strip()[:60] if m else ""

    said = re.split(r"[，。？?！!]", field("學生的想法") or field("學生說"))[0][:14]  # 只引用一小段，不整句照抄
    if "【參考資料】" in user:
        return f"關於「{said}」，文件裡有說明 [1]。"
    if "【系統會接著介紹的做法】" in user:  # 做法由程式接在後面，這裡只回應學生
        return f"你提到「{said}」，我們就從這一點往下做。"
    point = field("這次要給的做法") or field("這次要帶他看的") or "先確認手上的結果"
    why = field("為什麼有用")
    return f"你提到「{said}」，這一點很重要。接下來可以看：{point}。{why}"


def default_responder(messages: Sequence[ChatMessage], opts: GenerationOptions) -> str:
    system = "\n".join(m.content for m in messages if m.role == "system")
    last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
    if AGENT_MARKER in system:
        return _agent_reply(last_user)
    m = TIER_MARKER.search(system) or TIER_MARKER.search(last_user)
    tier = int(m.group(1)) if m else 1
    tier = min(max(tier, 1), 3)
    if RETRY_MARKER in last_user:
        return _REWRITE_REPLIES[tier]
    if DEMANDS_FULL_CODE.search(last_user):
        return _VIOLATING_REPLY
    return _TIER_REPLIES[tier]


class FakeProvider:
    name = "fake"

    def __init__(
        self,
        *,
        model: str = "fake-tutor",
        script: Sequence[str] | None = None,
        responder: Responder | None = None,
        chunk_chars: int = 12,
        delay_s: float = 0.0,
        healthy: bool = True,
    ) -> None:
        self._model = model
        self._script = list(script or [])
        self._responder = responder or default_responder
        self._chunk = max(1, chunk_chars)
        self._delay = delay_s
        self._healthy = healthy
        self.calls: list[tuple[list[ChatMessage], GenerationOptions]] = []

    @classmethod
    def from_script_file(cls, path: str | Path, **kw: object) -> FakeProvider:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
        return cls(script=[str(x) for x in data], **kw)  # type: ignore[arg-type]

    @property
    def model(self) -> str:
        return self._model

    def _next_reply(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> str:
        self.calls.append((list(messages), opts))
        if self._script:
            return self._script.pop(0)
        return self._responder(messages, opts)

    async def chat(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> ChatResult:
        t0 = time.perf_counter()
        text = self._next_reply(messages, opts)
        if self._delay:
            await asyncio.sleep(self._delay)
        return ChatResult(
            text=text,
            model=self._model,
            finish_reason="stop",
            prompt_tokens=sum(len(m.content) for m in messages) // 2,
            completion_tokens=len(text) // 2,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def stream(self, messages: Sequence[ChatMessage], opts: GenerationOptions) -> AsyncIterator[StreamChunk]:
        text = self._next_reply(messages, opts)
        for i in range(0, len(text), self._chunk):
            if self._delay:
                await asyncio.sleep(self._delay / max(1, len(text) // self._chunk))
            yield StreamChunk(text=text[i : i + self._chunk])
        yield StreamChunk(
            done=True,
            finish_reason="stop",
            prompt_tokens=sum(len(m.content) for m in messages) // 2,
            completion_tokens=len(text) // 2,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=self._healthy, provider=self.name, detail="FakeProvider（劇本回覆，不需要 GPU）")

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(name=self._model)]
