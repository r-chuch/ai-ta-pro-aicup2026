import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/** 點按鈕展開的小面板：點外面或按 Esc 關閉，關閉後焦點回到按鈕。 */
export function Popover({
  label,
  trigger,
  triggerClass,
  className,
  children,
}: {
  label: string;
  trigger: ReactNode;
  triggerClass?: string;
  className?: string;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const buttonId = useId();
  const close = useCallback(() => {
    setOpen(false);
    document.getElementById(buttonId)?.focus();
  }, [buttonId]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, close]);
  return (
    <div ref={root} className="relative">
      <button
        id={buttonId}
        type="button"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((v) => !v)}
        className={triggerClass}
      >
        {trigger}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={label}
          className={cn(
            "absolute right-0 top-full z-50 mt-1.5 rounded-lg border border-line bg-surface p-3 shadow-lg",
            className,
          )}
        >
          {children(close)}
        </div>
      )}
    </div>
  );
}
