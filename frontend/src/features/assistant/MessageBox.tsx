import { ArrowUp } from "lucide-react";
import { useLayoutEffect, useRef, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/primitives";
import { useUI } from "@/stores/ui";

const MAX_HEIGHT = 220;

/** 唯一的輸入框：自動長高，Enter 送出，Shift＋Enter 換行。注音選字時的 Enter 不會送出。 */
export function MessageBox({
  busy,
  placeholder,
  onSend,
  autoFocus,
}: {
  busy: boolean;
  placeholder: string;
  onSend: (text: string) => void;
  autoFocus?: boolean;
}) {
  const { chatDraft, setChatDraft } = useUI();
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(MAX_HEIGHT, el.scrollHeight)}px`;
  }, [chatDraft]);

  const submit = () => {
    const text = chatDraft.trim();
    if (text && !busy) onSend(text);
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    submit();
  };
  return (
    <form
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        submit();
      }}
      className="flex items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 shadow-xs focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/25"
    >
      <textarea
        id="message-box"
        ref={ref}
        rows={1}
        value={chatDraft}
        maxLength={4000}
        autoFocus={autoFocus}
        aria-label="給助教的訊息"
        placeholder={placeholder}
        onChange={(e) => setChatDraft(e.target.value)}
        onKeyDown={onKey}
        className="min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 leading-relaxed text-ink placeholder:text-ink-3 focus:outline-none"
      />
      <Button type="submit" className="rounded-xl" disabled={busy || !chatDraft.trim()}>
        <ArrowUp className="h-4 w-4" aria-hidden />
        送出
      </Button>
    </form>
  );
}
