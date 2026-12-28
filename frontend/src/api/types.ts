// 回應型別：後端大多回傳 dict，OpenAPI 只有請求內容的型別，所以回應在這裡手寫，對應 backend/src/ai_ta/api/routers/_serialize.py。
// 請求內容一律用 schema.d.ts（npm run gen:api 由 OpenAPI 產生）。
import type { components } from "./schema";

export type Schemas = components["schemas"];
export type Phase = Schemas["Phase"];
export type Tier = 1 | 2 | 3;
export type TurnKind = "ask" | "followup" | "more_hints";
export type ThreadStatus = "open" | "resolved" | "abandoned";

export interface Session {
  id: string;
  user_id: string;
  title: string;
  current_phase: Phase;
  created_at: string;
  archived: boolean;
}

export interface Thread {
  id: string;
  session_id: string;
  phase: Phase;
  title: string;
  opened_at: string;
  status: ThreadStatus;
  current_tier: Tier;
  closed_at: string | null;
  turn_count?: number;
  max_tier?: number;
}

export interface SessionDetail extends Session {
  threads: Thread[];
}

export interface RetrievedRef {
  chunk_id: string;
  score: number;
  rank: number;
  doc_title: string;
  section_path: string;
}

export interface Attempt {
  seq: number;
  draft: string;
  passed: boolean;
  violations: string[];
  temperature: number;
  latency_ms: number;
  finish_reason: string;
  aborted_early: boolean;
}

export type GateKind = "thinking" | "integrity";

export interface Turn {
  id: string;
  thread_id: string;
  session_id: string;
  seq: number;
  kind: TurnKind;
  phase: Phase;
  tier: Tier;
  user_text: string;
  user_thinking: string | null;
  assistant_text: string;
  check_passed: boolean;
  attempt_count: number;
  rewritten: boolean;
  gated: boolean;
  /** 哪個閘門直接回覆：thinking＝請先寫想法、integrity＝違反競賽規則 */
  gate: GateKind | null;
  prompt_version: string;
  model: string;
  latency_ms: number;
  created_at: string;
  retrieved: RetrievedRef[];
  fallback_used: boolean;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  attempts?: Attempt[];
  params?: Record<string, unknown>;
}

export interface ThreadDetail extends Thread {
  turns: Turn[];
}

// ---- SSE ----

export interface SourceCard {
  n: number;
  chunk_id: string;
  doc_id: string;
  doc_title: string;
  section_path: string;
  doc_type: string[];
  score: number;
  preview: string;
  text: string;
  signals: Record<string, number>;
}

export interface SourcesEvent {
  chunks: SourceCard[];
  confidence: number;
  low_confidence: boolean;
  mode: string;
}

export type StatusPhase = "queued" | "retrieving" | "generating" | "checking" | "rewriting";

export interface StatusEvent {
  phase: StatusPhase;
  attempt?: number;
}

export interface CheckSummary {
  passed: boolean;
  attempts: number;
  rewritten: boolean;
  fallback: boolean;
}

export interface MessageEvent {
  turn_id: string;
  seq: number;
  text: string;
  tier: Tier;
  phase: Phase;
  kind: TurnKind;
  gated: boolean;
  gate?: GateKind | null;
  check: CheckSummary;
  thread: { id: string; current_tier: Tier; status: ThreadStatus };
}

export interface Violation {
  code: string;
  message: string;
  blocking: boolean;
  detail: Record<string, unknown>;
}

export interface TraceAttempt {
  seq: number | "fallback" | "closing";
  draft?: string;
  text?: string;
  mode?: string;
  temperature?: number;
  latency_ms?: number;
  aborted_early?: boolean;
  passed: boolean;
  violations: Violation[];
  metrics: Record<string, unknown>;
}

export interface TraceTurn {
  tier?: { from: number; to: number; reason: string; policy: string };
  query?: string;
  prompt?: {
    version: string;
    examples: string[];
    token_estimate: number;
    blocks: Record<string, number>;
    trims: string[];
    messages: { role: string; content: string }[];
  };
  [key: string]: unknown;
}

export interface TraceEvent {
  attempt?: TraceAttempt;
  turn?: TraceTurn;
}

export interface ErrorEvent {
  code: string;
  message: string;
  hint: string;
}

export type SSEEvent =
  | { event: "thread"; data: Thread }
  | { event: "status"; data: StatusEvent }
  | { event: "sources"; data: SourcesEvent }
  | { event: "trace"; data: TraceEvent }
  | { event: "message"; data: MessageEvent }
  | { event: "done"; data: { turn_id: string } }
  | { event: "error"; data: ErrorEvent };

// ---- 系統 ----

export interface HealthCheck {
  name: string;
  label: string;
  ok: boolean;
  detail: string;
  fix: string;
}

export interface Health {
  ok: boolean;
  env: string;
  checks: HealthCheck[];
}

export interface ModelList {
  current: string;
  provider: string;
  models: { name: string; size_bytes: number | null; family: string | null; parameter_size: string | null }[];
}

export type RuntimeSettings = Record<string, string | number | boolean | string[]> & {
  prompt_versions: string[];
};

// ---- 知識庫 ----

export interface KBDocument {
  doc_id: string;
  title: string;
  path: string;
  sha256: string;
  doc_type: string[];
  phases: string[];
  loader: string;
  indexed_at: string;
  n_chunks: number;
}

export interface KBDocuments {
  built_at: string | null;
  embedding_model: string | null;
  chunk_params: Record<string, number>;
  n_chunks: number;
  n_vectors: number;
  retrieval_mode: string;
  documents: KBDocument[];
}

export interface KBChunk {
  id: string;
  doc_id: string;
  doc_title: string;
  doc_type: string[];
  phases: string[];
  section_path: string;
  ord: number;
  text: string;
  source_path: string;
}

export interface KBSearch {
  query: string;
  phase: Phase | null;
  mode: string;
  confidence: number;
  low_confidence: boolean;
  timings_ms: Record<string, number>;
  chunks: SourceCard[];
}

export interface IngestReport {
  added: string[];
  updated: string[];
  removed: string[];
  unchanged: string[];
  n_docs: number;
  n_chunks: number;
  n_embedded: number;
  full_rebuild: boolean;
  elapsed_s: number;
}

export interface ReindexJob {
  state: "idle" | "running" | "done" | "error";
  full: boolean;
  messages: string[];
  report: IngestReport | null;
  error: string | null;
}

// ---- 基準測試 ----

export type ReplySource = "ai_ta" | "gpt" | "claude" | "other";

export interface BenchQuestion {
  id: string;
  phase: Phase;
  text: string;
  text_hash: string;
  thinking: string;
  key_points: string[];
  replies: Record<ReplySource, number>;
  scored: number;
  stale_replies: number;
}

export interface BenchJob {
  state: "idle" | "running" | "done" | "error";
  replies: number;
  error: string | null;
}

export interface BenchRun {
  id: string;
  label: string;
  config_snapshot: Record<string, unknown>;
  created_at: string;
  job?: BenchJob;
}

export interface BenchScore {
  id: string;
  reply_id: string;
  dimension: string;
  score: number;
  evidence_quote: string;
  evidence_turn_id: string | null;
  note: string;
  weakness_tags: string[];
  updated_at: string;
}

export interface BenchReply {
  id: string;
  run_id: string | null;
  question_id: string;
  question_text_hash: string;
  source: ReplySource;
  model_label: string;
  tier: number | null;
  text: string;
  text_hash: string;
  origin: "auto" | "paste" | "import";
  captured_at: string;
  turn_id: string | null;
  metrics: Record<string, unknown>;
  scores: Record<string, BenchScore>;
}

// ---- 反思與儀表板 ----

export interface Reflection {
  id: string;
  phase: Phase;
  version: number;
  text: string;
  cjk_chars: number;
  en_words: number;
  linked_turn_ids: string[];
  created_at: string;
  in_range?: boolean;
}

export interface ReflectionStatus {
  phase: Phase;
  version: number;
  cjk_chars: number;
  en_words: number;
  in_range: boolean;
  min_words: number;
  max_words: number;
}

export interface ReflectionList {
  min_words: number;
  max_words: number;
  phases: (ReflectionStatus | null)[];
}

export interface ReflectionDetail {
  phase: Phase;
  latest: Reflection | null;
  versions: Reflection[];
  min_words: number;
  max_words: number;
}

export interface PhaseStats {
  phase: Phase;
  label: string;
  threads: number;
  turns: number;
  asks: number;
  more_hints: number;
  followups: number;
  gated: number;
  with_thinking: number;
  avg_max_tier: number | null;
  resolved: number;
  resolve_rate: number | null;
  rewritten: number;
  feedback_up: number;
  feedback_down: number;
  reflection: (ReflectionStatus & { in_range: boolean }) | null;
  bench_questions: number;
  used: boolean;
}

export interface Dashboard {
  phases: PhaseStats[];
  totals: {
    threads: number;
    turns: number;
    phases_used: number;
    reflections_done: number;
    bench_questions: number;
    audit_events: number;
    audit_head: string | null;
  };
}

// ---- 稽核 ----

export interface VerifyReport {
  ok: boolean;
  count: number;
  head_hash: string;
  head_seq: number;
  problems: string[];
  first_bad_seq: number | null;
}

export interface AuditEvent {
  seq: number;
  ts: string;
  type: string;
  session_id: string | null;
  thread_id: string | null;
  turn_id: string | null;
  payload: Record<string, unknown>;
  prev_hash: string;
  hash: string;
}
