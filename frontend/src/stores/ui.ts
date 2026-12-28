// 只放 UI 狀態；伺服器資料一律交給 TanStack Query。
import { create } from "zustand";
import { persist } from "zustand/middleware";

interface UIState {
  /** 助教：最近一段對話、輸入框草稿、便利貼側欄 */
  chatId: string | null;
  chatDraft: string;
  notesOpen: boolean;
  setChat: (id: string | null) => void;
  setChatDraft: (v: string) => void;
  toggleNotes: () => void;

  /** 以下是舊版按鈕流程（/dev/classic）用的 */
  sessionId: string | null;
  threadId: string | null;
  traceEnabled: boolean;
  showArchived: boolean;
  /** 輸入框草稿：切到別的頁面或重新整理都不會不見，送出後才清空 */
  draftText: string;
  draftThinking: string;
  setSession: (id: string | null) => void;
  setThread: (id: string | null) => void;
  toggleTrace: () => void;
  toggleArchived: () => void;
  setDraftText: (v: string) => void;
  setDraftThinking: (v: string) => void;
  clearDraft: () => void;
}

export const useUI = create<UIState>()(
  persist(
    (set) => ({
      chatId: null,
      chatDraft: "",
      notesOpen: true,
      setChat: (id) => set({ chatId: id }),
      setChatDraft: (v) => set({ chatDraft: v }),
      toggleNotes: () => set((s) => ({ notesOpen: !s.notesOpen })),

      sessionId: null,
      threadId: null,
      traceEnabled: false,
      showArchived: false,
      draftText: "",
      draftThinking: "",
      setSession: (id) => set({ sessionId: id, threadId: null }),
      setThread: (id) => set({ threadId: id }),
      toggleTrace: () => set((s) => ({ traceEnabled: !s.traceEnabled })),
      toggleArchived: () => set((s) => ({ showArchived: !s.showArchived })),
      setDraftText: (v) => set({ draftText: v }),
      setDraftThinking: (v) => set({ draftThinking: v }),
      clearDraft: () => set({ draftText: "", draftThinking: "" }),
    }),
    { name: "ai-ta-ui" },
  ),
);
