import { ArrowLeft, Check, CircleQuestionMark, MessagesSquare, StickyNote } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useReview, useTopic, type Note, type TopicDetail } from "@/api/agent";
import { TopicStatusTag } from "@/components/TopicStatusTag";
import { Button, ErrorBox, Spinner, Textarea } from "@/components/ui/primitives";
import { useWidth } from "@/lib/useWidth";
import { useUI } from "@/stores/ui";

import { columnsFor } from "./layout";
import { NoteDialog, type NoteDialogTarget } from "./NoteDialog";
import { NotePaper, NoteWall } from "./NoteWall";

/** 寫重點：和複習重點比對，沒提到的只問問題，不直接給答案。 */
function Review({ topic }: { topic: TopicDetail }) {
  const review = useReview(topic.id);
  const [text, setText] = useState("");
  const r = review.data;
  return (
    <section aria-label="寫下重點">
      <h2 className="font-semibold text-ink">寫下重點</h2>
      <p className="mt-0.5 text-[13px] leading-relaxed text-ink-2">
        不看便利貼，用自己的話說這個主題。助教會指出還沒提到的部分。
      </p>
      <form
        className="mt-2 space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) review.mutate(text.trim(), { onSuccess: () => setText("") });
        }}
      >
        <Textarea
          rows={4}
          maxLength={500}
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="這個主題的重點"
          placeholder="如果要跟隊友說明，你會怎麼說？"
        />
        <Button type="submit" size="sm" loading={review.isPending} disabled={!text.trim()}>
          貼成反思
        </Button>
      </form>
      <ErrorBox error={review.error} className="mt-2" />
      {r && (
        <div className="mt-3 space-y-1.5 text-sm" role="status">
          {r.covered.map((c) => (
            <p key={c} className="flex gap-2 text-ink-2">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-label="提到了" />
              {c}
            </p>
          ))}
          {r.missing.map((c) => (
            <p key={c} className="flex gap-2 text-ink-2">
              <CircleQuestionMark className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-label="還沒提到" />
              {c}
            </p>
          ))}
          <p className="pt-1 font-medium text-ink">{r.ask}</p>
        </div>
      )}
    </section>
  );
}

export function TopicPage() {
  const { topicId = "" } = useParams();
  const navigate = useNavigate();
  const { setChat, setChatDraft } = useUI();
  const q = useTopic(topicId);
  const [target, setTarget] = useState<NoteDialogTarget | null>(null);
  const [showHidden, setShowHidden] = useState(false);
  const [wallRef, wallW] = useWidth();
  const topic = q.data;
  const notes = useMemo(() => (topic?.notes ?? []).filter((n) => showHidden || !n.hidden), [topic, showHidden]);
  const hidden = topic?.notes.filter((n) => n.hidden).length ?? 0;
  const edit = useCallback((note: Note) => setTarget({ note }), []);

  const ask = () => {
    setChat(null);
    setChatDraft(topic && topic.open_threads > 0 ? `繼續上次「${topic.title}」的問題，` : `關於「${topic?.title}」，`);
    void navigate("/");
  };

  if (q.isLoading) return <Spinner className="p-8" />;
  if (!topic)
    return (
      <div className="p-8">
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
        <Link to="/map" className="mt-3 inline-block text-sm text-accent-strong hover:underline">
          回到學習地圖
        </Link>
      </div>
    );
  const counts = topic.counts;
  const facts = [
    counts.idea && `${counts.idea} 個想法`,
    counts.attempt && `${counts.attempt} 次嘗試`,
    topic.max_tier && `提示最高到第 ${topic.max_tier} 層`,
  ].filter(Boolean);
  return (
    <div className="flex h-full flex-col overflow-y-auto lg:overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-3 md:px-6">
        <Link
          to="/map"
          aria-label="回到學習地圖"
          className="rounded-md p-1.5 text-ink-3 hover:bg-surface-2 hover:text-ink"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden />
        </Link>
        <div className="mr-auto min-w-0">
          <p className="text-[13px] text-ink-3">{topic.phase_label}</p>
          <div className="flex flex-wrap items-baseline gap-x-3">
            <h1 className="text-xl font-semibold text-ink">{topic.title}</h1>
            <TopicStatusTag status={topic.status} className="self-center" />
            {facts.length > 0 && <span className="text-[13px] text-ink-2">{facts.join("・")}</span>}
          </div>
        </div>
        {hidden > 0 && (
          <Button size="sm" variant="ghost" aria-pressed={showHidden} onClick={() => setShowHidden((v) => !v)}>
            {showHidden ? "收起隱藏的" : `顯示隱藏的 ${hidden} 張`}
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={ask}>
          <MessagesSquare className="h-4 w-4" aria-hidden />
          {topic.open_threads > 0 ? "接著問助教" : "問助教"}
        </Button>
        <Button size="sm" onClick={() => setTarget({ topicId })}>
          <StickyNote className="h-4 w-4" aria-hidden />
          寫便利貼
        </Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <div ref={wallRef} className="relative min-w-0 flex-1">
          {!notes.length ? (
            <div className="mx-auto max-w-md px-6 py-16 text-center">
              <p className="font-medium text-ink">這裡還沒有便利貼</p>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-2">
                可以先想想：{topic.ask}
                <br />
                和助教聊這個主題，或自己寫一張。
              </p>
            </div>
          ) : wallW >= 620 ? (
            <div className="absolute inset-0">
              <NoteWall
                key={`${topicId}-${columnsFor(wallW)}`}
                topic={topic}
                notes={notes}
                cols={columnsFor(wallW)}
                onEdit={edit}
              />
            </div>
          ) : (
            <ol className="space-y-3 p-4">
              {notes.map((n) => (
                <li key={n.id}>
                  <NotePaper note={n} onEdit={edit} className="min-h-24" />
                </li>
              ))}
            </ol>
          )}
        </div>
        <div className="shrink-0 space-y-6 border-t border-line bg-surface p-5 lg:w-80 lg:overflow-y-auto lg:border-l lg:border-t-0">
          <Review key={topicId} topic={topic} />
          <section aria-label="相關主題">
            <h2 className="mb-1.5 font-semibold text-ink">相關主題</h2>
            <ul className="space-y-1">
              {topic.neighbors.map((n) => (
                <li key={n.id}>
                  <Link to={`/map/${n.id}`} className="text-sm text-accent-strong hover:underline">
                    {n.title}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
      <NoteDialog target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
