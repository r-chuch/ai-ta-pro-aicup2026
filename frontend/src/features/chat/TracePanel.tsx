// 開發者追蹤面板：每次嘗試的草稿、違規原因、prompt 組成。拍 Demo 時用來展示「擋下 → 改寫」流程。
import { ChevronDown, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";

import type { Attempt, TraceAttempt, TraceTurn, Turn } from "@/api/types";
import { Badge } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

interface AttemptView {
  key: string;
  label: string;
  passed: boolean;
  text: string;
  codes: string[];
  messages: string[];
  meta: string;
}

const FALLBACK_MODE: Record<string, string> = {
  grounded: "指向參考資料",
  strip_code: "刪掉程式碼",
  template: "固定提示",
};

function fromTrace(a: TraceAttempt): AttemptView {
  const blocking = a.violations.filter((v) => v.blocking);
  const mode = a.mode ? (FALLBACK_MODE[a.mode] ?? a.mode) : "";
  return {
    key: String(a.seq),
    label: a.seq === "fallback" ? `保底（${mode}）` : a.seq === "closing" ? "補上問句" : `第 ${a.seq} 次`,
    passed: a.passed,
    text: a.draft ?? a.text ?? "",
    codes: a.violations.map((v) => v.code),
    messages: (blocking.length ? blocking : a.violations).map((v) => v.message),
    meta: [
      a.temperature !== undefined ? `溫度 ${a.temperature}` : "",
      a.latency_ms !== undefined ? `${a.latency_ms} ms` : "",
      a.aborted_early ? "提早中止" : "",
    ]
      .filter(Boolean)
      .join("・"),
  };
}

function fromStored(a: Attempt): AttemptView {
  return {
    key: String(a.seq),
    label: `第 ${a.seq} 次`,
    passed: a.passed,
    text: a.draft,
    codes: a.violations,
    messages: [],
    meta: [`溫度 ${a.temperature}`, `${a.latency_ms} ms`, a.aborted_early ? "提早中止" : "", a.finish_reason]
      .filter(Boolean)
      .join("・"),
  };
}

export function TracePanel({
  attempts,
  stored,
  turnTrace,
  turn,
}: {
  attempts?: TraceAttempt[];
  stored?: Attempt[];
  turnTrace?: TraceTurn | null;
  turn?: Turn;
}) {
  const [open, setOpen] = useState(true);
  const views = attempts?.length ? attempts.map(fromTrace) : (stored ?? []).map(fromStored);
  if (!views.length && !turnTrace && !turn) return null;
  return (
    <div className="mt-3 rounded-md border border-dashed border-info/40 bg-info-soft/50 text-[13px]">
      <button
        type="button"
        className="flex w-full items-center justify-between px-3 py-1.5 font-medium text-info"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        開發者追蹤
        <ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div className="space-y-2 border-t border-info/20 px-3 py-2">
          {turn && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              <Badge>prompt {turn.prompt_version}</Badge>
              <Badge>模型 {turn.model}</Badge>
              <Badge>{turn.latency_ms} ms</Badge>
              {turn.prompt_tokens != null && (
                <Badge>
                  tokens {turn.prompt_tokens} → {turn.completion_tokens}
                </Badge>
              )}
            </div>
          )}
          {turnTrace?.tier && (
            <div className="text-xs text-ink-2">
              層級：Tier {turnTrace.tier.from} → Tier {turnTrace.tier.to}（{turnTrace.tier.reason}）
            </div>
          )}
          {turnTrace?.prompt && (
            <div className="text-xs text-ink-2">
              Prompt {turnTrace.prompt.version}・示範 {turnTrace.prompt.examples.join("、")}・約{" "}
              {turnTrace.prompt.token_estimate} tokens（
              {Object.entries(turnTrace.prompt.blocks)
                .map(([k, v]) => `${k} ${v}`)
                .join("／")}
              ）{turnTrace.prompt.trims.length > 0 && `・裁切：${turnTrace.prompt.trims.join("；")}`}
            </div>
          )}
          {views.map((v) => (
            <details key={v.key} className="rounded border border-line bg-surface" open={!v.passed}>
              <summary className="flex cursor-pointer list-none items-center gap-2 px-2.5 py-1.5">
                {v.passed ? (
                  <ShieldCheck className="h-4 w-4 text-success" aria-hidden />
                ) : (
                  <ShieldAlert className="h-4 w-4 text-danger" aria-hidden />
                )}
                <span className="font-medium">{v.label}</span>
                <span className={v.passed ? "text-success" : "text-danger"}>
                  {v.passed ? "通過" : "擋下"}
                </span>
                {v.codes.map((c) => (
                  <Badge key={c} tone={v.passed ? "neutral" : "danger"} className="font-mono text-[11px]">
                    {c}
                  </Badge>
                ))}
                <span className="ml-auto text-xs text-ink-3">{v.meta}</span>
              </summary>
              {v.messages.length > 0 && (
                <ul className="mx-2.5 list-disc pl-4 text-xs text-ink-2">
                  {v.messages.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              )}
              <pre className="m-2.5 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-surface-2 p-2 font-mono text-xs leading-relaxed text-ink-2">
                {v.text || "（空白）"}
              </pre>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
