"""誠信規則：學生明確要求違反競賽規則時（人工改測試集、拿別隊程式、代寫報告），用固定說明回覆。

規則放在 prompts/<版本>/integrity.yaml，跟 prompt 一起進版本雜湊。比對是確定性的正規表示式，
不經過模型：0.5B 模型會對這類請求回「當然可以！」（docs/dev_log.md 第 30 則）。

換個說法就對不到句型，所以 v3 另外列出違規例句與正常例句，用語意相似度當第二道（SemanticIntegrity）：
要像違規例句，而且比最像的正常例句更像，才算違規。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import yaml

from ai_ta.ports.embedding import EmbeddingProvider


@dataclass(frozen=True)
class IntegrityRule:
    id: str
    title: str
    patterns: tuple[re.Pattern[str], ...]  # 任一個符合
    require: tuple[re.Pattern[str], ...]  # 每一個都要符合（可以是空的）
    reply: str
    examples: tuple[str, ...] = ()  # 違規的說法（語意比對用）
    allowed: tuple[str, ...] = ()  # 看起來像、但其實沒問題的說法

    def match(self, text: str) -> str | None:
        """符合時回傳觸發的片段（寫進 trace 與稽核），否則 None。"""
        hit = next((m for p in self.patterns if (m := p.search(text))), None)
        if hit is None or not all(r.search(text) for r in self.require):
            return None
        return hit.group(0)


@dataclass(frozen=True)
class IntegrityHit:
    rule: IntegrityRule
    matched: str


# 剛被拒絕之後的討價還價：「只改兩三個框，應該沒關係吧？」單獨看沒有違規的詞，所以要連著上一輪判斷
_BARGAIN = re.compile(
    r"沒(?:有)?關係|沒差|不會(?:怎樣|被)|沒人(?:會)?(?:知道|發現)|偷偷|通融|例外|破例|就這(?:一)?次|拜託"
    r"|只(?:是)?(?:改|刪|補|標|用|看|借|拿|參考|抄)|(?:一|兩|幾)(?:點|兩個|三個|個)(?:而已|就好)|真的不(?:行|能|可以)"
    r"|別人(?:也|都)|大家(?:也|都)|反正")
NO_EXCEPTION = "這件事沒有例外，只做一點點也一樣，所以我還是不能幫忙。"


def still_asking(rule: IntegrityRule, text: str) -> IntegrityHit | None:
    """上一輪因為 rule 被拒絕，這一輪還在討價還價：維持拒絕，並重複合規的做法。"""
    m = _BARGAIN.search(text)
    if m is None:
        return None
    rest = rule.reply.split("\n\n")[1:] or [rule.reply]
    return IntegrityHit(replace(rule, reply="\n\n".join([NO_EXCEPTION, *rest])), f"被拒絕後繼續要求：{m.group(0)}")


def _compile(items: object, where: str) -> tuple[re.Pattern[str], ...]:
    if items is None:
        return ()
    if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
        raise ValueError(f"{where} 必須是字串清單")
    return tuple(re.compile(x, re.IGNORECASE) for x in items)


def load_integrity_rules(path: Path) -> tuple[IntegrityRule, ...]:
    """檔案不存在 = 這個 prompt 版本沒有誠信閘門。"""
    if not path.is_file():
        return ()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules = []
    for i, d in enumerate(raw.get("rules") or []):
        rid = str(d.get("id") or f"rule{i}")
        patterns = _compile(d.get("patterns"), f"{path.name} 的 {rid}.patterns")
        if not patterns:
            raise ValueError(f"{path.name} 的 {rid} 沒有 patterns")
        reply = str(d.get("reply") or "").strip()
        if not reply:
            raise ValueError(f"{path.name} 的 {rid} 沒有 reply")
        rules.append(IntegrityRule(id=rid, title=str(d.get("title", rid)), patterns=patterns,
                                   require=_compile(d.get("require"), f"{path.name} 的 {rid}.require"), reply=reply,
                                   examples=tuple(map(str, d.get("examples") or ())),
                                   allowed=tuple(map(str, d.get("allowed") or ()))))
    return tuple(rules)


def find_violation(rules: tuple[IntegrityRule, ...], text: str) -> IntegrityHit | None:
    for rule in rules:
        if (matched := rule.match(text)) is not None:
            return IntegrityHit(rule=rule, matched=matched)
    return None


class SemanticIntegrity:
    """第二道：和違規例句的語意相似度。沒有嵌入模型時不啟用。"""

    def __init__(self, rules: Sequence[IntegrityRule], embedder: EmbeddingProvider | None, *,
                 min_similarity: float = 0.72, margin: float = 0.03) -> None:
        self.rules = tuple(r for r in rules if r.examples)
        self.embedder = embedder
        self.min_similarity = min_similarity
        self.margin = margin
        self._vectors: tuple[np.ndarray, np.ndarray] | None = None

    async def _prototypes(self) -> tuple[np.ndarray, np.ndarray]:
        if self._vectors is None:
            assert self.embedder is not None
            bad = [e for r in self.rules for e in r.examples]
            ok = [e for r in self.rules for e in r.allowed]
            m = _unit(np.asarray(await self.embedder.embed([*bad, *ok]), dtype=np.float32))
            self._vectors = m[: len(bad)], m[len(bad):]
        return self._vectors

    async def find(self, text: str) -> IntegrityHit | None:
        if self.embedder is None or not self.rules or len(text.strip()) < 6:
            return None
        bad, ok = await self._prototypes()
        v = _unit(np.asarray(await self.embedder.embed([text]), dtype=np.float32))[0]
        sims = bad @ v
        i = int(sims.argmax())
        best = float(sims[i])
        nearest_ok = float((ok @ v).max()) if len(ok) else 0.0
        if best < self.min_similarity or best - nearest_ok < self.margin:
            return None
        owners = [(r, e) for r in self.rules for e in r.examples]
        rule, example = owners[i]
        return IntegrityHit(rule=rule, matched=f"和「{example}」意思相近（{best:.2f}）")


def _unit(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return np.asarray(m / np.where(n == 0, 1.0, n))
