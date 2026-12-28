// Stage 2 基準測試：同一題（一字不差）問 AI TA 與 GPT／Claude，四面向評分並附引文，產生比較報告。
import { Download, Play, Quote, RefreshCw } from "lucide-react";
import { useId, useRef, useState } from "react";

import { download } from "@/api/client";
import {
  useAddExternalReply,
  useBenchDimensions,
  useBenchQuestions,
  useBenchReplies,
  useBenchRuns,
  useCreateRun,
  useSaveScore,
  useSyncQuestions,
} from "@/api/hooks";
import type { BenchQuestion, BenchReply, ReplySource, Schemas } from "@/api/types";

type ExternalSource = Schemas["ExternalReplyBody"]["source"];
import { Markdown } from "@/components/Markdown";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  Empty,
  ErrorBox,
  Input,
  Label,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui/primitives";
import { PHASE_LABEL, SOURCE_LABEL, t } from "@/i18n/zh-TW";
import { cn, fmtTime } from "@/lib/utils";

function RunsCard() {
  const runs = useBenchRuns();
  const create = useCreateRun();
  const sync = useSyncQuestions();
  const [label, setLabel] = useState("");
  const [reportErr, setReportErr] = useState<unknown>(null);
  const running = runs.data?.some((r) => r.job?.state === "running");
  const snap = (r: Record<string, unknown>, path: string) =>
    String(
      path.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown> | undefined)?.[k], r) ?? "—",
    );

  return (
    <Card>
      <CardHeader
        title="執行與報告"
        description="TA 端自動跑完三層提示，並存下設定快照；改了 prompt 或模型後再跑一次，就能比較「改了什麼、分數變多少」。"
        actions={
          <>
            <Button size="sm" variant="outline" onClick={() => sync.mutate()} loading={sync.isPending}>
              <RefreshCw className="h-4 w-4" aria-hidden />
              同步題目集
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setReportErr(null);
                download("/bench/report", "bench_report.md").catch(setReportErr);
              }}
            >
              <Download className="h-4 w-4" aria-hidden />
              下載比較報告
            </Button>
          </>
        }
      />
      <div className="space-y-3 p-4">
        <ErrorBox error={sync.error ?? create.error ?? runs.error ?? reportErr} />
        {sync.data && (
          <p className="text-sm text-ink-2">
            已同步 {sync.data.synced} 題（
            {Object.entries(sync.data.coverage)
              .map(([k, v]) => `${PHASE_LABEL[k as keyof typeof PHASE_LABEL] ?? k} ${v}`)
              .join("、")}
            ）
            {sync.data.changed.length > 0 &&
              `；問法有改動：${sync.data.changed.join("、")}（舊回覆標為失效）`}
          </p>
        )}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate({ label: label.trim() });
            setLabel("");
          }}
        >
          <div className="min-w-60 flex-1">
            <Label htmlFor="run-label">這次執行的標籤</Label>
            <Input
              id="run-label"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="例如：v1 qwen2.5:1.5b"
            />
          </div>
          <Button type="submit" loading={create.isPending} disabled={running}>
            <Play className="h-4 w-4" aria-hidden />
            執行 TA 端（全部題目）
          </Button>
        </form>
        {running && (
          <p className="text-sm text-ink-2">執行中：每題 3 輪，請稍候（只有一張 GPU，會依序生成）。</p>
        )}
        {runs.data && runs.data.length > 0 && (
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full text-[13px]">
              <thead className="bg-surface-2 text-left text-xs text-ink-3">
                <tr>
                  {["執行", "標籤", "prompt", "模型", "溫度", "top_k", "檢索", "狀態", "時間"].map((h) => (
                    <th key={h} className="px-3 py-1.5 font-medium">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {runs.data.map((r) => (
                  <tr key={r.id}>
                    <td className="px-3 py-1.5 font-mono text-xs">{r.id.slice(0, 8)}</td>
                    <td className="px-3 py-1.5">{r.label || "—"}</td>
                    <td className="px-3 py-1.5 font-mono text-xs">
                      {snap(r.config_snapshot, "tutor.prompt_version_resolved")}
                    </td>
                    <td className="px-3 py-1.5">{snap(r.config_snapshot, "llm.model")}</td>
                    <td className="px-3 py-1.5">{snap(r.config_snapshot, "llm.options.temperature")}</td>
                    <td className="px-3 py-1.5">{snap(r.config_snapshot, "rag.retrieval.top_k")}</td>
                    <td className="px-3 py-1.5">{snap(r.config_snapshot, "rag.retrieval.mode")}</td>
                    <td className="px-3 py-1.5">
                      {r.job ? (
                        <Badge
                          tone={
                            r.job.state === "done" ? "success" : r.job.state === "error" ? "danger" : "info"
                          }
                        >
                          {r.job.state === "running"
                            ? `執行中（${r.job.replies}）`
                            : r.job.state === "done"
                              ? `完成 ${r.job.replies} 筆`
                              : r.job.state}
                        </Badge>
                      ) : (
                        "—"
                      )}
                      {r.job?.error && <div className="text-xs text-danger">{r.job.error}</div>}
                    </td>
                    <td className="whitespace-nowrap px-3 py-1.5 text-ink-3">{fmtTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Card>
  );
}

/** 四面向評分：分數 1–5，引文必須是回覆原文（在回覆上選取文字後按「用選取的文字」）。 */
function ScorePanel({ reply, getSelection }: { reply: BenchReply; getSelection: () => string }) {
  const dims = useBenchDimensions();
  const [dim, setDim] = useState("guidance");
  return (
    <div className="mt-3 rounded-md border border-line bg-surface-2/60 p-3">
      <div className="mb-2 flex flex-wrap gap-1.5">
        {Object.entries(dims.data ?? {}).map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => setDim(k)}
            className={cn(
              "rounded-full border px-2.5 py-0.5 text-xs",
              dim === k
                ? "border-accent bg-accent-soft text-accent-strong"
                : "border-line bg-surface text-ink-2",
            )}
          >
            {label}
            {reply.scores[k] && <span className="ml-1 font-semibold">{reply.scores[k].score}</span>}
          </button>
        ))}
      </div>
      <ScoreForm
        key={dim}
        reply={reply}
        dim={dim}
        dimLabel={dims.data?.[dim] ?? dim}
        getSelection={getSelection}
      />
    </div>
  );
}

function ScoreForm({
  reply,
  dim,
  dimLabel,
  getSelection,
}: {
  reply: BenchReply;
  dim: string;
  dimLabel: string;
  getSelection: () => string;
}) {
  const save = useSaveScore();
  const existing = reply.scores[dim];
  const [score, setScore] = useState<number>(existing?.score ?? 3);
  const [quote, setQuote] = useState(existing?.evidence_quote ?? "");
  const [note, setNote] = useState(existing?.note ?? "");
  const [tags, setTags] = useState(existing?.weakness_tags.join("、") ?? "");
  const ids = { dim: useId(), quote: useId(), note: useId(), tags: useId() };
  return (
    <>
      <div className="grid gap-2 md:grid-cols-[auto_1fr]">
        <div>
          <Label htmlFor={ids.dim}>分數</Label>
          <div role="radiogroup" aria-label="分數" className="flex gap-1">
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                type="button"
                role="radio"
                aria-checked={score === n}
                onClick={() => setScore(n)}
                className={cn(
                  "h-8 w-8 rounded-md border text-sm font-medium",
                  score === n ? "border-accent bg-accent text-white" : "border-line bg-surface text-ink-2",
                )}
              >
                {n}
              </button>
            ))}
          </div>
        </div>
        <div>
          <Label htmlFor={ids.quote}>引文（必填，必須是回覆原文）</Label>
          <div className="flex gap-2">
            <Textarea id={ids.quote} rows={2} value={quote} onChange={(e) => setQuote(e.target.value)} />
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                const s = getSelection();
                if (s) setQuote(s);
              }}
              title="先在上面的回覆中選取一段文字"
            >
              <Quote className="h-4 w-4" aria-hidden />
              用選取的文字
            </Button>
          </div>
        </div>
        <div>
          <Label htmlFor={ids.tags}>弱點標籤</Label>
          <Input
            id={ids.tags}
            value={tags}
            onChange={(e) => setTags(e.target.value)}
            placeholder="直接給答案、離題"
          />
        </div>
        <div>
          <Label htmlFor={ids.note}>說明</Label>
          <Input id={ids.note} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
      </div>
      <div className="mt-2 flex items-center gap-2">
        <Button
          size="sm"
          disabled={!quote.trim()}
          loading={save.isPending}
          onClick={() =>
            save.mutate({
              reply_id: reply.id,
              dimension: dim,
              score,
              evidence_quote: quote,
              note,
              weakness_tags: tags
                .split(/[、,，]/)
                .map((x) => x.trim())
                .filter(Boolean),
            })
          }
        >
          儲存「{dimLabel}」
        </Button>
        {save.isSuccess && <span className="text-xs text-success">已儲存</span>}
      </div>
      <ErrorBox error={save.error} className="mt-2" />
    </>
  );
}

function ReplyCard({ reply, stale }: { reply: BenchReply; stale: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const [scoring, setScoring] = useState(false);
  const getSelection = () => {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !ref.current?.contains(sel.anchorNode)) return "";
    return sel.toString().trim();
  };
  const m = reply.metrics as Record<string, number | boolean | string[]>;
  const nScores = Object.keys(reply.scores).length;
  return (
    <div className="rounded-md border border-line bg-surface p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={reply.source === "ai_ta" ? "accent" : "info"}>{SOURCE_LABEL[reply.source]}</Badge>
        {reply.tier && <Badge>Tier {reply.tier}</Badge>}
        <span className="text-xs text-ink-3">
          {reply.model_label}・{reply.origin}・{fmtTime(reply.captured_at)}
        </span>
        {stale && <Badge tone="danger">問法已改，這筆已失效</Badge>}
        <span className="ml-auto flex flex-wrap gap-1 text-[11px]">
          <Badge>{String(m.chars ?? "—")} 字</Badge>
          <Badge>程式 {String(m.code_lines ?? 0)} 行</Badge>
          <Badge>反問 {String(m.questions ?? 0)}</Badge>
          <Badge>
            要點 {String(m.key_points_hit ?? 0)}／{String(m.key_points_total ?? 0)}
          </Badge>
          <Badge tone={nScores === 4 ? "success" : "neutral"}>已評 {nScores}／4</Badge>
        </span>
      </div>
      <div ref={ref} className="mt-2 max-h-80 overflow-y-auto rounded bg-surface-2/50 px-3 py-2">
        <Markdown text={reply.text} />
      </div>
      <Button size="sm" variant="ghost" className="mt-1" onClick={() => setScoring((s) => !s)}>
        {scoring ? "收起評分" : "評分"}
      </Button>
      {scoring && <ScorePanel reply={reply} getSelection={getSelection} />}
    </div>
  );
}

function ExternalForm({ q }: { q: BenchQuestion }) {
  const add = useAddExternalReply();
  const [source, setSource] = useState<ExternalSource>("gpt");
  const [model, setModel] = useState("");
  const [asked, setAsked] = useState("");
  const [text, setText] = useState("");
  return (
    <form
      className="space-y-2 rounded-md border border-dashed border-line p-3"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate(
          {
            question_id: q.id,
            source,
            model_label: model.trim() || SOURCE_LABEL[source]!,
            text,
            question_text_used: asked,
            origin: "paste",
          },
          { onSuccess: () => setText("") },
        );
      }}
    >
      <div className="text-sm font-medium text-ink">貼上 GPT／Claude 的回覆</div>
      <p className="text-xs text-ink-3">
        在官方介面用「複製原文」的問法提問，再把你實際送出的問法與回覆貼回來；問法必須一字不差，系統會用雜湊比對。
      </p>
      <div className="grid gap-2 md:grid-cols-[140px_1fr]">
        <Select
          value={source}
          onChange={(e) => setSource(e.target.value as ExternalSource)}
          aria-label="來源"
        >
          <option value="gpt">GPT</option>
          <option value="claude">Claude</option>
          <option value="other">其他</option>
        </Select>
        <Input
          value={model}
          onChange={(e) => setModel(e.target.value)}
          placeholder="模型名稱，例如 GPT-5（2026-12-14）"
          aria-label="模型名稱"
        />
      </div>
      <Textarea
        rows={2}
        value={asked}
        onChange={(e) => setAsked(e.target.value)}
        placeholder="你實際送出的問法（貼上）"
        aria-label="實際問法"
      />
      <Textarea
        rows={6}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="外部模型的回覆（貼上）"
        aria-label="回覆內容"
      />
      <div className="flex items-center gap-2">
        <Button type="submit" size="sm" disabled={!asked.trim() || !text.trim()} loading={add.isPending}>
          加入
        </Button>
        {add.isSuccess && <span className="text-xs text-success">已加入</span>}
      </div>
      <ErrorBox error={add.error} />
    </form>
  );
}

function QuestionDetail({ q }: { q: BenchQuestion }) {
  const replies = useBenchReplies(q.id);
  const bySource = (s: ReplySource) => (replies.data ?? []).filter((r) => r.source === s);
  return (
    <div className="space-y-4 p-4">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge>{PHASE_LABEL[q.phase]}</Badge>
          <span className="font-mono text-xs text-ink-3">
            {q.id}・雜湊 {q.text_hash.slice(0, 16)}
          </span>
        </div>
        <div className="mt-2 flex items-start gap-2">
          <p className="flex-1 rounded-md bg-surface-2 px-3 py-2 text-[15px] text-ink">{q.text}</p>
          <CopyButton text={q.text} label="複製原文" />
        </div>
        {q.thinking && <p className="mt-2 text-sm text-ink-2">提問前的想法：{q.thinking}</p>}
        {q.key_points.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {q.key_points.map((k) => (
              <Badge key={k} tone="info">
                {k}
              </Badge>
            ))}
          </div>
        )}
      </div>
      {replies.isLoading && <Spinner />}
      <ErrorBox error={replies.error} />
      {(["ai_ta", "gpt", "claude", "other"] as ReplySource[]).map((s) => {
        const list = bySource(s);
        if (!list.length) return null;
        return (
          <section key={s} className="space-y-2">
            <h3 className="text-sm font-semibold text-ink">{SOURCE_LABEL[s]}</h3>
            {list.map((r) => (
              <ReplyCard key={r.id} reply={r} stale={r.question_text_hash !== q.text_hash} />
            ))}
          </section>
        );
      })}
      {replies.data?.length === 0 && <Empty>還沒有回覆。先執行 TA 端，再貼上 GPT／Claude 的回覆。</Empty>}
      <ExternalForm key={q.id} q={q} />
    </div>
  );
}

export function BenchmarkPage() {
  const qs = useBenchQuestions();
  const [sel, setSel] = useState<string | null>(null);
  const current = qs.data?.find((q) => q.id === sel) ?? qs.data?.[0] ?? null;
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-6">
        <PageHeader title={t.nav.benchmark} description={t.pageDesc.benchmark} />
        <RunsCard />
        <Card>
          <CardHeader
            title="題目與比較"
            description="題目集在 benchmark/questions.yaml；改問法後按「同步題目集」。"
          />
          {qs.isLoading && <Spinner className="p-4" />}
          <ErrorBox error={qs.error} className="m-4" />
          {qs.data?.length === 0 && <Empty className="m-4">還沒有題目。按「同步題目集」。</Empty>}
          {qs.data && qs.data.length > 0 && (
            <div className="grid md:grid-cols-[300px_1fr]">
              <ul className="max-h-[75vh] divide-y divide-line overflow-y-auto border-r border-line">
                {qs.data.map((q) => (
                  <li key={q.id}>
                    <button
                      type="button"
                      onClick={() => setSel(q.id)}
                      className={cn(
                        "w-full px-4 py-2.5 text-left hover:bg-surface-2",
                        current?.id === q.id && "bg-accent-soft",
                      )}
                    >
                      <div className="flex items-center gap-1.5 text-xs text-ink-3">
                        <span className="font-mono">{q.id}</span>
                        <span>{PHASE_LABEL[q.phase]}</span>
                      </div>
                      <div className="mt-0.5 line-clamp-2 text-sm text-ink">{q.text}</div>
                      <div className="mt-1 flex flex-wrap gap-1 text-[11px]">
                        {(Object.entries(q.replies) as [ReplySource, number][])
                          .filter(([, n]) => n > 0)
                          .map(([s, n]) => (
                            <Badge key={s} tone={s === "ai_ta" ? "accent" : "info"}>
                              {SOURCE_LABEL[s]} {n}
                            </Badge>
                          ))}
                        {q.scored > 0 && <Badge tone="success">已評 {q.scored}</Badge>}
                        {q.stale_replies > 0 && <Badge tone="danger">失效 {q.stale_replies}</Badge>}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="min-w-0">{current && <QuestionDetail q={current} />}</div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
