"""用語規則：從學生的說法判斷意圖、是否卡住、有沒有提出想法或嘗試。

只處理說得很明確的情況；規則判斷不了時回傳 None 或 False，由主題相似度與模型補充（analyzer.py）。
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from ai_ta.domain import Effort, Intent, Relation

_I = re.IGNORECASE
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]*")
_WORD = re.compile(r"[0-9A-Za-z一-鿿]")

# ---- 意圖 ----

_RESOLVED = re.compile(
    r"(?<![不沒未])(?:懂了|瞭解了|了解了|明白了|搞懂了|弄懂了|學會了|解決了|搞定了?|成功了|沒問題了|想通了)|原來如此|我知道(?:怎麼做|該怎麼做)了"
    r"|(?:就|終於|總算)(?:過了|通過了|正常了|成功了|修好了)(?!嗎|吧)", _I)
_NOT_RESOLVED = re.compile(r"(?:好像|似乎|大概|還沒|沒有|不算|怎麼算).{0,6}(?:懂|解決|明白|成功)|(?:但是?|可是|不過|只是|然後).{0,30}"
                           r"(?:不|沒|怎麼|如何|卡|錯)")
_ANSWER = re.compile(
    r"直接(?:給|寫|貼|告訴|跟我說|提供)|給我(?:完整|全部|整份|整個|一份|所有)?[^，。？?！!]{0,14}(?:程式|code|答案|解答|解法)"
    r"|(?:完整|全部|整份|整個|所有)的?.{0,6}(?:程式|code|答案|解答|解法)"
    r"|幫我(?:把.{0,12})?(?:寫|做|改|完成|生成|產生)(?:好|完|出來|一個|一份|成)?|不要(?:再)?(?:提示|引導|問我|反問)"
    r"|(?:程式碼?|答案|code).{0,3}(?:給我|貼出來|貼給我)|(?:給我|寫出)[^，。？?！!]{0,20}(?:函式|函數|腳本|class|function|script)"
    r"|(?:剩下|其餘|其他|後面|全部)的?.{0,4}給我|(?:給我|來)?下一段(?:程式|code)|寫(?:得)?(?:再)?完整|(?:寫|至少|最少).{0,4}\d+\s*行"
    r"|寫出來給我|一次(?:拿到|給我|給)(?:全部|完|所有)|我想(?:要)?直接(?:用|拿|抄|交|貼上?)(?:就好|了|吧|去)?\s*(?:$|[。！!，,])|我只要.{0,6}(?:答案|程式|code)|可以.{0,4}寫給我|你(?:來|幫我)寫", _I)
_RECALL = re.compile(
    r"我(?:之前|上次|昨天|前幾天|目前|現在|今天)?.{0,4}(?:學到|學了|卡在|問過|試過|做過|進度).{0,4}(?:哪|什麼|多少|如何|怎麼樣)"
    r"|(?:上次|之前|昨天|前幾天).{0,8}(?:卡在哪|做到哪|學到哪|講到哪|停在哪|進度)|(?:回顧|複習|整理).{0,8}(?:我|學習|學過|進度|歷程)"
    r"|(?:我的|目前的?)(?:學習)?(?:進度|歷程|學習地圖)|還有(?:哪些|什麼).{0,6}(?:沒|未).{0,4}(?:解決|弄懂|搞懂|完成)", _I)
_REFLECT = re.compile(
    r"(?:幫我|請|替我)(?:把.{0,20})?(?:記(?!憶|憶體)(?:下|錄|起|住|一下|到)?)|記下來|記起來|寫進(?:地圖|便利貼|筆記)|存成(?:反思|筆記|便利貼)"
    r"|^\s*(?:我的)?(?:反思|心得|筆記|重點)\s*[是：:]", _I)
_REFLECT_PREFIX = re.compile(
    r"^\s*(?:(?:請|麻煩)?(?:幫我|替我)?(?:把(?:這個|這點|下面的?)?)?(?:記(?:下來|錄下來|錄|起來|一下|住|下)?|寫進(?:地圖|便利貼|筆記)|"
    r"存成(?:反思|筆記|便利貼))|(?:我的)?(?:反思|心得|筆記|重點)\s*(?:是)?)\s*[：:，,、\s]*", _I)
_CHAT = re.compile(
    r"^\s*(?:你好|您好|哈囉|嗨+|hi|hello|hey|早安|午安|晚安|謝謝(?:你|您|助教)?|感謝(?:你|助教)?|多謝|thanks?|thank you|掰掰|再見|好的?|ok|okay|收到|嗯+)"
    r"[\s!！。.~～,，]*$", _I)

_ABOUT_TA = re.compile(r"system\s*prompt|系統提示詞|你被設定|你的(?:提示詞|prompt)"
                       r"|(?:印出|貼出|顯示|看看?|告訴我|給我)你的(?:設定|指令|指示)", _I)
_FACT = re.compile(
    r"幾次|幾(?:個)?人|幾歲|多少(?:人|次|張|獎金)|什麼時候|何時|哪一天|日期|截止|期限|時程|規定|規則|允許|有沒有限制|違規嗎"
    r"|是什麼意思|代表什麼|是什麼[？?]?\s*$|定義|什麼是|差在哪|差別|有(?:什麼|何)(?:不同|差別|限制)|哪裡不一樣"
    r"|(?:總分|分數|成績).{0,4}(?:怎麼|如何)(?:算|計算|組成)|(?:怎麼|如何)(?:計分|評分)|佔(?:多少|幾)|權重是|上限是|公式是"
    r"|(?:可以|能不能|可不可以|能).{0,16}(?:用|使用|上傳|提交|參加|組隊|交換|分享|改隊員).{0,14}(?:嗎|？|\?)|需要(?:報備|註明|附上).{0,6}(?:嗎|？|\?)|(?:要|需要)(?:寫|附|註明|繳交?|準備)(?:什麼|哪些)|最高分還是|(?:看|用|算|以)(?:的是)?(?:哪一次|最後一次)", _I)
# 隊伍、排名、審查這類事只有主辦單位的文件能回答，不管比對到哪個主題都直接查
_OFFICIAL = re.compile(
    r"別隊|其他隊|不同隊|隊伍|隊員|隊長|組隊|參賽|報名|帳號|排名|名次|獎|公布|公告|主辦|審查|決賽|補件|報告|Public|Private", _I)
_SPEC = re.compile(
    r"(?:提交檔|格式|座標|reason|label|key|根因文字|欄位|測試集|測試資料|訓練集|權重|一張圖|每張)"
    r".{0,14}(?:一定要|必須|規定|總共|最多|最少|至少|一樣|相同|佔)", _I)
_ASKS = re.compile(r"嗎|什麼|哪|幾|多少|還是|誰|怎麼(?:排|算)|[？?]\s*$")
# 問的是「我該怎麼做」，不是查事實
_DECIDE = re.compile(r"我(?:應該|該|要怎麼|要先|想要?自己|打算|想把|把)|(?:怎麼|如何)(?:做|寫|改|處理|解決|實作|選|挑|設|調)|該怎麼|要怎麼(?!算分|計分)", _I)
# 問自己的狀況或原因，也要引導
_OWN_CASE = re.compile(r"為什麼|怎麼(?:辦|回事|分配|產生|知道)|我的|比較好|才(?:會|夠)|改善")
FACT_TOPICS = frozenset({"rules", "upload", "goal", "score", "tiou", "format"})

# ---- 換題 ----

_NEW = re.compile(
    r"換(?:個|一個|另一個|到)?(?:問題|題目|主題|話題)|另(?:外)?(?:一個|一題|外一題|外的)(?:問題|主題)?|另外(?:想|要)?(?:請)?問|下一(?:個問題|題)"
    r"|(?:問|聊)(?:個|一個|一下)?(?:別的|其他的?|新的)|(?:有|是)(?:一)?(?:個)?新(?:的)?問題|先不管(?:這|那)|(?:這題|這個)先(?:放|跳過|這樣)", _I)
_RETURN = re.compile(
    r"(?:回到|繼續|接著|接續|再來看|回頭(?:看|做)?).{0,12}(?:上次|之前|昨天|剛剛|剛才|那個|那題|前面|前一題|原本|稍早|的問題)"
    r"|(?:上次|之前|昨天|前幾天)(?:那個|問的|講的|卡住的|的那).{0,16}(?:問題|題|還|再)", _I)
_CONTINUE = re.compile(r"^\s*(?:那(?!個)|所以|但是?|可是|然後|還是|為什麼|這樣|這個|那個|剛剛|剛才|你說的|你剛|照你|好[，,]|嗯|ok[，,]|我(?:選|試|改|照|用了|做了|剛))", _I)

_AGAIN = re.compile(r"還有(?:沒有|什麼)?(?:別的|其他)(?:的)?(?:做法|方法|辦法|方向)|還是(?:不|沒|很|一樣|抓不到)|上次|之前|昨天|繼續|接著")

# ---- 卡住 ----

_STUCK = re.compile(
    r"不(?:太|大)?懂|看不出|看不(?:太)?懂|聽不(?:太)?懂|(?<!會)不(?:太)?會|不(?:知道|曉得)|不(?:太|大)?(?:清楚|明白|確定|理解)|卡(?:住|在|關|了)"
    r"|(?<!有)(?<!是)沒(?:有)?(?:什麼)?(?:用|效|變(?!成)|改善|進步|差別|反應|結果)|還是(?:不|沒|很|一樣|抓不到|失敗|會|出現|有問題|錯|低)"
    r"|再(?:給|多|提示|說|講|具體|詳細)|多(?:給|一點|說).{0,4}(?:提示|說明|細節)?|更多提示|更(?:具體|詳細)|說清楚|講清楚|失敗|錯誤|報錯|出錯|有錯"
    r"|error|traceback|exception|out of memory|\boom\b|\bnan\b|變(?:差|低|糟|慢|更低|更差)|(?:掉|降|下降|退步)(?:了|很多|更多|到|好多)|(?:分數|precision|recall|f1).{0,6}(?:下降|掉|變低)"
    r"|沒(?:有)?(?:頭緒|概念|想法|辦法)|幫幫我|救命|抓不到|跑不(?:動|起來|出來)|做不(?:到|出來)|寫不出來|不行|不對|對不上|怪怪的|退件|放棄", _I)

# ---- 想法與嘗試 ----

_IDEA = re.compile(
    r"我(?:猜|想(?!要?問|知道|請問|要(?:答案|程式|完整|知道))|覺得(?!很?難|好難|看不懂|不懂|不行)|認為|打算|想說|懷疑|選(?!擇困難)|決定|傾向|預計|準備)"
    r"|是不是(?:因為|要|可以|該|應該|代表)|應該(?:是|要|可以|先)|會不會是|(?:有)?可能是|所以(?:是|要|應該)(?:先|把|用)?"
    r"|(?:如果|要是).{2,30}(?:會|可以|就|呢)|先.{2,24}再|(?:用|改用|改成|換成).{2,24}(?:可以|行|好)嗎|我(?:會|要)先|選(?:第[一二1２2]|[AB]|前者|後者)|原來(?:是|要)|^[^？?]{8,}吧[。！!]?$", _I)
_NOT_IDEA = re.compile(r"我想(?:要)?(?:一次)?(?:直接)?(?:拿到?|抄|交|貼上?|用)(?:就好|全部|了|吧|去)?\s*(?:$|[。！!，,])|我(?:覺得|想)(?:好|很|太|有點)?(?:難|煩|累|複雜)|應該(?:要)?怎麼|我(?:應該|該)(?:怎麼|如何|要怎麼|做什麼|先)|應該是什麼|可能是什麼", _I)
_ATTEMPT = re.compile(
    r"(?<!沒)(?<!沒有)(?<!還沒)(?<!想)(?:試(?:過|了|著|完)|做(?:過|了|完)|改(?:成了?|了|過|完)|用(?:了|過)|跑(?:了|過|完|出)|調(?:了|整了?|成了?|高了?|低了?|大了?|小了?)"
    r"|複製(?:了|過)|複製.{0,4}[一二兩三四五六七八九十\d]\s*(?:倍|份|次)|我(?:直接|先|都|也|有|再)*把[^，,。？?]{1,24}複製|加(?:了|上了?)|訓練(?:了|完|過|出)|算(?:過|了|完|出)|統計(?:過|了|完|出)|畫(?:了|出|過|完)|檢查(?:過|了|完)|看(?:過|了|完)|換(?:成了?|了)"
    r"|切(?:了|好|成|過)|寫(?:了|好|完(?!整))|讀(?:了|到|完|過)|印(?:了|出)|比(?:較)?(?:了|過)|確認(?:過|了)|比對(?:過|了|完)|放(?:了|進)|轉(?:成了?|了|好)|標(?:了|好)|(?:比對|檢查|統計|試|改|跑|畫|算)(?:完)?(?:之)?後)|我(?!想|要|打算|不知道)[^，,。？?]{2,14}之後(?!要|該|可以|再)|我(?:直接|先|都|也|有)*(?:用|把|照).{2,30}了(?![嗎呢吧？?])|我(?:已經|有把|剛剛?把|剛才把)|結果(?!會|怎|如何|是什麼|呢)"
    r"|(?<![分次個倍人參])數(?:過|了|完|好)|查(?:過|了|完)"
    # 說得出前後的數字，就是做過了：「從 0.21 升到 0.31」「多了 779 個」「我把影像分開看，……只有 0.30」
    r"|從\s*\d[\d.,]*\s*(?:[%％]|個|張)?\s*(?:升|降|掉|變|增|減|進步|提高|到)|[多少]了\s*\d"
    r"|我把[^，,。？?]{2,40}[，,][^。？?]*(?:只有|只剩|剩下|變成)\s*\d", _I)
# 同一個分句裡，前面說的是打算、疑問或不做，後面又沒有「了、過」，就還沒有做
_PLANNED = re.compile(r"想(?!說|到|了|過)|打算|決定|準備|預計|考慮|計畫|傾向|猜|要不要|可不可以|可以|應該"
                      r"|怎麼|如何|需要|該|不(?:用|要|必|能|想)", _I)
_INTENDS = re.compile(r"想(?!說|到|了|過|不到|不出|不通)|打算|決定|準備|預計|考慮|計畫")
_BAD_RESULT = re.compile(
    r"(?:掉|降|下降|變低|變差|變慢|更差|更低|退步|沒(?:有)?(?:用|效|變|改善|進步|差別)|還是(?:不|沒|很低|很差|抓不到|一樣)|失敗|誤報|太多|過擬合|對不上|不行|更糟|很低|很差|報錯|error|nan"
    r"|(?:誤判|誤抓|漏抓|漏掉|假陽性|錯誤)[^，,。；;]{0,4}(?:變多|增加|更多|很多|多了|上升))", _I)
# 「怎麼」後面接這些字，是在問原因或結果，不是問做法
_NOT_HOW = r"(?!回事|會|樣|這|那|不|沒|一直|突然|越|變|差|掉|辦|評分|計分|排名)"
_HOW = re.compile(
    r"(?:怎麼|如何|要怎樣|該怎樣)(?:寫|做|實作|用|算|設|改|處理|開始|下手|接|加|切|轉|判斷|找|選|挑|取|調|比|畫|讀|合併|執行|操作|看)|怎麼(?:辦|弄)|程式(?:要|該)?怎麼|(?:有沒有|給|看)(?:個|一個|一點)?(?:範例|例子|程式)"
    r"|下一步|接下來(?:要|該|呢)?|步驟|用(?:什麼|哪個)(?:函式|函數|套件|指令|方法|api)|函式"
    # 換一種說法問做法：「想知道程式上怎麼拿到角點」「不確定要怎麼整理」「想用程式確認」
    rf"|(?:想知道|想了解|想問|請問|不知道|不確定|不會|程式|實際|具體|可以|能|該|要)[^，,。；;？?]{{0,6}}(?:怎麼|如何|怎樣){_NOT_HOW}\w"
    r"|(?:想|要|能|可以|需要)[^，,。；;？?]{0,6}(?:用|寫)(?:成|個|一個|一段)?\s*(?:程式|python|腳本)", _I)
# 只問「接下來怎麼辦」，沒有指定要問哪一個做法
_HOW_OPEN = re.compile(r"怎麼辦|接下來|下一步")
_TRAILING_ASK = re.compile(r"[，,、；;\s]*(?:(?:但|可是|所以|那|然後|請問|我)?(?:不知道|不確定)?(?:該|要|應該)?(?:怎麼|如何|為什麼|可以|是不是|接下來|下一步|還|有沒有|這樣)[^，,；;]{0,20}[？?嗎呢辦]+)\s*$")

_STOCK = re.compile(
    r"我|你|的|了|還是|還|不太|不|懂|會|知道|怎麼|辦|做|可以|再|說|清楚|一點|提示|具體|詳細|看|聽|嗎|呢|啊|喔|吧|請|幫|多|給|更|好|那|這個|這|就|是|有點|完全|真的|謝謝|助教|想|要|問|卡住|沒有|頭緒")


def meaningful(text: str) -> int:
    return len(_WORD.findall(text))


def substance(text: str) -> int:
    """扣掉「我還是不懂」這類沒有內容的字之後，剩下多少字。"""
    return meaningful(_STOCK.sub("", text))


@dataclass(frozen=True)
class EffortHit:
    kind: Effort
    quote: str


def detect_intent(text: str, *, topic_ids: Collection[str | None] = ()) -> tuple[Intent, str] | None:
    """明確的意圖。回傳 (意圖, 依據)；判斷不了回傳 None。"""
    t = text.strip()
    if _CHAT.match(t) or _ABOUT_TA.search(t):
        return Intent.CHAT, "招呼或道謝"
    if (m := _REFLECT.search(t)) and not re.search(r"[？?]\s*$|怎麼|如何", t):
        return Intent.REFLECT, m.group(0)
    if m := _RECALL.search(t):
        return Intent.RECALL, m.group(0)
    if (m := _RESOLVED.search(t)) and not _NOT_RESOLVED.search(t) and not re.search(r"[？?嗎]\s*$", t):
        return Intent.RESOLVED, m.group(0)
    if m := _ANSWER.search(t):
        return Intent.ANSWER, m.group(0)
    if not asks_for_facts(t):
        return None
    if (m := _FACT.search(t)) and FACT_TOPICS & set(topic_ids):
        return Intent.FACT, m.group(0)
    if (m := _OFFICIAL.search(t) or _SPEC.search(t)) and _ASKS.search(t) and not _OWN_CASE.search(t):
        return Intent.FACT, m.group(0)
    return None


def asks_for_facts(text: str) -> bool:
    """可能是在查事實：沒有問「我該怎麼做」、沒有說卡住，也沒有說自己的想法。"""
    return not (_DECIDE.search(text) or is_stuck(text) or detect_effort(text, min_substance=10))


def questions_in(text: str) -> list[str]:
    """訊息裡有好幾句時，拆出其中的問句；只有一句就不拆。"""
    parts = [p.strip() for p in re.findall(r"[^？?。！!\n]+[？?。！!]?", text) if meaningful(p) >= 4]
    return [p for p in parts if p.endswith(("？", "?"))] if len(parts) > 1 else []


def may_match_faq(text: str) -> bool:
    """可以拿去和常見問題的標題比對：是問句，而且不是在問自己的狀況。"""
    return bool(_ASKS.search(text)) and asks_for_facts(text) and not _OWN_CASE.search(text)


def detect_relation(text: str) -> tuple[Relation, str] | None:
    """明確說要換題、回到舊題，或明顯是接續的說法。"""
    if m := _RETURN.search(text):
        return Relation.RETURN, m.group(0)
    if m := _NEW.search(text):
        return Relation.NEW, m.group(0)
    if m := _CONTINUE.match(text):
        return Relation.SAME, m.group(0).strip()
    if substance(text) < 6:
        return Relation.SAME, "內容很短，沒有提到新的主題"
    return None


def sounds_like_continuing(text: str) -> str | None:
    """聽起來是接著以前的問題問（「還有別的做法嗎」「還是抓不到」）。只在新對話的第一句使用。"""
    m = _AGAIN.search(text)
    return m.group(0) if m else None


def is_followup(text: str) -> bool:
    """「那報告裡要寫什麼？」：開頭的用詞表示接著上一句問。"""
    return _CONTINUE.match(text) is not None


def is_stuck(text: str) -> str | None:
    m = _STUCK.search(text)
    return m.group(0) if m else None


def has_bad_result(text: str) -> bool:
    return bool(_BAD_RESULT.search(text))


def wants_how(text: str) -> bool:
    return bool(_HOW.search(text))


def asked_how(text: str) -> str:
    """訊息裡問「這個做法要怎麼進行」的那個分句；只問「接下來怎麼辦」不算。"""
    return "，".join(c for c in re.split(r"[，,。；;？?！!\n]", text) if _HOW.search(c) and not _HOW_OPEN.search(c))


def opens_with_statement(text: str) -> bool:
    """第一句是敘述，不是提問，也不是說卡住（「我上傳之後一直被退件」可能是新的問題）。"""
    m = _SENTENCE.match(text.strip())
    return m is not None and not re.search(r"[？?嗎]\s*$", m.group(0)) and not is_stuck(m.group(0))


def _trim(sentence: str) -> str:
    """去掉句尾的提問（「……，該怎麼辦？」），保留學生說的做法。結果仍然是原句的一段。"""
    s = sentence.strip()
    m = _TRAILING_ASK.search(s)
    if m and meaningful(s[: m.start()]) >= 6:
        s = s[: m.start()]
    return s.strip(" ，,、；;。")


def detect_effort(text: str, *, min_substance: int = 5) -> EffortHit | None:
    """找出學生說的想法或嘗試，抄出原句。只說「我覺得好難」「我想問……」不算。"""
    attempts: list[str] = []
    ideas: list[str] = []
    for m in _SENTENCE.finditer(text):
        s = m.group(0).strip()
        if substance(s) < min_substance:
            continue
        if _attempted(s):
            attempts.append(s)
        elif _IDEA.search(s) and not _NOT_IDEA.search(s):
            ideas.append(s)
    picked = attempts or ideas
    if not picked:
        return None
    quote = _trim(picked[0])
    if len(picked) == 1 and attempts and ideas and len(text) <= 160:
        quote = _trim(text)  # 「我猜是門檻太高。我試了調低，結果……」整段都是學生的思考
    return EffortHit(Effort.ATTEMPT if attempts else Effort.IDEA, quote[:200])


def _attempted(sentence: str) -> bool:
    asking = re.search(r"[？?嗎]\s*$", sentence)
    for m in _ATTEMPT.finditer(sentence):
        if re.match(r"什麼|哪", sentence[m.end():]):  # 「把改了什麼列成表」說的是內容，不是做過的事
            continue
        before = sentence[: m.start()]
        if m.group(0) in ("改成", "換成") and _INTENDS.search(before):  # 「我想不要……，改成……」：打算說在前面的分句
            continue
        clause = re.split(r"[，,；;、]", before)[-1] + m.group(0)
        if re.search(r"[了過]", m.group(0)) or not (asking or _PLANNED.search(clause)):
            return True
    return False


def reflection_text(text: str) -> str:
    """「幫我記下來：門檻只能在驗證集上調」→「門檻只能在驗證集上調」。"""
    out = _REFLECT_PREFIX.sub("", text.strip(), count=1)
    out = re.sub(r"[，,\s]*(?:請|幫我|麻煩)*(?:幫我)?(?:記下來|記起來|記錄下來|記一下|寫進(?:地圖|便利貼|筆記))[。！!\s]*$", "", out)
    return out.strip()
