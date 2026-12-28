import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { useMap, type MapOverview, type TopicStatus } from "@/api/agent";
import { STATUS_STYLE } from "@/components/TopicStatusTag";
import { ErrorBox, Spinner } from "@/components/ui/primitives";
import { TOPIC_STATUS_LABEL } from "@/i18n/agent";
import { useWidth } from "@/lib/useWidth";
import { cn } from "@/lib/utils";

import { nextTopic, phaseProgress } from "./layout";
import { RoadMap, StationContent } from "./RoadMap";

/** 圖例兼篩選：點一下只突顯這個狀態的主題。 */
function Legend({
  map,
  value,
  onChange,
}: {
  map: MapOverview;
  value: TopicStatus | null;
  onChange: (s: TopicStatus | null) => void;
}) {
  return (
    <div role="group" aria-label="依狀態篩選" className="flex flex-wrap gap-1">
      {map.statuses.map(({ id }) => {
        const { icon: Icon, text } = STATUS_STYLE[id];
        const n = map.topics.filter((t) => t.status === id).length;
        const on = value === id;
        return (
          <button
            key={id}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? null : id)}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[13px]",
              on ? "border-ink bg-surface font-medium text-ink" : "border-transparent text-ink-2 hover:bg-surface",
            )}
          >
            <Icon className={cn("h-4 w-4", text)} aria-hidden />
            {TOPIC_STATUS_LABEL[id]}
            <span className="tabular-nums text-ink-3">{n}</span>
          </button>
        );
      })}
    </div>
  );
}

/** 窄螢幕：同樣的內容改成依階段排列的清單。 */
function TopicList({ map, filter }: { map: MapOverview; filter: TopicStatus | null }) {
  return (
    <div className="space-y-6 px-4 pb-8">
      {map.phases.map((p, i) => {
        const topics = map.topics.filter((t) => t.phase === p.id && (!filter || t.status === filter));
        const { done, total } = phaseProgress(map.topics, p.id);
        if (!topics.length) return null;
        return (
          <section key={p.id} aria-label={p.label}>
            <h2 className="mb-1 font-semibold text-ink">
              {i + 1}. {p.label}
              <span className="ml-2 text-[13px] font-normal tabular-nums text-ink-3">
                {done}／{total}
              </span>
            </h2>
            <ul className="space-y-1">
              {topics.map((t) => (
                <li key={t.id}>
                  <StationContent topic={t} current={t.id === map.recent_topic} />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

export function MapPage() {
  const q = useMap();
  const [filter, setFilter] = useState<TopicStatus | null>(null);
  const [ref, width] = useWidth();
  const map = q.data;
  const next = map && nextTopic(map.topics);
  const started = map?.topics.some((t) => t.status !== "not_started");
  return (
    <div ref={ref} className="flex h-full flex-col overflow-y-auto">
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3 px-4 pb-3 pt-5 md:px-8">
        <div>
          <h1 className="text-xl font-semibold text-ink">學習地圖</h1>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink-2">
            {started
              ? "每個主題是一站，點進去看你的便利貼。"
              : "和助教對話後，你的想法、嘗試和收到的提示會貼到對應的主題。也可以先點進主題，自己寫便利貼。"}
          </p>
        </div>
        {started && next && (
          <Link
            to={`/map/${next.id}`}
            className="inline-flex items-center gap-1.5 text-sm font-medium text-accent-strong hover:underline"
          >
            {next.status === "not_started" ? "下一個主題" : "接著處理"}：{next.title}
            <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        )}
      </div>
      {q.isLoading && <Spinner className="px-8" />}
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} className="mx-8" />
      {map && (
        <>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-3 pb-2 md:px-6">
            <Legend map={map} value={filter} onChange={setFilter} />
            {map.related.length > 0 && width >= 860 && (
              <span className="flex items-center gap-2 text-[13px] text-ink-3">
                <span className="w-7 border-t-[1.5px] border-dotted border-ink-3" aria-hidden />
                在同一題裡一起談過
              </span>
            )}
          </div>
          {width >= 860 ? (
            <div className="min-h-[640px] flex-1">
              <RoadMap map={map} filter={filter} />
            </div>
          ) : (
            width > 0 && <TopicList map={map} filter={filter} />
          )}
        </>
      )}
    </div>
  );
}
