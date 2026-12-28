// TanStack Query hooks：伺服器狀態集中在這裡，頁面只呼叫 hook。
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./client";
import type {
  AuditEvent,
  BenchQuestion,
  BenchReply,
  BenchRun,
  Dashboard,
  Health,
  KBChunk,
  KBDocuments,
  KBSearch,
  ModelList,
  Phase,
  ReflectionDetail,
  ReflectionList,
  ReindexJob,
  RuntimeSettings,
  Schemas,
  Session,
  SessionDetail,
  Thread,
  ThreadDetail,
  VerifyReport,
} from "./types";

export const qk = {
  health: (deep: boolean) => ["health", deep] as const,
  models: ["models"] as const,
  settings: ["settings"] as const,
  dashboard: ["dashboard"] as const,
  sessions: (archived: boolean) => ["sessions", archived] as const,
  session: (id: string) => ["session", id] as const,
  thread: (id: string, trace: boolean) => ["thread", id, trace] as const,
  kbDocs: ["kb", "documents"] as const,
  kbChunks: (docId: string) => ["kb", "chunks", docId] as const,
  kbChunk: (id: string) => ["kb", "chunk", id] as const,
  kbSearch: (q: string, phase: string, mode: string) => ["kb", "search", q, phase, mode] as const,
  reindex: ["kb", "reindex"] as const,
  benchQuestions: ["bench", "questions"] as const,
  benchRuns: ["bench", "runs"] as const,
  benchReplies: (qid: string) => ["bench", "replies", qid] as const,
  benchDims: ["bench", "dimensions"] as const,
  reflections: ["reflections"] as const,
  reflection: (phase: Phase) => ["reflection", phase] as const,
  verify: ["audit", "verify"] as const,
  events: (limit: number, types: string) => ["audit", "events", limit, types] as const,
};

// ---- 系統 ----

export const useHealth = (deep = false) =>
  useQuery({ queryKey: qk.health(deep), queryFn: () => api.get<Health>("/health", { deep }), retry: false });

export const useModels = () =>
  useQuery({ queryKey: qk.models, queryFn: () => api.get<ModelList>("/models") });

export const useSettings = () =>
  useQuery({ queryKey: qk.settings, queryFn: () => api.get<RuntimeSettings>("/settings") });

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (changes: Record<string, unknown>) =>
      api.put<{ changed: Record<string, [unknown, unknown]>; settings: RuntimeSettings }>("/settings", {
        changes,
      }),
    onSuccess: (data) => {
      qc.setQueryData(qk.settings, data.settings);
      void qc.invalidateQueries({ queryKey: ["health"] });
      void qc.invalidateQueries({ queryKey: ["audit"] });
    },
  });
}

export const useDashboard = () =>
  useQuery({ queryKey: qk.dashboard, queryFn: () => api.get<Dashboard>("/dashboard") });

// ---- 對話 ----

export const useSessions = (includeArchived: boolean) =>
  useQuery({
    queryKey: qk.sessions(includeArchived),
    queryFn: () => api.get<Session[]>("/sessions", { include_archived: includeArchived }),
  });

export const useSession = (id: string | null) =>
  useQuery({
    queryKey: qk.session(id ?? ""),
    queryFn: () => api.get<SessionDetail>(`/sessions/${id}`),
    enabled: !!id,
  });

export const useThread = (id: string | null, trace: boolean) =>
  useQuery({
    queryKey: qk.thread(id ?? "", trace),
    queryFn: () => api.get<ThreadDetail>(`/threads/${id}`, { trace }),
    enabled: !!id,
    placeholderData: keepPreviousData,
  });

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["CreateSession"]) => api.post<Session>("/sessions", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["sessions"] }),
  });
}

export function usePatchSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: Schemas["PatchSession"] & { id: string }) =>
      api.patch<Session>(`/sessions/${id}`, body),
    onSuccess: (s) => {
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      void qc.invalidateQueries({ queryKey: qk.session(s.id) });
    },
  });
}

export function useCloseThread() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: Schemas["CloseBody"] & { id: string }) =>
      api.post<Thread>(`/threads/${id}/close`, body),
    onSuccess: (th) => {
      void qc.invalidateQueries({ queryKey: qk.session(th.session_id) });
      void qc.invalidateQueries({ queryKey: ["thread", th.id] });
      void qc.invalidateQueries({ queryKey: qk.dashboard });
    },
  });
}

export function useFeedback() {
  return useMutation({
    mutationFn: ({ turnId, rating }: { turnId: string; rating: 1 | -1 }) =>
      api.post<{ ok: boolean }>(`/turns/${turnId}/feedback`, { rating }),
  });
}

// ---- 知識庫 ----

export const useKBDocuments = () =>
  useQuery({ queryKey: qk.kbDocs, queryFn: () => api.get<KBDocuments>("/kb/documents") });

export const useKBChunks = (docId: string | null) =>
  useQuery({
    queryKey: qk.kbChunks(docId ?? ""),
    queryFn: () => api.get<KBChunk[]>(`/kb/documents/${encodeURIComponent(docId ?? "")}/chunks`),
    enabled: !!docId,
  });

export const useKBChunk = (id: string | null) =>
  useQuery({
    queryKey: qk.kbChunk(id ?? ""),
    queryFn: () => api.get<KBChunk>(`/kb/chunks/${id}`),
    enabled: !!id,
  });

export const useKBSearch = (q: string, phase: string, mode: string) =>
  useQuery({
    queryKey: qk.kbSearch(q, phase, mode),
    queryFn: () => api.get<KBSearch>("/kb/search", { q, phase: phase || undefined, mode: mode || undefined }),
    enabled: q.trim().length > 0,
  });

export const useReindexJob = () =>
  useQuery({
    queryKey: qk.reindex,
    queryFn: () => api.get<ReindexJob>("/kb/reindex"),
    refetchInterval: (q) => (q.state.data?.state === "running" ? 800 : false),
  });

export function useStartReindex() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (full: boolean) => api.post<ReindexJob>("/kb/reindex", { full }),
    onSuccess: (job) => qc.setQueryData(qk.reindex, job),
  });
}

// ---- 基準測試 ----

export const useBenchDimensions = () =>
  useQuery({ queryKey: qk.benchDims, queryFn: () => api.get<Record<string, string>>("/bench/dimensions") });

export const useBenchQuestions = () =>
  useQuery({ queryKey: qk.benchQuestions, queryFn: () => api.get<BenchQuestion[]>("/bench/questions") });

export const useBenchRuns = () =>
  useQuery({
    queryKey: qk.benchRuns,
    queryFn: () => api.get<BenchRun[]>("/bench/runs"),
    refetchInterval: (q) => (q.state.data?.some((r) => r.job?.state === "running") ? 1500 : false),
  });

export const useBenchReplies = (questionId: string | null) =>
  useQuery({
    queryKey: qk.benchReplies(questionId ?? ""),
    queryFn: () => api.get<BenchReply[]>("/bench/replies", { question_id: questionId }),
    enabled: !!questionId,
  });

function useInvalidateBench() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["bench"] });
}

export function useSyncQuestions() {
  const inv = useInvalidateBench();
  return useMutation({
    mutationFn: () =>
      api.post<{ synced: number; changed: string[]; coverage: Record<string, number> }>(
        "/bench/questions/sync",
      ),
    onSuccess: inv,
  });
}

export function useCreateRun() {
  const inv = useInvalidateBench();
  return useMutation({
    mutationFn: async ({ label, questionIds }: { label: string; questionIds?: string[] }) => {
      const run = await api.post<BenchRun>("/bench/runs", { label });
      await api.post(`/bench/runs/${run.id}/execute`, { question_ids: questionIds ?? null });
      return run;
    },
    onSuccess: inv,
  });
}

export function useAddExternalReply() {
  const inv = useInvalidateBench();
  return useMutation({
    mutationFn: (body: Schemas["ExternalReplyBody"]) => api.post<BenchReply>("/bench/replies", body),
    onSuccess: inv,
  });
}

export function useSaveScore() {
  const inv = useInvalidateBench();
  return useMutation({
    mutationFn: (body: Schemas["ScoreBody"]) => api.put("/bench/scores", body),
    onSuccess: inv,
  });
}

// ---- 反思 ----

export const useReflections = () =>
  useQuery({ queryKey: qk.reflections, queryFn: () => api.get<ReflectionList>("/reflections") });

export const useReflection = (phase: Phase) =>
  useQuery({
    queryKey: qk.reflection(phase),
    queryFn: () => api.get<ReflectionDetail>(`/reflections/${phase}`),
  });

export function useSaveReflection(phase: Phase) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => api.put(`/reflections/${phase}`, { text }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.reflection(phase) });
      void qc.invalidateQueries({ queryKey: qk.reflections });
      void qc.invalidateQueries({ queryKey: qk.dashboard });
    },
  });
}

// ---- 稽核 ----

export const useVerify = () =>
  useQuery({ queryKey: qk.verify, queryFn: () => api.get<VerifyReport>("/audit/verify") });

export const useAuditEvents = (limit: number, types: string) =>
  useQuery({
    queryKey: qk.events(limit, types),
    queryFn: () => api.get<AuditEvent[]>("/audit/events", { limit, types: types || undefined }),
  });
