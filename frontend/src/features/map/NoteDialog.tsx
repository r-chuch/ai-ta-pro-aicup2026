import { Eye, EyeOff, MessagesSquare } from "lucide-react";
import { useId, useState } from "react";
import { Link } from "react-router";

import { useAddNote, useMap, useUpdateNote, type Note, type NoteType } from "@/api/agent";
import { Dialog } from "@/components/Dialog";
import { NOTE_PAPER, NoteTag } from "@/components/NoteTag";
import { Button, ErrorBox, Label, Select, Textarea } from "@/components/ui/primitives";
import { NOTE_LABEL, NOTE_PLACEHOLDER, STUDENT_NOTE_TYPES } from "@/i18n/agent";
import { cn, fmtTime } from "@/lib/utils";

/** 有 note 是編輯；只有 topicId 是寫新的。 */
export type NoteDialogTarget = { note: Note } | { topicId: string };

const MAX = 500;

function TypePicker({ value, onChange }: { value: NoteType; onChange: (t: NoteType) => void }) {
  return (
    <div role="radiogroup" aria-label="種類" className="grid grid-cols-4 gap-2">
      {STUDENT_NOTE_TYPES.map((t) => (
        <button
          key={t}
          type="button"
          role="radio"
          aria-checked={value === t}
          onClick={() => onChange(t)}
          className={cn(
            "rounded-md px-2 py-1.5 text-sm",
            NOTE_PAPER[t],
            value === t ? "font-semibold ring-2 ring-accent ring-offset-1" : "opacity-75 hover:opacity-100",
          )}
        >
          {NOTE_LABEL[t]}
        </button>
      ))}
    </div>
  );
}

function NoteForm({ target, onClose }: { target: NoteDialogTarget; onClose: () => void }) {
  const note = "note" in target ? target.note : null;
  const map = useMap();
  const add = useAddNote();
  const update = useUpdateNote();
  const [type, setType] = useState<NoteType>(note?.type ?? "reflection");
  const [text, setText] = useState(note?.text ?? "");
  const [topicId, setTopicId] = useState(note?.topic_id ?? ("topicId" in target ? target.topicId : ""));
  const textId = useId();
  const topicSelect = useId();
  const hint = note?.type === "hint";
  const busy = add.isPending || update.isPending;

  const save = () => {
    if (note) {
      update.mutate(
        { id: note.id, text: text.trim(), topic_id: topicId, ...(hint ? {} : { type }) },
        { onSuccess: onClose },
      );
    } else {
      add.mutate({ topic_id: topicId, type, text: text.trim() }, { onSuccess: onClose });
    }
  };
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim() && !busy) save();
      }}
    >
      {hint ? <NoteTag type="hint" tier={note.tier} /> : <TypePicker value={type} onChange={setType} />}
      <div>
        <Label htmlFor={textId}>內容</Label>
        <Textarea
          id={textId}
          autoFocus
          rows={5}
          maxLength={MAX}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={type === "hint" ? "" : NOTE_PLACEHOLDER[type]}
        />
      </div>
      <div>
        <Label htmlFor={topicSelect}>貼在哪個主題</Label>
        <Select id={topicSelect} value={topicId} onChange={(e) => setTopicId(e.target.value)}>
          {map.data?.phases.map((p) => (
            <optgroup key={p.id} label={p.label}>
              {map.data.topics
                .filter((t) => t.phase === p.id)
                .map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title}
                  </option>
                ))}
            </optgroup>
          ))}
        </Select>
      </div>
      {note && (
        <p className="text-[13px] text-ink-3">
          {note.source === "auto" ? "對話中自動記下" : "你自己寫的"}・{fmtTime(note.created_at)}
          {note.edited && "・改過內容"}
        </p>
      )}
      <ErrorBox error={add.error ?? update.error} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" loading={busy} disabled={!text.trim()}>
          {note ? "儲存" : "貼上"}
        </Button>
        {note && (
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => update.mutate({ id: note.id, hidden: !note.hidden }, { onSuccess: onClose })}
          >
            {note.hidden ? <Eye className="h-4 w-4" aria-hidden /> : <EyeOff className="h-4 w-4" aria-hidden />}
            {note.hidden ? "重新顯示" : "隱藏"}
          </Button>
        )}
        {note?.session_id && (
          <Link
            to={`/c/${note.session_id}${note.turn_id ? `?turn=${note.turn_id}` : ""}`}
            onClick={onClose}
            className="ml-auto inline-flex items-center gap-1.5 text-sm text-accent-strong hover:underline"
          >
            <MessagesSquare className="h-4 w-4" aria-hidden />
            看當時的對話
          </Link>
        )}
      </div>
    </form>
  );
}

export function NoteDialog({ target, onClose }: { target: NoteDialogTarget | null; onClose: () => void }) {
  return (
    <Dialog open={!!target} onClose={onClose} title={target && "note" in target ? "便利貼" : "寫便利貼"}>
      {target && <NoteForm key={"note" in target ? target.note.id : "new"} target={target} onClose={onClose} />}
    </Dialog>
  );
}
