import { Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { useHistory, useMap, type HistoryRow, type HistoryStatus } from "@/api/agent";
import { Button, Empty, ErrorBox, Input, Select, Spinner } from "@/components/ui/primitives";
import { HISTORY_STATUS_LABEL } from "@/i18n/agent";
import { cn, fmtTime } from "@/lib/utils";
import { useUI } from "@/stores/ui";

const STATUS_CLS: Record<HistoryStatus, string> = {
  open: "text-info",
  needs_help: "text-warning",
  resolved: "text-success",
  resumed: "text-ink-3",
};

function Row({ row, latestInSession }: { row: HistoryRow; latestInSession: boolean }) {
  const navigate = useNavigate();
  const setDraft = useUI((s) => s.setChatDraft);
  const unsolved = row.kind === "guide" && (row.status === "open" || row.status === "needs_help");
  const resume = () => {
    // 同一段對話後來又問了別的：先說明要回到哪一題，助教才會接對
    if (!latestInSession) setDraft(`回到剛剛「${row.topic_title ?? row.title}」的問題，`);
    void navigate(`/c/${row.session_id}`);
  };
  return (
    <li className="flex items-start gap-4 py-3.5">
      <Link to={`/c/${row.session_id}`} className="group min-w-0 flex-1">
        <span className="block truncate font-medium text-ink group-hover:text-accent-strong">{row.title}</span>
        <span className="mt-0.5 line-clamp-1 text-sm text-ink-2">{row.snippet}</span>
        <span className="mt-1 flex flex-wrap items-center gap-x-3 text-[13px] text-ink-3">
          <span className={cn("font-medium", row.kind === "fact" ? "text-ink-3" : STATUS_CLS[row.status])}>
            {row.kind === "fact" ? "查文件" : HISTORY_STATUS_LABEL[row.status]}
          </span>
          <span>{row.topic_title ?? row.phase_label}</span>
          <span>
            {row.turn_count} 輪{row.kind === "guide" && `・第 ${row.tier} 層`}
          </span>
          <time dateTime={row.last_at}>{fmtTime(row.last_at)}</time>
        </span>
      </Link>
      {unsolved && (
        <Button size="sm" variant="outline" onClick={resume}>
          接著問
        </Button>
      )}
    </li>
  );
}

export function HistoryPage() {
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState(params.get("q") ?? "");
  const q = useDeferredValue(text.trim());
  const filter = {
    q,
    phase: params.get("phase") ?? "",
    topic: params.get("topic") ?? "",
    status: params.get("status") ?? "",
  };
  const rows = useHistory(filter);
  const map = useMap();
  const set = (key: string, value: string) =>
    setParams(
      (p) => {
        if (value) p.set(key, value);
        else p.delete(key);
        if (key === "phase") p.delete("topic");
        return p;
      },
      { replace: true },
    );
  const topics = map.data?.topics.filter((t) => !filter.phase || t.phase === filter.phase) ?? [];
  const filtered = !!(q || filter.phase || filter.topic || filter.status);
  const seen = new Set<string>();
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-4 py-6">
        <h1 className="text-xl font-semibold text-ink">歷史對話</h1>
        <div className="mt-4 flex flex-wrap gap-2">
          <div className="relative min-w-56 flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-ink-3" aria-hidden />
            <Input
              type="search"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="搜尋你問過的內容或助教的回覆"
              aria-label="搜尋歷史對話"
              className="pl-9"
            />
          </div>
          <Select
            value={filter.phase}
            onChange={(e) => set("phase", e.target.value)}
            aria-label="階段"
            className="w-32"
          >
            <option value="">所有階段</option>
            {map.data?.phases.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </Select>
          <Select
            value={filter.topic}
            onChange={(e) => set("topic", e.target.value)}
            aria-label="主題"
            className="w-44"
          >
            <option value="">所有主題</option>
            {topics.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </Select>
          <Select
            value={filter.status}
            onChange={(e) => set("status", e.target.value)}
            aria-label="狀態"
            className="w-36"
          >
            <option value="">所有狀態</option>
            {Object.entries(HISTORY_STATUS_LABEL).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <ErrorBox error={rows.error} onRetry={() => void rows.refetch()} className="mt-4" />
        {rows.isLoading && <Spinner className="mt-6" />}
        {rows.data?.length === 0 && (
          <Empty className="mt-6">
            {filtered ? "沒有符合的對話。換個關鍵字，或清除篩選條件。" : "還沒有對話。先到「對話」問第一個問題。"}
          </Empty>
        )}
        <ul className="mt-3 divide-y divide-line">
          {rows.data?.map((r) => {
            const latest = !seen.has(r.session_id);
            seen.add(r.session_id);
            return <Row key={r.thread_id} row={r} latestInSession={latest} />;
          })}
        </ul>
      </div>
    </div>
  );
}
