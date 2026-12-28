// 新版助教頁面的介面字串。
import type { HistoryStatus, Intent, NoteType, TopicStatus } from "@/api/agent";
import type { StatusPhase, Tier } from "@/api/types";

export const NOTE_LABEL: Record<NoteType, string> = {
  question: "疑惑",
  idea: "想法",
  attempt: "嘗試",
  hint: "提示",
  reflection: "反思",
};

/** 新增便利貼時，每一種的寫法提示 */
export const NOTE_PLACEHOLDER: Record<Exclude<NoteType, "hint">, string> = {
  question: "哪裡還不懂？例如：為什麼門檻要每個類別分開找？",
  idea: "你猜原因是什麼，或打算怎麼做？",
  attempt: "做了什麼、結果如何？例如：把門檻降到 0.2，recall 變高但誤報變多",
  reflection: "用自己的話寫下重點，之後回來看也看得懂",
};

export const STUDENT_NOTE_TYPES = ["question", "idea", "attempt", "reflection"] as const;

export const TOPIC_STATUS_LABEL: Record<TopicStatus, string> = {
  not_started: "未開始",
  exploring: "探索中",
  needs_help: "需要協助",
  resolved: "已解決",
  reflected: "已反思",
};

export const HISTORY_STATUS_LABEL: Record<HistoryStatus, string> = {
  open: "還沒解決",
  needs_help: "需要協助",
  resolved: "已解決",
  resumed: "已在別處接續",
};

export const HINT_TIER_LABEL: Record<Tier, string> = { 1: "方向", 2: "具體提示", 3: "簡短範例" };

/** 不屬於引導的回覆：顯示種類，不顯示層級 */
export const INTENT_LABEL: Partial<Record<Intent, string>> = {
  fact: "查文件",
  violation: "競賽規則",
  recall: "學習歷程",
  reflect: "記下反思",
  resolved: "這一題解決了",
};

export const AGENT_STATUS: Record<StatusPhase, string> = {
  queued: "排隊中，前一則還沒處理完",
  retrieving: "查找文件和你的學習地圖",
  generating: "寫回覆",
  checking: "檢查有沒有給太多答案",
  rewriting: "沒通過檢查，重新寫",
};

export const STARTERS = [
  "訓練集裡 crack 的樣本很少，該怎麼處理？",
  "總分是怎麼算的？我應該先加強哪一部分？",
  "標註檔要怎麼轉成 YOLO 的格式？",
  "本機分數和排行榜差很多，要從哪裡查起？",
];
