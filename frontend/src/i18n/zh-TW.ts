// 介面字串集中管理。
import type { Phase, StatusPhase, Tier } from "@/api/types";

export const PHASES: Phase[] = ["task", "data", "modeling", "submission", "review"];

export const PHASE_LABEL: Record<Phase, string> = {
  task: "任務理解",
  data: "資料",
  modeling: "建模",
  submission: "提交",
  review: "檢討",
};

export const TIER_LABEL: Record<Tier, string> = { 1: "方向", 2: "具體提示", 3: "程式提示" };

/** 每一層「TA 會給你什麼」：顯示在層級進度條與第一次使用的說明 */
export const TIER_HINT: Record<Tier, string> = {
  1: "指出該往哪裡想、可以查哪份文件",
  2: "點出具體的步驟或要注意的地方",
  3: "教你可以用的函式、流程架構和關鍵幾行（10 行內），其餘自己完成",
};

/** 各階段的範例問題：點一下會填進「問題」欄，學生仍要自己寫想法 */
export const EXAMPLE_QUESTIONS: Record<Phase, string[]> = {
  task: ["這個比賽要我們預測什麼？評分指標怎麼算？", "官方給的資料和工具各有哪些？我該先看哪一份？"],
  data: ["訓練集裡 crack 的樣本很少，我該怎麼處理？", "標註檔的格式是什麼？要怎麼讀進來檢查？"],
  modeling: ["我該從哪個 baseline 開始？要先調哪些參數？", "驗證集的分數一直上不去，可以從哪裡找原因？"],
  submission: ["提交檔的格式要怎麼寫？", "上傳前要怎麼自己檢查提交檔有沒有寫錯？"],
  review: [
    "比賽結束後，要怎麼有系統地檢討自己的做法？",
    "我的 Public 和 Private 分數差很多，可能是什麼原因？",
  ],
};

export const STATUS_LABEL: Record<StatusPhase, string> = {
  queued: "排隊中（前一個生成還沒結束）",
  retrieving: "檢索文件中",
  generating: "生成中",
  checking: "檢查回覆中",
  rewriting: "回覆不符合規則，重新回答中",
};

export const SOURCE_LABEL: Record<string, string> = {
  ai_ta: "AI TA",
  gpt: "GPT",
  claude: "Claude",
  other: "其他",
};

export const t = {
  appName: "AI TA",
  appSubtitle: "AI CUP 2026 太陽能板瑕疵檢測與根因分析",
  nav: {
    chat: "對話",
    dashboard: "學習歷程",
    reflections: "反思",
    benchmark: "基準測試",
    knowledge: "知識庫",
    logs: "紀錄與匯出",
    settings: "設定與檢查",
    groupLearn: "學習",
    groupTools: "作業與工具",
  },
  /** 各頁標題下的一句說明 */
  pageDesc: {
    dashboard:
      "一眼看出每個階段做到哪裡：有沒有用 TA 提問、寫了反思、準備了基準題。未完成的項目可以直接點過去。",
    reflections:
      "每個階段寫一篇反思：用 TA 學到什麼、哪裡有幫助或沒幫助、下次會怎麼做。草稿會自動保留在這台電腦。",
    benchmark: "同一題一字不差地問 AI TA 與 GPT／Claude，再用四個面向評分並附上原文引文，最後產生比較報告。",
    knowledge: "TA 回答時會參考的官方文件。可以在這裡測試某個問題會找到哪些段落。",
    logs: "所有對話都會留下不能修改的紀錄。這裡可以驗證紀錄完整，並匯出給助教。",
    settings: "TA 跑不起來時先看這裡：每個失敗項目都附上修正指令。也可以調整模型與檢索設定。",
  },
  chat: {
    question: "問題",
    questionPlaceholder: "例如：訓練集裡 crack 的樣本很少，我該怎麼處理？",
    followupPlaceholder: "追問，或貼上執行結果與錯誤訊息……",
    thinking: "我的想法／已嘗試",
    thinkingPlaceholder: "我猜是類別不平衡，因為……；我已經試過……",
    thinkingHelp: "寫下你的猜測或已經試過的方法，沒把握也沒關係；TA 會從這裡接著引導你。",
    thinkingRequired: "先寫下你的想法，TA 才會給提示",
    required: "必填",
    send: "送出",
    sendHintPrefix: "按",
    sendHintSuffix: "送出",
    phaseLabel: "階段",
    tierLabel: "提示層級",
    welcomeTitle: "開始向 AI TA 提問",
    welcomeBody:
      "AI TA 不會直接給答案，而是一步一步引導你自己想出來。每個問題都從「方向」開始，需要時再按「更多提示」。",
    welcomeStart: "開始提問",
    howTitle: "怎麼問最有效",
    howSteps: [
      "選好目前的階段（右上角），寫下你的問題",
      "寫下你的想法或已經試過的方法",
      "看完提示先自己試；卡住再按「更多提示」",
    ],
    examplesTitle: "不知道怎麼問？試試這些",
    examplesHint: "點一下會填進「問題」欄",
    sidebarToggle: "工作階段列表",
    feedbackAsk: "這個回覆有幫助嗎？",
    feedbackThanks: "謝謝，已記錄",
    waitNote: "回覆要先通過輸出檢查才會顯示；本機模型可能要等幾十秒。",
    moreHints: "更多提示",
    moreHintsMax: "已是最詳細的層級：先執行看看，把結果或錯誤訊息貼上來",
    newQuestion: "新問題",
    solved: "我解決了",
    giveUp: "先放下",
    rewritten: "已重新回答",
    fallback: "保底回覆",
    gated: "請先寫想法",
    gatedIntegrity: "競賽規則",
    lowConfidence: "文件裡沒有找到很相關的內容，這次的回答主要靠一般知識",
    sources: "參考來源",
    newSession: "新的工作階段",
    sessions: "工作階段",
    archived: "已封存",
    archive: "封存",
    unarchive: "取消封存",
    noSession: "還沒有工作階段。按「新的工作階段」開始。",
    pickSession: "也可以從左邊的列表回到之前的工作階段。",
    emptyThread: "寫下問題和你的想法，TA 會從「方向」開始引導。",
    threadClosed: "這個問題串已結束。開一個新問題繼續。",
    trace: "開發者追蹤",
    feedbackUp: "有幫助",
    feedbackDown: "沒幫助",
  },
  common: {
    loading: "載入中……",
    retry: "重試",
    save: "儲存",
    cancel: "取消",
    copy: "複製",
    copied: "已複製",
    close: "關閉",
    none: "（無）",
  },
};
