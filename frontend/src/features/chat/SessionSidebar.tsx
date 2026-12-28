import { Archive, ArchiveRestore, MessageSquarePlus } from "lucide-react";

import { useCreateSession, usePatchSession, useSession, useSessions } from "@/api/hooks";
import type { Thread } from "@/api/types";
import { Badge, Button, ErrorBox, Spinner } from "@/components/ui/primitives";
import { PHASE_LABEL, TIER_LABEL, t } from "@/i18n/zh-TW";
import { useUI } from "@/stores/ui";
import { cn, fmtTime } from "@/lib/utils";

const STATUS: Record<Thread["status"], { label: string; tone: "accent" | "success" | "neutral" }> = {
  open: { label: "進行中", tone: "accent" },
  resolved: { label: "已解決", tone: "success" },
  abandoned: { label: "已結束", tone: "neutral" },
};

/**
 * 工作階段與問題串列表。寬螢幕固定在左邊；窄螢幕放進抽屜，選好之後呼叫 onPicked 關閉抽屜。
 * 工作階段不能刪除，只能封存（隱藏）。
 */
export function SessionSidebar({ className, onPicked }: { className?: string; onPicked?: () => void }) {
  const { sessionId, threadId, setSession, setThread, showArchived, toggleArchived } = useUI();
  const sessions = useSessions(showArchived);
  const detail = useSession(sessionId);
  const create = useCreateSession();
  const patch = usePatchSession();

  const newSession = () =>
    create.mutate(
      { title: "", phase: detail.data?.current_phase ?? "task" },
      {
        onSuccess: (s) => {
          setSession(s.id);
          onPicked?.();
        },
      },
    );

  return (
    <aside className={cn("w-72 shrink-0 flex-col border-r border-line bg-surface", className)}>
      <div className="flex items-center gap-2 border-b border-line p-3">
        <Button className="flex-1 justify-center" onClick={newSession} loading={create.isPending}>
          <MessageSquarePlus className="h-4 w-4" aria-hidden />
          {t.chat.newSession}
        </Button>
      </div>
      <nav aria-label={t.chat.sessions} className="min-h-0 flex-1 overflow-y-auto p-2">
        <div className="flex items-center justify-between px-1 pb-1">
          <h2 className="text-xs font-semibold text-ink-3">{t.chat.sessions}</h2>
          <button
            type="button"
            className="rounded px-1.5 py-1 text-xs text-ink-3 hover:bg-surface-2 hover:text-ink"
            onClick={toggleArchived}
            aria-pressed={showArchived}
          >
            {showArchived ? "隱藏封存" : "顯示封存"}
          </button>
        </div>
        {sessions.isLoading && <Spinner className="px-2 py-3" />}
        <ErrorBox error={sessions.error} onRetry={() => void sessions.refetch()} />
        {sessions.data?.length === 0 && (
          <p className="px-2 py-3 text-sm leading-relaxed text-ink-3">{t.chat.noSession}</p>
        )}
        <ul className="space-y-0.5">
          {sessions.data?.map((s) => (
            <li key={s.id}>
              <button
                type="button"
                onClick={() => setSession(s.id)}
                aria-current={s.id === sessionId ? "true" : undefined}
                className={cn(
                  "w-full rounded-md px-2.5 py-2 text-left transition-colors",
                  s.id === sessionId ? "bg-accent-soft" : "hover:bg-surface-2",
                )}
              >
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-medium text-ink">{s.title || "未命名工作階段"}</span>
                  {s.archived && <Badge>{t.chat.archived}</Badge>}
                </div>
                <div className="mt-0.5 text-xs text-ink-3">
                  {PHASE_LABEL[s.current_phase]}・{fmtTime(s.created_at)}
                </div>
              </button>
              {s.id === sessionId && detail.data && (
                <ul className="mb-2 ml-3 mt-1 space-y-0.5 border-l border-line pl-2">
                  {detail.data.threads.length === 0 && (
                    <li className="px-2 py-1.5 text-xs text-ink-3">還沒有問題：在右邊寫下第一個問題</li>
                  )}
                  {detail.data.threads.map((th) => {
                    const tier = (th.max_tier ?? th.current_tier) as 1 | 2 | 3;
                    return (
                      <li key={th.id}>
                        <button
                          type="button"
                          onClick={() => {
                            setThread(th.id);
                            onPicked?.();
                          }}
                          aria-current={th.id === threadId ? "true" : undefined}
                          className={cn(
                            "w-full rounded px-2 py-1.5 text-left transition-colors",
                            th.id === threadId ? "bg-surface-2" : "hover:bg-surface-2",
                          )}
                        >
                          <div className="line-clamp-2 text-[13px] leading-snug text-ink">{th.title}</div>
                          <div className="mt-1 flex items-center gap-1.5">
                            <Badge tone={STATUS[th.status].tone}>{STATUS[th.status].label}</Badge>
                            <span
                              className="text-[11px] text-ink-3"
                              title={`最高到第 ${tier} 層：${TIER_LABEL[tier]}`}
                            >
                              Tier {tier}・{th.turn_count ?? 0} 輪
                            </span>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                  <li>
                    <button
                      type="button"
                      className="mt-1 flex items-center gap-1 rounded px-2 py-1 text-xs text-ink-3 hover:bg-surface-2 hover:text-ink"
                      onClick={() => patch.mutate({ id: s.id, archived: !s.archived })}
                      title="工作階段不能刪除，只能封存（隱藏）"
                    >
                      {s.archived ? (
                        <ArchiveRestore className="h-3.5 w-3.5" aria-hidden />
                      ) : (
                        <Archive className="h-3.5 w-3.5" aria-hidden />
                      )}
                      {s.archived ? t.chat.unarchive : t.chat.archive}
                    </button>
                  </li>
                </ul>
              )}
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}
