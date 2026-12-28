"""Fake 嵌入：字元 bigram 雜湊到固定維度後 L2 正規化。

不需要模型，而且字面相近的文字向量也相近，足夠讓測試與無 GPU 開發時的檢索有意義。
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence


class FakeEmbedding:
    name = "fake"

    def __init__(self, *, dimension: int = 64, model: str = "fake-embed") -> None:
        self.dimension = dimension
        self.model = model

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dimension
        s = "".join(text.lower().split())
        grams = [s[i : i + 2] for i in range(max(1, len(s) - 1))]
        for g in grams:
            h = int.from_bytes(hashlib.blake2b(g.encode("utf-8"), digest_size=4).digest(), "little")
            v[h % self.dimension] += 1.0 if (h >> 31) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]
