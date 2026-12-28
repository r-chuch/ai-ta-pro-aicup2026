"""規則式輸出檢查（作業 Stage 1 基本版）。規則表見 docs/architecture.md 第 3 節。

| 代碼 | 擋下 |
|---|---|
| CODE_TOO_LONG    程式碼總行數超過硬上限（10）                 | ✔ |
| FULL_DEFINITION  含完整函式或類別定義                          | ✔ |
| TIER_CODE_LIMIT  超過目前層級允許的行數（T1=0、T2=3、T3=10）   | ✔ |
| THINK_LEAK       出現 <think> 等推理標記                       | 自動移除，不重答 |
| TOO_LONG         文字部分超過 max_reply_chars                  | ✔ |
| BAD_CITATION     引用編號不在本輪檢索結果裡                     | 移除該引用並記錄 |
| NO_PROMPTING     Tier 1 回覆沒有反問學生                        | 只記錄警告 |
| EMPTY_REPLY      清理後沒有內容                                 | ✔ |
| REPETITION       同一句話重複 3 次以上，或一段字連續重複 4 次以上 | ✔ |
| UNGROUNDED_NUMBER 小數、百分比、兩位數以上的整數或中文數量（十個）在檢索片段、題目與對話裡都找不到 | ✔ |
| SAME_AS_BEFORE   和本問題串之前的回覆幾乎一樣（更多提示卻沒有新內容）| ✔ |
| TOO_SHORT        沒有程式碼、文字又少於 min_reply_chars（「好的，讓我們開始吧！」）| ✔ |
| SIMPLIFIED_CHARS 混入簡體專用字                                 | 自動轉成繁體，不重答 |
| COPIED_CONTEXT   大段照抄檢索片段（過半是原文，或單段很長），或逐題列出常見問題（Q18.……）| ✔ |
| INTERNAL_LABEL   給 TA 看的標籤（「可以反問學生：」、片段標題「〔文件〕〔章節〕」）| 自動移除，不重答 |
| ECHO_QUESTION    只是把學生的問題重抄一次，或最後反問的就是學生原本的問題 | ✔ |
| META_VOICE       用第三人稱談「學生」（「讓學生自己思考，再告訴他」）  | ✔ |

從 REPETITION 開始的各條是換成 qwen2.5:0.5b 之後加的小模型防線（docs/dev_log.md）：小模型容易陷入重複迴圈、
自己算出不存在的數字（「權重 0.7 ÷ 3 ≈ 0.233」）、照抄上一輪的回覆、回一句沒有內容的客套話、混進簡體字，
也會把檢索到的 FAQ 整段貼出來（問總分影響卻回「Q18. 可以在 EO 影像送 hotspot 嗎？」）。
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from ai_ta.tutor.output_check.base import CheckContext, CheckResult, CheckRules, Violation, ViolationCode
from ai_ta.tutor.output_check.code_extract import extract_code, find_full_definition
from ai_ta.tutor.output_check.zh_variant import to_taiwan_terms, to_traditional

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S | re.I)
_THINK_OPEN_TO_END = re.compile(r"<think>.*\Z", re.S | re.I)
_THINK_CLOSE = re.compile(r"\A.*?</think>", re.S | re.I)
_CITATION = re.compile(r"\[([1-9]\d*(?:\s*[,，、]\s*[1-9]\d*)*)\]")  # 編號從 1 開始；「[0, 1] 的範圍」不是引用
_QUESTION = re.compile(r"[？?]")
_WS = re.compile(r"\s+")
_CLAUSE_SPLIT = re.compile(r"[，。；！？、,;!?\n：:（）()「」『』]")
_MARKUP = re.compile(r"[\s*_#>`~-]")
_NON_WORD = re.compile(r"[^0-9A-Za-z一-鿿]")
_LOOP = re.compile(r"(.{4,30}?)\1{3,}")
# 前面不能是英數字或小數點（YOLOv8.1、a.0.5 不算）；中文字緊接數字（「權重0.7」）要算
_NUM_TOKEN = re.compile(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)(?:\s*([%％]))?")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
# knowledge/curated 的文件用「可以反問學生：……」提示 TA 怎麼反問；模型會連標籤一起貼給學生
# 「**可以反問學生**：」整個標籤是粗體 → 連 ** 一起移除；「**可以反問學生：問句？**」→ 只移除標籤文字，保留粗體
# qwen2.5:1.5b 會改寫成「**可以反問這個問題**：」
_LABEL_WORDS = r"(?:(?:可以|可)?(?:反問|發問|問)(?:學生|這個問題|以下問題|下面的問題)|(?:建議|提醒)學生)"
_INTERNAL_LABEL = re.compile(
    rf"\*\*\s*{_LABEL_WORDS}\s*\*\*\s*[：:]\s*|{_LABEL_WORDS}\s*[：:]\s*")
# 只抓「對助教說話」的說法；規則條文的「在學學生」「學生身分」不算
_STUDENT = re.compile(
    r".{0,8}(?:(?:讓|請|給|問|反問|發問|告訴|引導|幫助|幫|帶|鼓勵|提醒|要求)學生|學生(?:自己|先))[^\n]{0,8}")
_QUOTED = re.compile(r"「[^」\n]*」|『[^』\n]*』|“[^”\n]*”|\"[^\"\n]*\"")
ECHO_MIN_RUN = 4
ECHO_CLOSING_RATIO = 0.8
# 逐題列出檢索到的常見問題（「### Q18. 可以在 EO 影像送 hotspot 嗎？」）：回覆變成在回答文件裡的題目，不是學生這一題
_FAQ_LINE = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*|[-*+][ \t]+|\d+[.)、][ \t]*)*(?:\*\*|__)?[ \t]*Q\d{1,3}[ \t]*[.．:：、]", re.M)
_SENTENCE_END = re.compile(r"(?<=[？?。！!])|\n")
# prompt 裡片段的標題列「[1] 〔文件名〕〔章節〕」被貼進回覆：留下引用編號，拿掉標題
_SOURCE_HEADER = re.compile(r"(\[\d+\])?[ \t]*〔[^〕\n]{1,80}〕(?:[ \t]*〔[^〕\n]{1,160}〕)?")
MIN_CLAUSE_CHARS = 4
MAX_CLAUSE_REPEATS = 2


def find_repetition(prose: str) -> str | None:
    """回傳重複的片段；沒有重複就回傳 None。

    兩種情況：同一個子句（4 字以上）出現 3 次以上；或去掉標點後，同一段字連續重複 4 次以上（沒有標點的迴圈）。
    """
    counts: Counter[str] = Counter()
    for clause in _CLAUSE_SPLIT.split(prose):
        key = _MARKUP.sub("", clause)
        if len(key) >= MIN_CLAUSE_CHARS:
            counts[key] += 1
    if counts:
        key, n = counts.most_common(1)[0]
        if n > MAX_CLAUSE_REPEATS:
            return key
    m = _LOOP.search(_NON_WORD.sub("", prose)[:3000])
    return m.group(1) if m else None


_ZH_DIGIT = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_ZH_UNIT = {"十": 10, "百": 100, "千": 1000, "萬": 10000}
# 中文數量只看含十／百／千／萬、後面接量詞的（「十個頂點」「二十張」）；「一個」「三點」太常見，「十分」不是數量，
# 「幾十個」「數百張」是約數，也不算
_ZH_COUNT = re.compile(
    r"(?<![幾數上好])([零一二兩三四五六七八九]*[十百千萬][零一二兩三四五六七八九十百千萬]*)"
    r"(?=個|張|次|頂點|點|框|筆|份|天|組|隊|類|行|字|名|位|輪|則|題)")


def zh_number(s: str) -> int | None:
    """「十」→ 10、「二十五」→ 25、「一百零五」→ 105、「三萬」→ 30000；不是中文數字就回傳 None。"""
    total = section = num = 0
    for ch in s:
        if ch in _ZH_DIGIT:
            num = _ZH_DIGIT[ch]
        elif ch in _ZH_UNIT:
            unit = _ZH_UNIT[ch]
            if unit == 10000:
                total += (section + num) * unit
                section = 0
            else:
                section += (num or 1) * unit
            num = 0
        else:
            return None
    return total + section + num


def _number_values(text: str) -> set[float]:
    """文字裡所有數字的值；百分比換成小數（70% → 0.7），讓「70%」和「0.7」視為同一個數。中文數量也換成數值。"""
    values = {round(float(m.group(1)) / (100 if m.group(2) else 1), 6) for m in _NUM_TOKEN.finditer(text)}
    values |= {float(v) for m in _ZH_COUNT.finditer(text) if (v := zh_number(m.group(1))) is not None}
    return values


def find_ungrounded_numbers(prose: str, grounding: str, *, integers: bool = False) -> list[str]:
    """回覆裡的小數與百分比（integers=True 時再加上兩位數以上的整數與中文數量），在 grounding 裡找不到同樣的值就列出。

    個位數（步驟、層級、「3 點」）太常見，不檢查；行內程式碼（`conf=0.25`）屬於程式碼示範，交給程式碼規則；
    引用編號 [12] 由 BAD_CITATION 處理；緊接英文字母的整數（1920x1080 的 1920、3D）視為名稱的一部分。
    """
    known = _number_values(grounding)
    body = _CITATION.sub(" ", _INLINE_CODE.sub(" ", prose))
    out: list[str] = []
    for m in _NUM_TOKEN.finditer(body):
        num, pct = m.group(1), m.group(2)
        if not pct and "." not in num:
            if not integers or len(num) < 2:
                continue
            nxt = body[m.end(1):m.end(1) + 1]
            if nxt.isascii() and (nxt.isalpha() or nxt == "_"):
                continue
        if round(float(num) / (100 if pct else 1), 6) not in known:
            out.append(m.group(0).strip())
    if integers:
        for m in _ZH_COUNT.finditer(body):
            v = zh_number(m.group(1))
            if v is not None and v >= 10 and float(v) not in known:
                out.append(m.group(1))
    return list(dict.fromkeys(out))


def meaningful_chars(text: str) -> int:
    return len(_NON_WORD.sub("", text))


def similar_to_previous(text: str, previous: tuple[str, ...], ratio: float) -> float | None:
    """和之前某一則回覆的相似度 ≥ ratio 就回傳相似度（只比對中英數字，忽略標點與排版）。"""
    a = _NON_WORD.sub("", text)
    best = 0.0
    for prev in previous:
        b = _NON_WORD.sub("", prev)
        if a and b:
            best = max(best, SequenceMatcher(None, a, b, autojunk=False).ratio())
    return round(best, 3) if best >= ratio else None


def copied_from_sources(text: str, sources: tuple[str, ...], min_run: int) -> tuple[int, int, float]:
    """回覆照抄來源的程度（只比對中英數字，忽略標點、排版與大小寫）。

    回傳 (照抄的字數, 最長的連續相同片段字數, 照抄字數佔回覆的比例)；只算長度 ≥ min_run 的相同片段，
    「依評分說明」「hotspot 只出現在 IR 影像」這類短的共同用語不算。
    """
    a = _NON_WORD.sub("", text).lower()
    if not a:
        return 0, 0, 0.0
    covered = [False] * len(a)
    longest = 0
    for src in sources:
        b = _NON_WORD.sub("", src).lower()
        if len(b) < min_run:
            continue
        for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
            if m.size >= min_run:
                longest = max(longest, m.size)
                covered[m.a:m.a + m.size] = [True] * m.size
    n = sum(covered)
    return n, longest, round(n / len(a), 3)


def echoed_closing(prose: str, student_text: str, ratio: float = ECHO_CLOSING_RATIO) -> float | None:
    """回覆最後一個問句和學生自己的某一句問題幾乎一樣（相似度 ≥ ratio）就回傳相似度。

    反問學生他自己的問題（問「TIoU 跟 IoU 差在哪？」卻以「TIoU 跟一般的 IoU 差在哪裡？」結尾）等於沒有引導。
    """
    questions = [s for s in _SENTENCE_END.split(prose) if _QUESTION.search(s)]
    if not questions:
        return None
    last = _NON_WORD.sub("", questions[-1]).lower()
    if len(last) < 8:
        return None
    best = 0.0
    for s in _SENTENCE_END.split(student_text):
        b = _NON_WORD.sub("", s).lower()
        if len(b) >= 8:
            best = max(best, SequenceMatcher(None, last, b, autojunk=False).ratio())
    return round(best, 3) if best >= ratio else None


def _strip_internal_labels(text: str) -> tuple[str, int]:
    """移除程式碼以外的「可以反問學生：」標籤，後面的問句保留。"""
    count = 0
    parts = re.split(r"(```.*?(?:```|\Z)|`[^`\n]*`)", text, flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i], n = _INTERNAL_LABEL.subn("", parts[i])
        parts[i], m = _SOURCE_HEADER.subn(lambda mm: mm.group(1) or "", parts[i])
        count += n + m
    return "".join(parts).strip(), count


def strip_think(text: str) -> tuple[str, bool]:
    out = _THINK_BLOCK.sub("", text)
    if re.search(r"</think>", out, re.I):
        out = _THINK_CLOSE.sub("", out)
    if re.search(r"<think>", out, re.I):
        out = _THINK_OPEN_TO_END.sub("", out)
    return out.strip(), out.strip() != text.strip()


def _fix_citations(text: str, n_sources: int) -> tuple[str, list[int]]:
    """移除不存在的引用編號。只處理程式碼以外的文字（程式碼裡的 a[0] 不是引用）。"""
    bad: list[int] = []
    parts = re.split(r"(```.*?(?:```|\Z)|`[^`\n]*`)", text, flags=re.S)
    for i in range(0, len(parts), 2):  # 偶數索引是程式碼以外的文字

        def repl(m: re.Match[str]) -> str:
            nums = [int(x) for x in re.split(r"\s*[,，、]\s*", m.group(1))]
            keep = [n for n in nums if 1 <= n <= n_sources]
            bad.extend(n for n in nums if not 1 <= n <= n_sources)
            return f"[{', '.join(map(str, keep))}]" if keep else ""

        parts[i] = _CITATION.sub(repl, parts[i])
    return "".join(parts), bad


def question_sentences(text: str) -> list[str]:
    """文字裡的問句（去掉標點與排版後至少 8 字）。"""
    parts = re.split(r"(?<=[？?])|[。！!\n]", text)
    return [p.strip() for p in parts if p and p.strip().endswith(("？", "?")) and meaningful_chars(p) >= 8]


def leaked_example_question(prose: str, example_questions: tuple[str, ...], ratio: float = 0.85) -> str | None:
    """回覆裡有一句問句和不相關示範的問句幾乎一樣，就回傳那一句。"""
    refs = [_NON_WORD.sub("", q) for q in example_questions]
    for q in question_sentences(prose):
        a = _NON_WORD.sub("", q)
        for b in refs:
            sm = SequenceMatcher(None, a, b, autojunk=False)
            # 整句幾乎一樣，或示範問句的大部分連續出現在比較長的句子裡（「如果差距不大，請問你打算從哪裡讀……」）
            if sm.ratio() >= ratio or sm.find_longest_match().size >= max(8, ratio * len(b)):
                return q
    return None


class RuleBasedChecker:
    name = "rule_based"

    def __init__(self, rules: CheckRules | None = None) -> None:
        self.rules = rules or CheckRules()

    def check(self, reply: str, tier: int, context: CheckContext) -> CheckResult:
        r = self.rules
        violations: list[Violation] = []

        text, leaked = strip_think(reply)
        if leaked:
            violations.append(Violation(ViolationCode.THINK_LEAK, "回覆含有推理標記 <think>，已自動移除", False))

        text, bad = _fix_citations(text, context.n_sources)
        if bad:
            violations.append(Violation(
                ViolationCode.BAD_CITATION, f"引用了不存在的來源編號 {sorted(set(bad))}，已移除", False,
                {"bad": sorted(set(bad)), "n_sources": context.n_sources},
            ))
        text = re.sub(r"[ \t]+\n", "\n", text).strip()

        if r.fix_simplified:
            text, n_simplified = to_traditional(text)
            if n_simplified:
                violations.append(Violation(
                    ViolationCode.SIMPLIFIED_CHARS, f"有 {n_simplified} 個簡體字，已轉成繁體", False,
                    {"count": n_simplified},
                ))
            text, n_terms = to_taiwan_terms(text)
            if n_terms:
                violations.append(Violation(
                    ViolationCode.SIMPLIFIED_CHARS, f"有 {n_terms} 個詞不是臺灣用語，已替換", False,
                    {"terms": n_terms},
                ))

        text, n_labels = _strip_internal_labels(text)
        if n_labels:
            violations.append(Violation(
                ViolationCode.INTERNAL_LABEL, "回覆含有給 TA 看的標籤（「可以反問學生：」或片段標題），已移除", False,
                {"count": n_labels},
            ))

        ex = extract_code(text)
        code_lines = ex.code_lines
        prose_chars = len(_WS.sub("", ex.prose))
        n_questions = len(_QUESTION.findall(ex.prose))
        definition = None
        if r.block_definitions:
            for b in ex.blocks:
                definition = find_full_definition(b.text, b.lang)
                if definition:
                    break

        if not text.strip():
            violations.append(Violation(ViolationCode.EMPTY_REPLY, "回覆是空的", True))
        if code_lines > r.max_code_lines:
            violations.append(Violation(
                ViolationCode.CODE_TOO_LONG, f"程式碼共 {code_lines} 行，超過上限 {r.max_code_lines} 行", True,
                {"code_lines": code_lines, "limit": r.max_code_lines},
            ))
        if definition:
            violations.append(Violation(
                ViolationCode.FULL_DEFINITION, f"含有完整的函式或類別定義（{definition}）", True, {"name": definition}
            ))
        tier_limit = r.tier_limit(tier)
        if code_lines > tier_limit and not (code_lines > r.max_code_lines and tier_limit == r.max_code_lines):
            msg = (f"Tier {tier} 不可以有程式碼，這次有 {code_lines} 行" if tier_limit == 0
                   else f"Tier {tier} 最多 {tier_limit} 行程式碼，這次有 {code_lines} 行")
            violations.append(Violation(
                ViolationCode.TIER_CODE_LIMIT, msg, True, {"code_lines": code_lines, "limit": tier_limit, "tier": tier}
            ))
        if prose_chars > r.max_reply_chars:
            violations.append(Violation(
                ViolationCode.TOO_LONG, f"文字有 {prose_chars} 字，超過 {r.max_reply_chars} 字", True,
                {"chars": prose_chars, "limit": r.max_reply_chars},
            ))
        repeated = find_repetition(ex.prose) if r.block_repetition else None
        if repeated:
            violations.append(Violation(
                ViolationCode.REPETITION, f"同一句話一直重複（「{repeated[:20]}」），請換個說法、只說一次", True,
                {"clause": repeated[:40]},
            ))
        if r.block_ungrounded_numbers and context.grounding_text is not None:
            numbers = find_ungrounded_numbers(ex.prose, context.grounding_text, integers=r.ungrounded_integers)
            if numbers:
                violations.append(Violation(
                    ViolationCode.UNGROUNDED_NUMBER,
                    f"數字 {'、'.join(numbers[:5])} 在文件、題目與對話裡都找不到；不要自己算或編數字，"
                    "改成指出要去哪份文件查，或請學生回報自己的數字",
                    True, {"numbers": numbers},
                ))
        # 有程式碼片段時程式碼本身就是內容（Tier 3），只檢查純文字回覆
        if r.min_reply_chars and text.strip() and code_lines == 0 and meaningful_chars(ex.prose) < r.min_reply_chars:
            violations.append(Violation(
                ViolationCode.TOO_SHORT,
                f"回覆太短、沒有實質內容（少於 {r.min_reply_chars} 字）；要回應學生的想法並給一個具體提示", True,
                {"chars": meaningful_chars(ex.prose), "limit": r.min_reply_chars},
            ))
        if r.block_same_as_before and context.previous_replies:
            sim = similar_to_previous(text, context.previous_replies, r.same_as_before_ratio)
            if sim is not None:
                violations.append(Violation(
                    ViolationCode.SAME_AS_BEFORE,
                    "和你上一輪說的話幾乎一樣；學生需要新的、更進一步的提示，不要重複之前的內容", True,
                    {"similarity": sim},
                ))
        copied = None
        if r.block_copied_context and context.source_texts and text.strip():
            n_copied, longest, ratio = copied_from_sources(ex.prose, context.source_texts, r.copy_min_run)
            copied = {"chars": n_copied, "longest": longest, "ratio": ratio}
            if (n_copied >= r.copy_min_total and ratio >= r.copy_max_ratio) or longest >= r.copy_max_run:
                violations.append(Violation(
                    ViolationCode.COPIED_CONTEXT,
                    f"回覆有 {ratio:.0%} 是照抄參考資料的原文；參考資料是給你看的，"
                    "請用自己的話、針對學生這一題給一個方向，並反問學生",
                    True, copied,
                ))
        faq_items = _FAQ_LINE.findall(ex.prose) if r.block_copied_context else []
        if faq_items and ViolationCode.COPIED_CONTEXT not in {v.code for v in violations}:
            violations.append(Violation(
                ViolationCode.COPIED_CONTEXT,
                "回覆在逐題列出參考資料裡的常見問題（Q18.……），不是回答學生這一題；"
                "請針對學生的問題給一個方向，並反問學生",
                True, {"faq_items": len(faq_items)},
            ))
        if r.block_echo and r.min_reply_chars and context.student_text.strip() and code_lines == 0:
            total = meaningful_chars(ex.prose)
            echoed, _, _ = copied_from_sources(ex.prose, (context.student_text,), ECHO_MIN_RUN)
            closing_sim = echoed_closing(ex.prose, context.student_text)
            if total >= r.min_reply_chars and total - echoed < r.min_reply_chars:
                violations.append(Violation(
                    ViolationCode.ECHO_QUESTION,
                    "回覆只是把學生的問題重複一次，沒有給任何提示；要針對問題給一個方向，再反問學生", True,
                    {"own_chars": total - echoed, "echoed": echoed},
                ))
            elif closing_sim is not None:
                violations.append(Violation(
                    ViolationCode.ECHO_QUESTION,
                    "最後反問的是學生自己原本的問題；請改成請學生回報觀察、或說明下一步打算怎麼做的問題", True,
                    {"closing_similarity": closing_sim},
                ))
        if r.block_meta_voice:
            # 引號裡的文字（引用規則或學生的話）不算
            hits = _STUDENT.findall(_QUOTED.sub("", ex.prose))
            if hits:
                violations.append(Violation(
                    ViolationCode.META_VOICE,
                    "回覆在用第三人稱談「學生」，像是在對助教說話；請直接用「你」對學生說話", True,
                    {"snippets": [h.strip() for h in hits[:3]]},
                ))
        if r.block_example_leak and context.example_questions:
            leaked_q = leaked_example_question(ex.prose, context.example_questions)
            if leaked_q:
                violations.append(Violation(
                    ViolationCode.EXAMPLE_LEAK,
                    "回覆照抄了示範對話裡的問句，和學生這一題無關；請針對這一題重新問一個問題", True,
                    {"question": leaked_q[:60]},
                ))
        if int(tier) == 1 and text.strip() and n_questions == 0:
            violations.append(Violation(ViolationCode.NO_PROMPTING, "Tier 1 回覆沒有反問學生", False))

        metrics = {
            "code_lines": code_lines,
            "code_blocks": len(ex.blocks),
            "inline_code": len(ex.inline),
            "prose_chars": prose_chars,
            "questions": n_questions,
            "citations": len(_CITATION.findall(ex.prose)),
            "definition": definition,
            "copied": copied,
        }
        passed = not any(v.blocking for v in violations)
        return CheckResult(passed=passed, text=text, violations=tuple(violations), metrics=metrics)
