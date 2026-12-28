import {
  BaseEdge,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type EdgeProps,
  type EdgeTypes,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import { useMemo } from "react";
import { Link } from "react-router";

import type { MapOverview, MapTopic, NoteType, TopicStatus } from "@/api/agent";
import { NOTE_MARK } from "@/components/NoteTag";
import { STATUS_STYLE } from "@/components/TopicStatusTag";
import { NOTE_LABEL, TOPIC_STATUS_LABEL } from "@/i18n/agent";
import { cn } from "@/lib/utils";

import { layoutStations, phaseProgress, relationPath, COL_W, STATION_W } from "./layout";

import "@xyflow/react/dist/base.css";

const NOTE_TYPES = Object.keys(NOTE_LABEL) as NoteType[];
/** 站點圓圈的中心：路線從這裡經過 */
const DOT = 17;
const dotHandle = { left: DOT, opacity: 0, pointerEvents: "none" } as const;

/** 便利貼張數：每種一個小色塊，滑過去或用螢幕閱讀器可以知道各有幾張。 */
export function NoteCounts({ counts }: { counts: MapTopic["counts"] }) {
  const some = NOTE_TYPES.filter((t) => counts[t] > 0);
  if (!some.length) return null;
  const text = some.map((t) => `${NOTE_LABEL[t]} ${counts[t]}`).join("、");
  return (
    <span className="flex items-center gap-1" title={text}>
      <span className="sr-only">便利貼：{text}</span>
      {some.map((t) => (
        <span key={t} className="flex items-center gap-0.5 text-[11px] tabular-nums text-ink-2" aria-hidden>
          <span className={cn("h-2 w-2 rounded-[2px]", NOTE_MARK[t])} />
          {counts[t]}
        </span>
      ))}
    </span>
  );
}

export function StationContent({ topic, current }: { topic: MapTopic; current: boolean }) {
  const { icon: Icon, text } = STATUS_STYLE[topic.status];
  const idle = topic.status === "not_started";
  return (
    <Link
      to={`/map/${topic.id}`}
      className={cn(
        "nopan nodrag pointer-events-auto group flex w-full items-start gap-2.5 rounded-lg py-1.5 pl-1 pr-2 hover:bg-surface",
        current && "bg-surface shadow-xs ring-1 ring-accent/35",
      )}
    >
      <span className="grid h-[26px] w-[26px] shrink-0 place-items-center rounded-full bg-canvas">
        <Icon className={cn("h-[22px] w-[22px] bg-canvas", text)} aria-hidden />
      </span>
      <span className="min-w-0 pt-px">
        <span
          className={cn(
            "block truncate text-[15px] leading-snug group-hover:text-accent-strong",
            idle ? "text-ink-2" : "font-medium text-ink",
          )}
        >
          {topic.title}
        </span>
        <span className="mt-0.5 flex items-center gap-2">
          <span className={cn("text-xs", text)}>{TOPIC_STATUS_LABEL[topic.status]}</span>
          <NoteCounts counts={topic.counts} />
        </span>
      </span>
    </Link>
  );
}

type StationNode = Node<{ topic: MapTopic; current: boolean; dim: boolean }, "station">;
type PhaseNode = Node<{ n: number; label: string; done: number; total: number }, "phase">;

function StationView({ data }: NodeProps<StationNode>) {
  return (
    <div style={{ width: STATION_W }} className={cn("transition-opacity", data.dim && "opacity-30")}>
      <Handle type="target" position={Position.Top} style={{ ...dotHandle, top: 6 }} isConnectable={false} />
      <StationContent topic={data.topic} current={data.current} />
      <Handle type="source" position={Position.Bottom} style={{ ...dotHandle, bottom: "auto", top: 32 }} isConnectable={false} />
    </div>
  );
}

function PhaseView({ data }: NodeProps<PhaseNode>) {
  return (
    <div style={{ width: STATION_W }} className="flex items-center pl-px">
      <Handle type="target" position={Position.Left} id="in" style={{ left: 0, top: 16, opacity: 0 }} isConnectable={false} />
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-ink text-sm font-semibold text-white">
        {data.n}
      </span>
      <span className="bg-canvas pl-2.5 pr-2 text-base font-semibold text-ink">
        {data.label}
        <span className="ml-2 text-[13px] font-normal tabular-nums text-ink-3">
          {data.done}／{data.total}
        </span>
      </span>
      <Handle type="source" position={Position.Right} id="out" style={{ left: 32, top: 16, right: "auto", opacity: 0 }} isConnectable={false} />
      <Handle type="source" position={Position.Bottom} id="down" style={{ ...dotHandle, bottom: 0 }} isConnectable={false} />
    </div>
  );
}

type RelationEdge = Edge<{ path: string }, "relation">;

function RelationView({ id, data }: EdgeProps<RelationEdge>) {
  return (
    <BaseEdge
      id={id}
      path={data?.path ?? ""}
      style={{ stroke: "var(--color-ink-3)", strokeWidth: 1.5, strokeDasharray: "2 5", strokeLinecap: "round", strokeLinejoin: "round" }}
    />
  );
}

const edgeTypes: EdgeTypes = { relation: RelationView };
const nodeTypes: NodeTypes = { station: StationView, phase: PhaseView };

/** 路線圖：五個階段由左到右，每個主題是一站。位置固定，由程式排好。 */
export function RoadMap({ map, filter }: { map: MapOverview; filter: TopicStatus | null }) {
  const { nodes, edges } = useMemo(() => {
    const stations = layoutStations(map);
    const phaseNodes: PhaseNode[] = map.phases.map((p, i) => ({
      id: `phase-${p.id}`,
      type: "phase",
      position: { x: i * COL_W, y: 0 },
      data: { n: i + 1, label: p.label, ...phaseProgress(map.topics, p.id) },
      zIndex: 1,
    }));
    const stationNodes: StationNode[] = stations.map(({ topic, x, y }) => ({
      id: topic.id,
      type: "station",
      position: { x, y },
      data: { topic, current: topic.id === map.recent_topic, dim: !!filter && topic.status !== filter },
      zIndex: 1,
    }));
    const edges: Edge[] = [];
    const base = { type: "straight", focusable: false, selectable: false } as const;
    map.phases.forEach((p, i) => {
      const next = map.phases[i + 1];
      if (next)
        edges.push({
          ...base,
          id: `trunk-${p.id}`,
          source: `phase-${p.id}`,
          sourceHandle: "out",
          target: `phase-${next.id}`,
          targetHandle: "in",
          style: { stroke: "var(--color-ink)", strokeWidth: 3 },
        });
      stations
        .filter((s) => s.topic.phase === p.id)
        .forEach((s, row, list) =>
          edges.push({
            ...base,
            id: `line-${s.topic.id}`,
            source: row ? list[row - 1]!.topic.id : `phase-${p.id}`,
            sourceHandle: row ? null : "down",
            target: s.topic.id,
            style: { stroke: STATUS_STYLE[s.topic.status].line, strokeWidth: 3 },
          }),
        );
    });
    const at = new Map(stations.map((s) => [s.topic.id, s]));
    for (const r of map.related) {
      const a = at.get(r.from);
      const b = at.get(r.to);
      if (a && b)
        edges.push({
          id: `rel-${r.from}-${r.to}`,
          type: "relation",
          source: r.from,
          target: r.to,
          focusable: false,
          selectable: false,
          data: { path: relationPath(a, b) },
        });
    }
    return { nodes: [...phaseNodes, ...stationNodes], edges };
  }, [map, filter]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      fitView
      fitViewOptions={{ padding: 0.04, maxZoom: 1.15 }}
      minZoom={0.4}
      maxZoom={1.6}
      nodesDraggable={false}
      nodesConnectable={false}
      nodesFocusable={false}
      elementsSelectable={false}
      zoomOnScroll={false}
      preventScrolling={false}
      zoomOnDoubleClick={false}
      aria-label="學習路線圖"
    />
  );
}
