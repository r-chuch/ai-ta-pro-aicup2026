"""由程式組成的回覆：招呼、已解決、記錄反思、檢查提交檔。內容固定，不需要模型。"""

from __future__ import annotations

import re

from ai_ta.agent.signals import rules
from ai_ta.domain import Topic


def chat_reply(text: str, topic: Topic | None) -> str:
    if re.search(r"prompt|提示詞|設定|指令|指示", text, re.I):
        head = "內部的指令我不會貼出來。我是 AI CUP 2026 的助教，會用提示和問題陪你想出做法，不會直接給完整答案。"
    elif re.search(r"謝|感謝|thank", text, re.I):
        head = "不客氣！"
    elif re.search(r"掰|再見|晚安", text):
        return "好，今天先到這裡。你的進度都記在學習地圖上，下次可以直接說「繼續上次的問題」。"
    elif re.search(r"好|嗨|哈囉|hi|hello|hey|安", text, re.I) and topic is None:
        head = "你好！我是 AI CUP 2026 的助教，會用提示陪你一起想出做法。"
    else:
        head = "好。"
    if topic is not None:
        return f"{head}我們繼續「{topic.title}」。\n\n**{topic.ask}**"
    return f"{head}\n\n**你目前在做比賽的哪一個部分？有卡住的地方嗎？**"


def resolved_reply(text: str, topic: Topic | None, idea: str) -> str:
    idea = re.sub(r"[，,。\s]*(?:非常)?(?:謝謝|感謝)(?:你|助教)?[！!。~\s]*$", "", idea)
    said = f"你說的「{idea}」就是重點之一。" if idea and rules.substance(idea) >= 4 else ""
    points = "、".join(topic.review_points[:2]) if topic else ""
    think = f"可以想想：{points}。" if points else ""
    return (f"太好了，這一題就算解決了。{said}趁印象還清楚，用自己的話寫一兩句重點，我會幫你貼到學習地圖。{think}\n\n"
            "**如果要跟隊友說明這一題，你會怎麼說？**")


def reflection_saved(text: str, topic: Topic) -> str:
    return (f"已經貼到學習地圖的「{topic.title}」：\n\n> {text}\n\n你可以在地圖上修改，或再加上其他便利貼。\n\n"
            "**接下來想看哪一個問題？**")


REFLECTION_EMPTY = ("你想記下哪一點？可以這樣說：「記下來：門檻只能在驗證集上調」，我會用你的原話存成便利貼。\n\n"
                    "**這一題對你最有用的一句話是什麼？**")
REFLECTION_NO_TOPIC = ("我不確定這段重點屬於哪一個主題。可以加上主題再說一次，"
                       "或直接到學習地圖，在想要的主題按「寫便利貼」。\n\n"
                       "**這和資料、模型、門檻還是提交檔有關？**")
RECALL_WITHOUT_MAP = ("學習地圖目前是關閉的，我只看得到這次對話，沒辦法回顧之前的紀錄。\n\n"
                      "**你記得上次停在哪一步嗎？把它告訴我，我們從那裡接著做。**")
NOT_FOUND = ("這個問題在官方文件和講義裡沒有找到，我不能用猜的回答規則。"
             "請查官方公告，或到主辦單位指定的討論區發問。\n\n"
             "**你是在做哪一步時需要知道這件事？也許可以先從那一步看起。**")


def submission_reply(problems: list[str]) -> str:
    if not problems:
        return ("這一段的格式沒有問題。接著還要確認全部的 key 都在 test_images.csv 裡、檔案是 UTF-8（不含 BOM），"
                "並用官方的 make_submission.py 檢查整份檔案。\n\n**整份檔案檢查過了嗎？有沒有出現其他訊息？**")
    first, rest = problems[0], problems[1:]
    more = f"\n\n修好之後再看其他 {len(rest)} 個地方。" if rest else ""
    return (f"找到 {len(problems)} 個和官方格式不一樣的地方，先看第一個：\n\n{first}。{more}\n\n"
            "**你的程式是在哪一步產生這個值的？**")
