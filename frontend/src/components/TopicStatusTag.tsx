import { CircleCheck, CircleDashed, CircleDot, CircleStar, LifeBuoy, type LucideIcon } from "lucide-react";

import type { TopicStatus } from "@/api/agent";
import { TOPIC_STATUS_LABEL } from "@/i18n/agent";
import { cn } from "@/lib/utils";

/** 主題狀態的圖示與顏色：形狀不同，不只靠顏色分辨。 */
export const STATUS_STYLE: Record<TopicStatus, { icon: LucideIcon; text: string; line: string }> = {
  not_started: { icon: CircleDashed, text: "text-ink-3", line: "var(--color-line)" },
  exploring: { icon: CircleDot, text: "text-info", line: "var(--color-info)" },
  needs_help: { icon: LifeBuoy, text: "text-warning", line: "var(--color-warning)" },
  resolved: { icon: CircleCheck, text: "text-success", line: "var(--color-success)" },
  reflected: { icon: CircleStar, text: "text-note-reflection-mark", line: "var(--color-note-reflection-mark)" },
};

export function TopicStatusTag({ status, className }: { status: TopicStatus; className?: string }) {
  const { icon: Icon, text } = STATUS_STYLE[status];
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-1 text-[13px] font-medium", text, className)}>
      <Icon className="h-4 w-4" aria-hidden />
      {TOPIC_STATUS_LABEL[status]}
    </span>
  );
}
