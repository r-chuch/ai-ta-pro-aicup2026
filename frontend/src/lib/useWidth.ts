import { useCallback, useRef, useState } from "react";

/** 元素目前的寬度；第一次量到之前是 0。用 callback ref，資料載入後才出現的元素也量得到。 */
export function useWidth() {
  const [width, setWidth] = useState(0);
  const observer = useRef<ResizeObserver | null>(null);
  const ref = useCallback((el: HTMLElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!el) return;
    observer.current = new ResizeObserver(([e]) => e && setWidth(Math.round(e.contentRect.width)));
    observer.current.observe(el);
  }, []);
  return [ref, width] as const;
}
