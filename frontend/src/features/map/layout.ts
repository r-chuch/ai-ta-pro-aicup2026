// 學習地圖的排版：站點位置、便利貼位置、箭頭要接在哪一邊。純函式，由程式決定，不交給模型。
import type { MapOverview, MapTopic, Note, TopicStatus } from "@/api/agent";
import type { Phase } from "@/api/types";

// ---- 路線圖 ----

export const COL_W = 232;
export const ROW_H = 84;
export const HEAD_H = 76;

export interface Station {
  topic: MapTopic;
  col: number;
  row: number;
  x: number;
  y: number;
}

/** 每個階段一欄，欄內的主題由上往下排。 */
export function layoutStations(map: Pick<MapOverview, "phases" | "topics">): Station[] {
  return map.phases.flatMap((p, col) =>
    map.topics
      .filter((t) => t.phase === p.id)
      .sort((a, b) => a.order - b.order)
      .map((topic, row) => ({ topic, col, row, x: col * COL_W, y: HEAD_H + row * ROW_H })),
  );
}

/** 站點內容的寬度與圓圈中心的高度（和 RoadMap 的樣式一致） */
export const STATION_W = COL_W - 20;
const DOT_Y = 19;

/**
 * 相關主題的虛線：走欄與欄之間的空隙，跨欄時走列與列之間的空隙，不會壓到其他主題的文字。
 */
export function relationPath(p: Pick<Station, "x" | "y" | "col">, q: Pick<Station, "x" | "y" | "col">): string {
  const [a, b] = p.col <= q.col ? [p, q] : [q, p];
  const ya = a.y + DOT_Y;
  const yb = b.y + DOT_Y;
  const lane = a.x + STATION_W + 2;
  if (a.col === b.col) return `M ${a.x + STATION_W - 8} ${ya} H ${lane + 6} V ${yb} H ${b.x + STATION_W - 8}`;
  const end = `H ${b.x - 10} V ${yb} H ${b.x + 2}`;
  if (b.col - a.col === 1) return `M ${a.x + STATION_W - 24} ${ya} ${end}`;
  return `M ${a.x + STATION_W - 24} ${ya} H ${lane} V ${a.y - 14} ${end}`;
}

const DONE: TopicStatus[] = ["resolved", "reflected"];
export const isDone = (s: TopicStatus) => DONE.includes(s);

export function phaseProgress(topics: MapTopic[], phase: Phase): { done: number; total: number } {
  const mine = topics.filter((t) => t.phase === phase);
  return { done: mine.filter((t) => isDone(t.status)).length, total: mine.length };
}

/** 接下來看哪一個：先看需要協助的，再看最近還沒解決的問題。都沒有就從第一個未開始的主題開始。 */
export function nextTopic(topics: MapTopic[]): MapTopic | null {
  const byRecent = (a: MapTopic, b: MapTopic) => (b.last_at ?? "").localeCompare(a.last_at ?? "");
  const pick = (s: TopicStatus) => topics.filter((t) => t.status === s).sort(byRecent);
  // 只查過一次文件的主題也算探索中，但沒有還沒解決的問題，排在後面
  const exploring = pick("exploring");
  return pick("needs_help")[0] ?? exploring.find((t) => t.open_threads > 0) ?? topics.find((t) => t.status === "not_started") ?? null;
}

// ---- 便利貼牆 ----

export const NOTE_W = 208;
export const NOTE_H = 150;
export const GAP_X = 56;
export const GAP_Y = 44;

export interface PlacedNote {
  note: Note;
  x: number;
  y: number;
}

/**
 * 依時間排成來回的路線：第一列由左到右，第二列由右到左，前後兩張永遠相鄰，箭頭才不會交叉。
 * 學生拖曳過的便利貼用他放的位置，其他的位置不受影響。
 */
export function layoutNotes(notes: Note[], cols: number): PlacedNote[] {
  const n = Math.max(1, cols);
  return [...notes]
    .sort((a, b) => a.created_at.localeCompare(b.created_at))
    .map((note, i) => {
      if (note.x !== null && note.y !== null) return { note, x: note.x, y: note.y };
      const row = Math.floor(i / n);
      const col = row % 2 === 0 ? i % n : n - 1 - (i % n);
      return { note, x: col * (NOTE_W + GAP_X), y: row * (NOTE_H + GAP_Y) };
    });
}

/** 畫布寬度放得下幾欄。 */
export const columnsFor = (width: number) => Math.max(2, Math.min(5, Math.floor((width + GAP_X - 48) / (NOTE_W + GAP_X))));

export type Side = "left" | "right" | "top" | "bottom";

/** 箭頭從哪一邊出去、接到哪一邊：看兩張便利貼的相對位置。 */
export function sides(a: { x: number; y: number }, b: { x: number; y: number }): [Side, Side] {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  if (Math.abs(dx) / NOTE_W >= Math.abs(dy) / NOTE_H) return dx >= 0 ? ["right", "left"] : ["left", "right"];
  return dy >= 0 ? ["bottom", "top"] : ["top", "bottom"];
}
