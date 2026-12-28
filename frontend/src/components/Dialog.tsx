import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";

import { Button } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

/** 原生 dialog：焦點會留在裡面，按 Esc 關閉。 */
export function Dialog({
  open,
  title,
  onClose,
  className,
  children,
}: {
  open: boolean;
  title: ReactNode;
  onClose: () => void;
  className?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className={cn(
        "m-auto w-[min(480px,92vw)] rounded-xl border border-line bg-surface p-0 text-ink shadow-xl backdrop:bg-black/30",
        className,
      )}
    >
      {open && (
        <>
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
            <h2 className="font-semibold">{title}</h2>
            <Button size="icon" variant="ghost" onClick={onClose} aria-label="關閉">
              <X className="h-4 w-4" />
            </Button>
          </div>
          <div className="px-4 py-4">{children}</div>
        </>
      )}
    </dialog>
  );
}
