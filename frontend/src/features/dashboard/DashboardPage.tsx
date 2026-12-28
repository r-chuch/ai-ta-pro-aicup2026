import { ArrowRight, CheckCircle2, Circle, PartyPopper } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { useDashboard } from "@/api/hooks";
import type { PhaseStats } from "@/api/types";
import { Badge, Card, CardHeader, ErrorBox, PageHeader, Spinner, Stat } from "@/components/ui/primitives";
import { t } from "@/i18n/zh-TW";
import { cn, fmtPct } from "@/lib/utils";

/** 學習歷程：一眼看出 S2-1（每個 Phase 都有用 TA）、S2-3（反思）、S2-4（基準題）的進度。 */
function Check({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {ok ? (
        <CheckCircle2 className="h-4 w-4 text-success" aria-label="完成" />
      ) : (
        <Circle className="h-4 w-4 text-ink-3" aria-label="未完成" />
      )}
      {children}
    </span>
  );
}

function TierBar({ p }: { p: PhaseStats }) {
  const v = p.avg_max_tier ?? 0;
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <div className="h-full rounded-full bg-accent" style={{ width: `${(v / 3) * 100}%` }} />
      </div>
      <span className="tabular-nums">{p.avg_max_tier === null ? "—" : p.avg_max_tier.toFixed(1)}</span>
    </div>
  );
}

interface Todo {
  label: string;
  ok: boolean;
  detail: string;
  /** 還沒完成時，帶去哪裡做 */
  to: string;
  action: string;
}

function todosOf(p: PhaseStats): Todo[] {
  const r = p.reflection;
  return [
    {
      label: "用 TA 提問",
      ok: p.used,
      detail: p.used ? `${p.threads} 個問題、${p.turns} 輪` : "還沒有問過",
      to: "/dev/classic",
      action: "去對話頁提問",
    },
    {
      label: "寫反思",
      ok: !!r?.in_range,
      detail: !r
        ? "還沒寫"
        : r.in_range
          ? `第 ${r.version} 版，字數符合`
          : `第 ${r.version} 版，字數還不在範圍內`,
      to: `/dev/reflections?phase=${p.phase}`,
      action: r ? "修改反思" : "寫反思",
    },
    {
      label: "準備基準題",
      ok: p.bench_questions >= 2,
      detail: `${p.bench_questions}／2 題`,
      to: "/dev/benchmark",
      action: "到基準測試",
    },
  ];
}

/** 一個階段一張卡：三件事做了沒、下一步去哪裡。 */
function PhaseCard({ p }: { p: PhaseStats }) {
  const todos = todosOf(p);
  const next = todos.find((x) => !x.ok);
  const done = todos.filter((x) => x.ok).length;
  return (
    <li
      className={cn(
        "flex flex-col rounded-lg border bg-surface p-4",
        next ? "border-line" : "border-success/40",
      )}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-[15px] font-semibold text-ink">
          {p.label}
          <span className="ml-1.5 text-xs font-normal text-ink-3">{p.phase}</span>
        </h3>
        <span className="text-xs tabular-nums text-ink-3">{done}／3</span>
      </div>
      <ul className="mt-3 flex-1 space-y-2.5">
        {todos.map((x) => (
          <li key={x.label} className="flex gap-2 text-sm">
            {x.ok ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden />
            ) : (
              <Circle className="mt-0.5 h-4 w-4 shrink-0 text-ink-3" aria-hidden />
            )}
            <div className="min-w-0">
              <div className={cn("font-medium", x.ok ? "text-ink" : "text-ink-2")}>
                {x.label}
                <span className="sr-only">{x.ok ? "：完成" : "：未完成"}</span>
              </div>
              <div className="text-xs text-ink-3">{x.detail}</div>
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-3 border-t border-line pt-3">
        {next ? (
          <Link
            to={next.to}
            className="inline-flex items-center gap-1 text-sm font-medium text-accent-strong hover:underline hover:underline-offset-2"
          >
            {next.action}
            <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-success">
            <PartyPopper className="h-4 w-4" aria-hidden />
            這個階段都完成了
          </span>
        )}
      </div>
    </li>
  );
}

export function DashboardPage() {
  const d = useDashboard();
  const all = d.data?.phases.flatMap(todosOf) ?? [];
  const doneCount = all.filter((x) => x.ok).length;
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-6">
        <PageHeader title={t.nav.dashboard} description={t.pageDesc.dashboard} />
        {d.isLoading && <Spinner />}
        <ErrorBox error={d.error} onRetry={() => void d.refetch()} />
        {d.data && (
          <>
            <Card>
              <CardHeader
                title="各階段檢查清單"
                description="作業要求每個階段都要：用 TA 提問（S2-1）、寫一篇字數符合的反思（S2-3）、準備至少 2 題基準題（S2-4）。"
              />
              <div className="px-4 pt-4">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-medium text-ink">
                    已完成 {doneCount}／{all.length} 項
                  </span>
                  <span className="tabular-nums text-ink-3">
                    {fmtPct(all.length ? doneCount / all.length : 0)}
                  </span>
                </div>
                <div
                  className="mt-1.5 h-2 overflow-hidden rounded-full bg-surface-2"
                  role="progressbar"
                  aria-label="整體完成度"
                  aria-valuemin={0}
                  aria-valuemax={all.length}
                  aria-valuenow={doneCount}
                >
                  <div
                    className="h-full rounded-full bg-accent transition-[width]"
                    style={{ width: `${all.length ? (doneCount / all.length) * 100 : 0}%` }}
                  />
                </div>
              </div>
              <ul className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
                {d.data.phases.map((p) => (
                  <PhaseCard key={p.phase} p={p} />
                ))}
              </ul>
            </Card>

            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              <Stat
                label="有用 TA 的 Phase"
                value={`${d.data.totals.phases_used}／5`}
                sub="S2-1：每個 Phase 都要用"
              />
              <Stat label="問題數" value={d.data.totals.threads} sub={`共 ${d.data.totals.turns} 輪`} />
              <Stat
                label="完成的反思"
                value={`${d.data.totals.reflections_done}／5`}
                sub="S2-3：字數在範圍內"
              />
              <Stat label="基準題" value={d.data.totals.bench_questions} sub="S2-4：每個 Phase 至少 2 題" />
              <Stat
                label="自動紀錄"
                value={d.data.totals.audit_events}
                sub="每一輪都會存，不能修改"
              />
            </div>
            <Card>
              <CardHeader
                title="各 Phase 進度"
                description="詳細數字，寫報告時可以引用。基準測試的對話不列入統計。"
              />
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-surface-2 text-left text-xs text-ink-3">
                    <tr>
                      {[
                        "Phase",
                        "使用",
                        "問題",
                        "輪數",
                        "更多提示",
                        "被要求寫想法",
                        "平均到達層級",
                        "解決率",
                        "改寫",
                        "回饋（好／不好）",
                        "反思",
                        "基準題",
                      ].map((h) => (
                        <th key={h} scope="col" className="whitespace-nowrap px-3 py-2 font-medium">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {d.data.phases.map((p) => (
                      <tr key={p.phase}>
                        <th
                          scope="row"
                          className="whitespace-nowrap px-3 py-2 text-left font-medium text-ink"
                        >
                          {p.label}
                          <span className="ml-1 text-xs font-normal text-ink-3">{p.phase}</span>
                        </th>
                        <td className="px-3 py-2">
                          <Check ok={p.used}>{p.used ? "有" : "尚未"}</Check>
                        </td>
                        <td className="px-3 py-2 tabular-nums">{p.threads}</td>
                        <td className="px-3 py-2 tabular-nums">{p.turns}</td>
                        <td className="px-3 py-2 tabular-nums">{p.more_hints}</td>
                        <td className="px-3 py-2 tabular-nums">{p.gated}</td>
                        <td className="px-3 py-2">
                          <TierBar p={p} />
                        </td>
                        <td className="px-3 py-2 tabular-nums">{fmtPct(p.resolve_rate)}</td>
                        <td className="px-3 py-2 tabular-nums">{p.rewritten}</td>
                        <td className="px-3 py-2 tabular-nums">
                          {p.feedback_up}／{p.feedback_down}
                        </td>
                        <td className="px-3 py-2">
                          {p.reflection ? (
                            <Badge tone={p.reflection.in_range ? "success" : "warning"}>
                              v{p.reflection.version}・{p.reflection.cjk_chars} 字＋{p.reflection.en_words} 詞
                            </Badge>
                          ) : (
                            <Badge>未寫</Badge>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          <Check ok={p.bench_questions >= 2}>{p.bench_questions}</Check>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </>
        )}
      </div>
    </div>
  );
}
