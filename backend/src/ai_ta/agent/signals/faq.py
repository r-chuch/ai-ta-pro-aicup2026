"""常見問題的標題：判斷學生是不是在查事實，以及換一種問法再查一次。

官方說明和自編的常見問題都用問句當標題（「最終排名看 Public 還是 Private？」）。
學生的問句和某個標題很像，就是在查事實；口語的問法檢索不到時，改用那個標題去查。
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable, Sequence
from typing import Any

Embed = Callable[[Sequence[str]], Awaitable[Any]]  # 回傳單位向量矩陣，或 None（沒有嵌入模型）

_NUMBER = re.compile(r"^\s*Q?\d+[.、．]?\s*")
_QUESTION = re.compile(r"[^？?]{4,}[？?]")


def faq_questions(section_paths: Iterable[str]) -> list[str]:
    """從章節路徑取出問句標題；一個標題有兩個問句時分開。"""
    out: dict[str, None] = {}
    for path in section_paths:
        title = _NUMBER.sub("", path.split(" > ")[-1].replace("`", ""))
        for q in _QUESTION.findall(title):
            if not re.search(r"為什麼|怎麼辦", q):  # 除錯題要引導，不是查事實
                out.setdefault(q.strip())
    return list(out)


class FaqTitles:
    def __init__(self, section_paths: Callable[[], Iterable[str]], embed: Embed) -> None:
        self._paths = section_paths
        self._embed = embed
        self._titles: list[str] = []
        self._vectors: Any = None

    async def nearest(self, text: str) -> tuple[str, float]:
        """最像的標題和相似度；沒有標題或沒有嵌入模型時回傳 ("", 0)。"""
        titles = faq_questions(self._paths())
        if titles != self._titles:  # 重建索引後標題可能改變
            self._titles, self._vectors = titles, (await self._embed(titles) if titles else None)
        if self._vectors is None:
            return "", 0.0
        query = await self._embed([text])
        if query is None:
            return "", 0.0
        sims = self._vectors @ query[0]
        i = int(sims.argmax())
        return self._titles[i], float(sims[i])
