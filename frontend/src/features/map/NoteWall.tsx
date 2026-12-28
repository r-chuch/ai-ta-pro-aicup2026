import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useNodesState,
  type Edge,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react";
import { MessagesSquare, Pencil } from "lucide-react";
import { useEffect, useMemo } from "react";
import { Link } from "react-router";

import { useUpdateNote, type Note, type TopicDetail } from "@/api/agent";
import { NOTE_PAPER, NoteTag } from "@/components/NoteTag";
import { cn, fmtTime } from "@/lib/utils";

import { layoutNotes, NOTE_H, NOTE_W, sides, type Side } from "./layout";

import "@xyflow/react/dist/base.css";

type NoteNode = Node<{ note: Note; related: string[]; onEdit: (n: Note) => void }, "note">;

const SIDE: Record<Side, Position> = {
  left: Position.Left,
  right: Position.Right,
  top: Position.Top,
  bottom: Position.Bottom,
};

/** 便利貼本身，牆上和手機清單共用。 */
export function NotePaper({
  note,
  related = [],
  onEdit,
  className,
}: {
  note: Note;
  related?: string[];
  onEdit: (n: Note) => void;
  className?: string;
}) {
  const btn = "nodrag rounded p-1 opacity-60 hover:bg-black/5 hover:opacity-100 focus-visible:opacity-100";
  return (
    <article
      className={cn("flex flex-col rounded-[3px] px-3 pb-1.5 pt-2.5 shadow-note", NOTE_PAPER[note.type], note.hidden && "opacity-50", className)}
    >
      <NoteTag type={note.type} tier={note.tier} />
      <p className="mt-1 line-clamp-4 flex-1 text-[13.5px] leading-relaxed [overflow-wrap:anywhere]" title={note.text}>
        {note.text}
      </p>
      {related.length > 0 && <p className="truncate text-[11px]">也和「{related.join("、")}」有關</p>}
      <div className="-mx-1 flex items-center justify-between">
        <time dateTime={note.created_at} className="px-1 text-[11px] opacity-80">
          {note.hidden ? "已隱藏" : fmtTime(note.created_at)}
        </time>
        <span className="flex">
          {note.session_id && (
            <Link
              to={`/c/${note.session_id}${note.turn_id ? `?turn=${note.turn_id}` : ""}`}
              className={btn}
              aria-label="看當時的對話"
              title="看當時的對話"
            >
              <MessagesSquare className="h-3.5 w-3.5" aria-hidden />
            </Link>
          )}
          <button type="button" className={btn} aria-label="編輯便利貼" title="編輯" onClick={() => onEdit(note)}>
            <Pencil className="h-3.5 w-3.5" aria-hidden />
          </button>
        </span>
      </div>
    </article>
  );
}

function NoteView({ data }: NodeProps<NoteNode>) {
  return (
    <div style={{ width: NOTE_W, height: NOTE_H }}>
      {(Object.keys(SIDE) as Side[]).map((s) => (
        <span key={s}>
          <Handle id={`in-${s}`} type="target" position={SIDE[s]} style={{ opacity: 0 }} isConnectable={false} />
          <Handle id={`out-${s}`} type="source" position={SIDE[s]} style={{ opacity: 0 }} isConnectable={false} />
        </span>
      ))}
      <NotePaper note={data.note} related={data.related} onEdit={data.onEdit} className="h-full" />
    </div>
  );
}

const nodeTypes: NodeTypes = { note: NoteView };

/** 便利貼牆：依時間排好，箭頭是前後關係。拖曳之後會記住位置。 */
export function NoteWall({
  topic,
  notes,
  cols,
  onEdit,
}: {
  topic: TopicDetail;
  notes: Note[];
  cols: number;
  onEdit: (n: Note) => void;
}) {
  const update = useUpdateNote();
  const placed = useMemo<NoteNode[]>(
    () =>
      layoutNotes(notes, cols).map(({ note, x, y }) => ({
        id: note.id,
        type: "note",
        position: { x, y },
        data: {
          note,
          onEdit,
          related: topic.related.filter((r) => r.note_id === note.id).map((r) => r.other_topic),
        },
      })),
    [notes, cols, topic.related, onEdit],
  );
  const [nodes, setNodes, onNodesChange] = useNodesState<NoteNode>(placed);
  useEffect(() => setNodes(placed), [placed, setNodes]);

  const edges = useMemo<Edge[]>(() => {
    const at = new Map(nodes.map((n) => [n.id, n.position]));
    return topic.links.flatMap((l) => {
      const a = at.get(l.from);
      const b = at.get(l.to);
      if (!a || !b) return [];
      const [from, to] = sides(a, b);
      return {
        id: `${l.from}-${l.to}`,
        source: l.from,
        sourceHandle: `out-${from}`,
        target: l.to,
        targetHandle: `in-${to}`,
        type: "smoothstep",
        focusable: false,
        selectable: false,
        markerEnd: { type: MarkerType.ArrowClosed, color: "var(--color-ink-3)", width: 16, height: 16 },
        style: { stroke: "var(--color-ink-3)", strokeWidth: 1.5 },
      };
    });
  }, [nodes, topic.links]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodesChange={onNodesChange}
      onNodeDragStop={(_, n) =>
        update.mutate({ id: n.id, x: Math.round(n.position.x), y: Math.round(n.position.y) })
      }
      onNodeDoubleClick={(_, n) => onEdit(n.data.note)}
      defaultViewport={{ x: 32, y: 32, zoom: 1 }}
      fitViewOptions={{ padding: 0.08, maxZoom: 1 }}
      minZoom={0.35}
      maxZoom={1.5}
      nodesConnectable={false}
      nodesFocusable={false}
      panOnScroll
      zoomOnDoubleClick={false}
      deleteKeyCode={null}
      aria-label="便利貼牆"
    >
      <Background gap={24} size={1.4} color="#dcdfe3" />
      <Controls showInteractive={false} aria-label="縮放" />
    </ReactFlow>
  );
}
