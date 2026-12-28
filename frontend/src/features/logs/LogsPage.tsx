import { Download, RefreshCw, ShieldCheck, ShieldX } from "lucide-react";
import { useState } from "react";

import { download } from "@/api/client";
import { useAuditEvents, useVerify } from "@/api/hooks";
import type { Phase } from "@/api/types";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  ErrorBox,
  Label,
  PageHeader,
  Select,
  Spinner,
} from "@/components/ui/primitives";
import { PHASES, PHASE_LABEL, t } from "@/i18n/zh-TW";
import { fmtTime, shortHash } from "@/lib/utils";

const TYPES = [
  "",
  "session_started",
  "session_archived",
  "phase_changed",
  "thread_opened",
  "user_message",
  "tier_changed",
  "retrieval",
  "llm_attempt",
  "output_check",
  "assistant_reply",
  "thread_closed",
  "feedback",
  "config_changed",
  "reflection_saved",
  "export_created",
  "bench_reply_added",
  "bench_score_saved",
  "turn_failed",
];

/** 事件類型的中文說明：選單與表格都顯示，原始代碼保留在旁邊方便對照匯出檔 */
const TYPE_LABEL: Record<string, string> = {
  session_started: "開始工作階段",
  session_archived: "封存工作階段",
  phase_changed: "切換階段",
  thread_opened: "開新問題",
  user_message: "學生訊息",
  tier_changed: "提示層級改變",
  retrieval: "檢索文件",
  llm_attempt: "模型生成",
  output_check: "輸出檢查",
  assistant_reply: "TA 回覆",
  thread_closed: "問題結束",
  feedback: "回饋",
  config_changed: "設定變更",
  reflection_saved: "儲存反思",
  export_created: "匯出紀錄",
  bench_reply_added: "加入基準回覆",
  bench_score_saved: "儲存評分",
  turn_failed: "對話失敗",
};

function ExportCard() {
  const [fmt, setFmt] = useState<"md" | "html" | "jsonl">("md");
  const [phase, setPhase] = useState<Phase | "">("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [result, setResult] = useState<{ hash: string; path: string } | null>(null);

  const run = async () => {
    setBusy(true);
    setErr(null);
    try {
      const qs = new URLSearchParams({ format: fmt });
      if (phase && fmt !== "jsonl") qs.set("phase", phase);
      const h = await download(`/exports?${qs.toString()}`, `ai_ta_export.${fmt}`);
      setResult({ hash: h.get("x-head-hash") ?? "", path: h.get("x-export-path") ?? "" });
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };

  const file = result?.path.split(/[\\/]/).pop() ?? "";
  return (
    <Card>
      <CardHeader
        title="匯出對話紀錄"
        description="Markdown／HTML 給人看（依 Phase 分節）；JSONL 含完整雜湊，可離線驗證。每次匯出都會寫一筆稽核事件。"
      />
      <div className="flex flex-wrap items-end gap-3 p-4">
        <div>
          <Label htmlFor="exp-fmt">格式</Label>
          <Select
            id="exp-fmt"
            value={fmt}
            onChange={(e) => setFmt(e.target.value as typeof fmt)}
            className="w-40"
          >
            <option value="md">Markdown</option>
            <option value="html">HTML</option>
            <option value="jsonl">JSONL（可驗證）</option>
          </Select>
        </div>
        <div>
          <Label htmlFor="exp-phase">Phase</Label>
          <Select
            id="exp-phase"
            value={phase}
            disabled={fmt === "jsonl"}
            onChange={(e) => setPhase(e.target.value as Phase | "")}
            className="w-40"
          >
            <option value="">全部</option>
            {PHASES.map((p) => (
              <option key={p} value={p}>
                {PHASE_LABEL[p]}
              </option>
            ))}
          </Select>
        </div>
        <Button onClick={() => void run()} loading={busy}>
          <Download className="h-4 w-4" aria-hidden />
          匯出並下載
        </Button>
      </div>
      <div className="px-4 pb-4">
        <ErrorBox error={err} />
        {result && (
          <div className="space-y-1.5 rounded-md bg-surface-2 p-3 text-[13px]">
            <div>
              已匯出到 <code className="font-mono text-xs">data/exports/{file}</code>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              head hash：<code className="font-mono text-xs">{result.hash}</code>
              <CopyButton text={result.hash} />
            </div>
            {fmt === "jsonl" && (
              <div className="flex flex-wrap items-center gap-2">
                離線驗證：
                <code className="font-mono text-xs">ai-ta audit verify --file data/exports/{file}</code>
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function VerifyCard() {
  const v = useVerify();
  return (
    <Card>
      <CardHeader
        title="雜湊鏈驗證"
        description="每筆事件的雜湊包含前一筆的雜湊；任何一筆被改，從那裡開始都會對不上。資料表以 trigger 禁止修改與刪除。"
        actions={
          <Button size="sm" variant="outline" onClick={() => void v.refetch()} loading={v.isFetching}>
            <RefreshCw className="h-4 w-4" aria-hidden />
            重新驗證
          </Button>
        }
      />
      <div className="p-4">
        {v.isLoading && <Spinner />}
        <ErrorBox error={v.error} />
        {v.data && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            {v.data.ok ? (
              <Badge tone="success">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
                驗證通過
              </Badge>
            ) : (
              <Badge tone="danger">
                <ShieldX className="h-3.5 w-3.5" aria-hidden />
                驗證失敗（第 {v.data.first_bad_seq} 筆起）
              </Badge>
            )}
            <span className="text-ink-2">{v.data.count} 筆事件</span>
            <span className="font-mono text-xs text-ink-3">
              head #{v.data.head_seq} {v.data.head_hash}
            </span>
          </div>
        )}
        {v.data && v.data.problems.length > 0 && (
          <ul className="mt-2 list-disc pl-5 text-sm text-danger">
            {v.data.problems.slice(0, 10).map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

function EventsCard() {
  const [types, setTypes] = useState("");
  const [limit, setLimit] = useState(100);
  const ev = useAuditEvents(limit, types);
  return (
    <Card>
      <CardHeader
        title="稽核事件"
        description="最新的在最上面。這裡只能看，沒有編輯或刪除的功能。"
        actions={
          <>
            <Select
              value={types}
              onChange={(e) => setTypes(e.target.value)}
              className="w-56"
              aria-label="事件類型"
            >
              {TYPES.map((x) => (
                <option key={x} value={x}>
                  {x ? `${TYPE_LABEL[x] ?? x}（${x}）` : "全部類型"}
                </option>
              ))}
            </Select>
            <Select
              value={String(limit)}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="w-36"
              aria-label="筆數"
            >
              {[50, 100, 500].map((n) => (
                <option key={n} value={n}>
                  最近 {n} 筆
                </option>
              ))}
            </Select>
          </>
        }
      />
      <div className="max-h-[60vh] overflow-auto">
        {ev.isLoading && <Spinner className="p-4" />}
        <ErrorBox error={ev.error} className="m-4" />
        <table className="w-full text-[13px]">
          <thead className="sticky top-0 bg-surface-2 text-left text-xs text-ink-3">
            <tr>
              <th className="px-3 py-2 font-medium">#</th>
              <th className="px-3 py-2 font-medium">時間</th>
              <th className="px-3 py-2 font-medium">類型</th>
              <th className="px-3 py-2 font-medium">內容</th>
              <th className="px-3 py-2 font-medium">雜湊</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {[...(ev.data ?? [])].reverse().map((e) => (
              <tr key={e.seq} className="align-top">
                <td className="px-3 py-1.5 tabular-nums text-ink-3">{e.seq}</td>
                <td className="whitespace-nowrap px-3 py-1.5 text-ink-3">{fmtTime(e.ts)}</td>
                <td className="whitespace-nowrap px-3 py-1.5">
                  <div className="text-[13px] text-ink">{TYPE_LABEL[e.type] ?? e.type}</div>
                  <div className="font-mono text-[11px] text-ink-3">{e.type}</div>
                </td>
                <td className="max-w-xl px-3 py-1.5">
                  <details>
                    <summary className="cursor-pointer truncate text-ink-2">
                      {JSON.stringify(e.payload).slice(0, 120)}
                    </summary>
                    <pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-surface-2 p-2 font-mono text-[11px]">
                      {JSON.stringify(e.payload, null, 2)}
                    </pre>
                  </details>
                </td>
                <td className="px-3 py-1.5 font-mono text-[11px] text-ink-3" title={e.hash}>
                  {shortHash(e.hash, 10)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function LogsPage() {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-6">
        <PageHeader title={t.nav.logs} description={t.pageDesc.logs} />
        <div className="grid gap-5 lg:grid-cols-2">
          <VerifyCard />
          <ExportCard />
        </div>
        <EventsCard />
      </div>
    </div>
  );
}
