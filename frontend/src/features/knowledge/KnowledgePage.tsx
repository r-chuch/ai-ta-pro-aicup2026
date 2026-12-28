import { DatabaseZap, Search } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { useKBChunks, useKBDocuments, useKBSearch, useReindexJob, useStartReindex } from "@/api/hooks";
import type { Phase } from "@/api/types";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Empty,
  ErrorBox,
  Input,
  PageHeader,
  Select,
  Spinner,
} from "@/components/ui/primitives";
import { ChunkDialog } from "@/features/chat/Sources";
import { PHASES, PHASE_LABEL, t } from "@/i18n/zh-TW";
import { cn, fmtTime } from "@/lib/utils";

function ReindexCard() {
  const job = useReindexJob();
  const start = useStartReindex();
  const docs = useKBDocuments();
  const j = job.data;
  const running = j?.state === "running";
  const finished = j?.state === "done";
  const refetchDocs = docs.refetch;
  useEffect(() => {
    if (finished) void refetchDocs();
  }, [finished, refetchDocs]);
  return (
    <Card>
      <CardHeader
        title="索引"
        description="語料由 knowledge/sources.yaml 白名單管理；不收自己的解法與測試集衍生資訊。"
        actions={
          <>
            <Button size="sm" variant="outline" disabled={running} onClick={() => start.mutate(false)}>
              增量更新
            </Button>
            <Button size="sm" disabled={running} loading={running} onClick={() => start.mutate(true)}>
              <DatabaseZap className="h-4 w-4" aria-hidden />
              全部重建
            </Button>
          </>
        }
      />
      <div className="space-y-2 p-4 text-sm">
        <ErrorBox error={start.error ?? docs.error} />
        {docs.data && (
          <div className="flex flex-wrap gap-2">
            <Badge>{docs.data.documents.length} 份文件</Badge>
            <Badge>{docs.data.n_chunks} 個片段</Badge>
            <Badge>向量 {docs.data.n_vectors}</Badge>
            <Badge tone="info">模式 {docs.data.retrieval_mode}</Badge>
            <Badge>嵌入模型 {docs.data.embedding_model ?? "—"}</Badge>
            <Badge>建立於 {fmtTime(docs.data.built_at)}</Badge>
          </div>
        )}
        {j && j.state !== "idle" && (
          <div className="rounded-md bg-surface-2 p-3 text-[13px]">
            <div className="font-medium">
              {running ? "建立中……" : j.state === "done" ? "完成" : "失敗"}
              {j.report &&
                `：${j.report.n_docs} 份文件、${j.report.n_chunks} 個片段（嵌入 ${j.report.n_embedded} 個，${j.report.elapsed_s} 秒）`}
            </div>
            {j.error && <div className="mt-1 text-danger">{j.error}</div>}
            {j.messages.length > 0 && (
              <div className="mt-1 max-h-24 overflow-y-auto font-mono text-xs text-ink-3">
                {j.messages.slice(-6).map((m, i) => (
                  <div key={i}>{m}</div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function SearchCard({ onOpen }: { onOpen: (id: string) => void }) {
  const [input, setInput] = useState("");
  const [q, setQ] = useState("");
  const [phase, setPhase] = useState<Phase | "">("");
  const [mode, setMode] = useState("");
  const res = useKBSearch(q, phase, mode);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setQ(input.trim());
  };
  return (
    <Card>
      <CardHeader title="檢索測試" description="看 TA 對某個問題會找到哪些片段，以及各訊號的分數。" />
      <form onSubmit={submit} className="flex flex-wrap gap-2 p-4 pb-2">
        <Input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="例如：提交檔的 key 要怎麼寫？"
          className="min-w-60 flex-1"
          aria-label="查詢"
        />
        <Select
          value={phase}
          onChange={(e) => setPhase(e.target.value as Phase | "")}
          className="w-36"
          aria-label="Phase"
        >
          <option value="">不指定 Phase</option>
          {PHASES.map((p) => (
            <option key={p} value={p}>
              {PHASE_LABEL[p]}
            </option>
          ))}
        </Select>
        <Select value={mode} onChange={(e) => setMode(e.target.value)} className="w-32" aria-label="模式">
          <option value="">預設模式</option>
          <option value="hybrid">hybrid</option>
          <option value="bm25">bm25</option>
          <option value="dense">dense</option>
        </Select>
        <Button type="submit" disabled={!input.trim()}>
          <Search className="h-4 w-4" aria-hidden />
          搜尋
        </Button>
      </form>
      <div className="px-4 pb-4">
        {res.isFetching && <Spinner />}
        <ErrorBox error={res.error} />
        {res.data && (
          <>
            <div className="mb-2 flex flex-wrap gap-1.5 text-xs">
              <Badge tone={res.data.low_confidence ? "warning" : "success"}>
                信心 {res.data.confidence.toFixed(3)}
                {res.data.low_confidence && "（偏低）"}
              </Badge>
              <Badge>模式 {res.data.mode}</Badge>
              {Object.entries(res.data.timings_ms).map(([k, v]) => (
                <Badge key={k}>
                  {k} {v} ms
                </Badge>
              ))}
            </div>
            <ol className="space-y-2">
              {res.data.chunks.map((c) => (
                <li key={c.chunk_id}>
                  <button
                    type="button"
                    onClick={() => onOpen(c.chunk_id)}
                    className="w-full rounded-md border border-line p-3 text-left hover:border-accent/50"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-accent-strong">[{c.n}]</span>
                      <span className="text-sm font-medium">{c.doc_title}</span>
                      <span className="text-xs text-ink-3">{c.section_path}</span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[13px] text-ink-2">{c.preview}</p>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {Object.entries(c.signals).map(([k, v]) => (
                        <Badge key={k} className="font-mono text-[11px]">
                          {k} {typeof v === "number" ? Number(v.toFixed(4)) : v}
                        </Badge>
                      ))}
                    </div>
                  </button>
                </li>
              ))}
            </ol>
          </>
        )}
      </div>
    </Card>
  );
}

function DocumentsCard({ onOpen }: { onOpen: (id: string) => void }) {
  const docs = useKBDocuments();
  const [sel, setSel] = useState<string | null>(null);
  const chunks = useKBChunks(sel);
  return (
    <Card>
      <CardHeader title="文件" description="點文件查看切塊結果。" />
      {docs.isLoading && <Spinner className="p-4" />}
      {docs.data?.documents.length === 0 && <Empty className="m-4">還沒有索引。按「全部重建」。</Empty>}
      <div className="grid md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto border-r border-line">
          {docs.data?.documents.map((d) => (
            <li key={d.doc_id}>
              <button
                type="button"
                onClick={() => setSel(d.doc_id)}
                className={cn(
                  "w-full px-4 py-2 text-left hover:bg-surface-2",
                  sel === d.doc_id && "bg-accent-soft",
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium">{d.title}</span>
                  <span className="shrink-0 text-xs tabular-nums text-ink-3">{d.n_chunks} 塊</span>
                </div>
                <div className="mt-0.5 flex flex-wrap gap-1">
                  {d.doc_type.map((x) => (
                    <Badge key={x} tone="info" className="text-[11px]">
                      {x}
                    </Badge>
                  ))}
                  <span className="truncate text-[11px] text-ink-3">{d.path}</span>
                </div>
              </button>
            </li>
          ))}
        </ul>
        <div className="max-h-[60vh] overflow-y-auto p-3">
          {!sel && <p className="p-2 text-sm text-ink-3">選一份文件。</p>}
          {chunks.isLoading && <Spinner />}
          <ErrorBox error={chunks.error} />
          <ol className="space-y-1.5">
            {chunks.data?.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => onOpen(c.id)}
                  className="w-full rounded border border-line px-3 py-2 text-left hover:border-accent/50"
                >
                  <div className="flex justify-between gap-2 text-xs text-ink-3">
                    <span className="truncate">{c.section_path}</span>
                    <span className="shrink-0 tabular-nums">{c.text.length} 字</span>
                  </div>
                  <p className="mt-0.5 line-clamp-2 text-[13px] text-ink-2">{c.text}</p>
                </button>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </Card>
  );
}

export function KnowledgePage() {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-6">
        <PageHeader title={t.nav.knowledge} description={t.pageDesc.knowledge} />
        <ReindexCard />
        <SearchCard onOpen={setOpen} />
        <DocumentsCard onOpen={setOpen} />
      </div>
      <ChunkDialog chunkId={open} onClose={() => setOpen(null)} />
    </div>
  );
}
