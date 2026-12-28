import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

const dtf = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dtf.format(new Date(iso));
}

export function fmtPct(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;
}

export function shortHash(h: string | null | undefined, n = 12): string {
  return h ? `${h.slice(0, n)}…` : "—";
}

/** 與後端 services/reflection.count_words 相同的計法：中文以字計、英文以單字計（數字算一個英文單字）。 */
export function countWords(text: string): { cjk: number; en: number } {
  const cjk = text.match(/[㐀-䶿一-鿿豈-﫿]/g)?.length ?? 0;
  const en = text.match(/[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?/g)?.length ?? 0;
  return { cjk, en };
}

const PUNCT = /[\p{P}\p{S}]/u;
const TOUCHES_TEXT = (c: string | undefined) => !!c && !/\s/.test(c) && !PUNCT.test(c);

/**
 * 中文標點緊貼 ** 時（「**真的很少？**你數過了嗎」），CommonMark 不會當成粗體，畫面上會露出星號。
 * 在粗體外側補一個空格就能正常顯示；程式碼區塊與行內程式碼不處理。
 */
export function fixCjkBold(text: string): string {
  let fenced = false;
  return text
    .split("\n")
    .map((line) => {
      if (/^\s*(```|~~~)/.test(line)) {
        fenced = !fenced;
        return line;
      }
      if (fenced) return line;
      return line.replace(/`[^`]*`|\*\*(?=[^\s*])([^*]*[^\s*])\*\*/g, (m, inner: string | undefined, at: number) => {
        if (inner === undefined) return m;
        const pre = PUNCT.test(inner.charAt(0)) && TOUCHES_TEXT(line[at - 1]) ? " " : "";
        const post = PUNCT.test(inner.slice(-1)) && TOUCHES_TEXT(line[at + m.length]) ? " " : "";
        return pre + m + post;
      });
    })
    .join("\n");
}
