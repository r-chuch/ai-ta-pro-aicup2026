// 新版助教（對話、歷史、學習地圖、模型切換）的型別與查詢。
// 對應 backend/src/ai_ta/api/routers/agent.py、learning.py、system.py。
import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api } from "./client";
import type { ErrorEvent, MessageEvent, Phase, RetrievedRef, SourcesEvent, StatusEvent, Tier } from "./types";

// ---- 學習地圖 ----

export type NoteType = "question" | "idea" | "attempt" | "hint" | "reflection";
export type TopicStatus = "not_started" | "exploring" | "needs_help" | "resolved" | "reflected";

export interface Note {
  id: string;
  topic_id: string;
  type: NoteType;
  text: string;
  source: "auto" | "student";
  created_at: string;
  updated_at: string;
  tier: Tier | null;
  session_id: string | null;
  thread_id: string | null;
  turn_id: string | null;
  x: number | null;
  y: number | null;
  hidden: boolean;
  edited: boolean;
}

export interface TopicProgress {
  status: TopicStatus;
  status_label: string;
  counts: Record<NoteType, number>;
  max_tier: number;
  open_threads: number;
  last_at: string | null;
}

export interface MapTopic extends TopicProgress {
  id: string;
  title: string;
  phase: Phase;
  order: number;
  neighbors: string[];
}

export interface MapOverview {
  phases: { id: Phase; label: string }[];
  topics: MapTopic[];
  related: { from: string; to: string; count: number }[];
  statuses: { id: TopicStatus; label: string }[];
  recent_topic: string | null;
}

export interface NoteLink {
  from: string;
  to: string;
  type: "next" | "related";
}

export interface TopicDetail extends TopicProgress {
  id: string;
  title: string;
  phase: Phase;
  phase_label: string;
  look_at: string;
  ask: string;
  neighbors: { id: string; title: string }[];
  notes: Note[];
  links: NoteLink[];
  related: { note_id: string; other: Note; other_topic: string }[];
}

export interface ReviewResult {
  note: Note;
  covered: string[];
  missing: string[];
  ask: string;
}

// ---- 對話 ----

export type Intent = "help" | "fact" | "answer" | "resolved" | "reflect" | "recall" | "chat" | "violation";

/** 這一輪的判讀結果：為什麼是這個層級、屬於哪個主題。 */
export interface TurnSignals {
  intent: Intent;
  relation: "new" | "same" | "return";
  rule: string;
  reason: string;
  tier_before: Tier;
  tier_after: Tier;
  topic_id: string | null;
  topic_title: string | null;
  why: string[];
}

export interface AgentTurn {
  id: string;
  thread_id: string;
  user_text: string;
  assistant_text: string;
  tier: Tier;
  created_at: string;
  latency_ms: number;
  model: string;
  rewritten: boolean;
  fallback: boolean;
  corrected: boolean;
  sources: RetrievedRef[];
  notes: Note[];
  signals: TurnSignals | null;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  topic_id: string | null;
  turns: AgentTurn[];
}

export type HistoryStatus = "open" | "needs_help" | "resolved" | "resumed";

export interface HistoryRow {
  thread_id: string;
  session_id: string;
  session_title: string;
  title: string;
  kind: "guide" | "fact";
  phase: Phase;
  phase_label: string;
  topic_id: string | null;
  topic_title: string | null;
  status: HistoryStatus;
  tier: Tier;
  turn_count: number;
  last_at: string;
  snippet: string;
}

export interface HistoryFilter {
  q?: string;
  phase?: string;
  topic?: string;
  status?: string;
}

// ---- SSE（POST /chat/messages、/turns/{id}/as-new-question）----

export interface ThreadEvent {
  session_id: string;
  session_title: string;
  thread_id: string;
  opened: boolean;
  title: string;
  topic: string | null;
}

export interface SignalsEvent {
  intent: Intent;
  relation: TurnSignals["relation"];
  rule: string;
  reason: string;
  tier_from: Tier;
  tier_to: Tier;
  topic: string | null;
  topic_title: string | null;
  why: string[];
}

export interface NotesEvent {
  notes: Note[];
  topic: string | null;
}

export type AgentEvent =
  | { event: "thread"; data: ThreadEvent }
  | { event: "signals"; data: SignalsEvent }
  | { event: "status"; data: StatusEvent }
  | { event: "sources"; data: SourcesEvent }
  | { event: "message"; data: MessageEvent }
  | { event: "notes"; data: NotesEvent }
  | { event: "trace"; data: unknown }
  | { event: "done"; data: { turn_id: string; session_id: string } }
  | { event: "error"; data: ErrorEvent };

// ---- 模型 ----

export interface ModelProfile {
  name: string;
  label: string;
  provider: string;
  model: string;
  supports_tools: boolean;
  remote: boolean;
}

export interface ModelRoles {
  profiles: ModelProfile[];
  roles: { role: "tutor" | "analyzer" | "judge"; label: string; profile: string; model: string }[];
}

// ---- 查詢 ----

export const ak = {
  conversation: (id: string) => ["agent", "conversation", id] as const,
  history: (f: HistoryFilter) => ["agent", "history", f] as const,
  map: ["agent", "map"] as const,
  topic: (id: string) => ["agent", "topic", id] as const,
  roles: ["agent", "roles"] as const,
};

/** 對話或便利貼有變動時：對話、歷史和地圖都可能跟著變。 */
export function invalidateAgent(qc: QueryClient): Promise<void> {
  return qc.invalidateQueries({ queryKey: ["agent"], predicate: (q) => q.queryKey[1] !== "roles" });
}

export const useConversation = (id: string | undefined) =>
  useQuery({
    queryKey: ak.conversation(id ?? ""),
    queryFn: () => api.get<Conversation>(`/chat/sessions/${id}`),
    enabled: !!id,
  });

export const useHistory = (f: HistoryFilter = {}) =>
  useQuery({
    queryKey: ak.history(f),
    queryFn: () => api.get<HistoryRow[]>("/history", { ...f }),
    placeholderData: keepPreviousData,
  });

export const useMap = () => useQuery({ queryKey: ak.map, queryFn: () => api.get<MapOverview>("/map") });

export const useTopic = (id: string | null | undefined) =>
  useQuery({
    queryKey: ak.topic(id ?? ""),
    queryFn: () => api.get<TopicDetail>(`/map/topics/${id}`),
    enabled: !!id,
  });

export function useAddNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { topic_id: string; type: NoteType; text: string; x?: number; y?: number }) =>
      api.post<Note>("/map/notes", body),
    onSuccess: () => invalidateAgent(qc),
  });
}

export function useUpdateNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      ...changes
    }: { id: string } & Partial<Pick<Note, "text" | "type" | "topic_id" | "x" | "y" | "hidden">>) =>
      api.patch<Note>(`/map/notes/${id}`, changes),
    onSuccess: () => invalidateAgent(qc),
  });
}

export function useReview(topicId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => api.post<ReviewResult>(`/map/topics/${topicId}/review`, { text }),
    onSuccess: () => invalidateAgent(qc),
  });
}

export const useModelRoles = () =>
  useQuery({ queryKey: ak.roles, queryFn: () => api.get<ModelRoles>("/models/roles") });

export function useSwitchModel() {
  const qc = useQueryClient();
  return useMutation({
    /** 寫回覆、判讀和檢查一起換；要分開設定時用 configs/models.yaml */
    mutationFn: (profile: string) =>
      api.put<ModelRoles>("/models/roles", { roles: { tutor: profile, analyzer: profile, judge: profile } }),
    onSuccess: (data) => {
      qc.setQueryData(ak.roles, data);
      void qc.invalidateQueries({ queryKey: ["health"] });
      void qc.invalidateQueries({ queryKey: ["settings"] });
    },
  });
}
