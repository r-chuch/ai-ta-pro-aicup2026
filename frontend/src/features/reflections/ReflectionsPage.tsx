import { CheckCircle2, CircleDot, History, RotateCcw } from "lucide-react";
import { useId, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router";

import { useReflection, useReflections, useSaveReflection } from "@/api/hooks";
import type { Phase } from "@/api/types";
import {
  Button,
  Card,
  CardHeader,
  ErrorBox,
  PageHeader,
  Spinner,
  Textarea,
} from "@/components/ui/primitives";
import { PHASES, PHASE_LABEL, t } from "@/i18n/zh-TW";
import { cn, countWords, fmtTime } from "@/lib/utils";

const PROMPTS = ["用 TA 學到了什麼？", "TA 哪裡幫上忙、哪裡沒幫上忙？", "下次遇到類似的問題，你會怎麼做？"];

// 草稿存在這台電腦的瀏覽器裡：切換分頁、關掉視窗都不會不見；儲存成新版本後就清掉
const draftKey = (p: Phase) => `ai-ta-reflection-draft:${p}`;
function readDraft(p: Phase): string | null {
  try {
    return localStorage.getItem(draftKey(p));
  } catch {
    return null;
  }
}
function writeDraft(p: Phase, v: string | null) {
  try {
    if (v === null) localStorage.removeItem(draftKey(p));
    else localStorage.setItem(draftKey(p), v);
  } catch {
    // 瀏覽器不讓用 localStorage（例如隱私模式）時就只留在畫面上
  }
}

/** 字數進度：條狀圖＋文字（不只靠顏色），說清楚還差多少或超過多少。 */
function WordMeter({
  cjk,
  en,
  min,
  max,
  ok,
}: {
  cjk: number;
  en: number;
  min: number;
  max: number;
  ok: boolean;
}) {
  const total = cjk + en;
  const pct = Math.min(100, (total / max) * 100);
  const status = ok ? "字數符合" : total < min ? `還差約 ${min - total} 字` : `超過約 ${total - max} 字`;
  return (
    <div className="min-w-56 flex-1">
      <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
        <span
          className={cn("inline-flex items-center gap-1 font-medium", ok ? "text-success" : "text-warning")}
        >
          {ok ? (
            <CheckCircle2 className="h-4 w-4" aria-hidden />
          ) : (
            <CircleDot className="h-4 w-4" aria-hidden />
          )}
          {status}
        </span>
        <span className="text-xs tabular-nums text-ink-3">
          中文 {cjk} 字・英文 {en} 詞（目標 {min}–{max}）
        </span>
      </div>
      <div className="relative mt-1.5 h-2 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <div
          className={cn("h-full rounded-full transition-[width]", ok ? "bg-success" : "bg-warning")}
          style={{ width: `${pct}%` }}
        />
        <span className="absolute inset-y-0 w-px bg-ink-3/60" style={{ left: `${(min / max) * 100}%` }} />
      </div>
    </div>
  );
}

/** 每個 Phase 一篇反思（S2-3）。可以修改，每次儲存都留一個新版本；字數即時計算。 */
function Editor({ phase }: { phase: Phase }) {
  const r = useReflection(phase);
  if (r.isLoading) return <Spinner className="p-4" />;
  if (r.error) return <ErrorBox error={r.error} className="m-4" />;
  // 存了新版本（latest.id 改變）時重新掛載，表單內容回到最新版本
  return <EditorForm key={`${phase}:${r.data?.latest?.id ?? "new"}`} phase={phase} />;
}

function EditorForm({ phase }: { phase: Phase }) {
  const r = useReflection(phase);
  const save = useSaveReflection(phase);
  const latestText = r.data?.latest?.text ?? "";
  // 只有和最新版本不同的草稿才算「未儲存」；一樣的話（例如剛儲存完）就清掉
  const [restoredDraft] = useState(() => {
    const d = readDraft(phase);
    if (d === null || d === latestText) {
      writeDraft(phase, null);
      return null;
    }
    return d;
  });
  const [text, setTextState] = useState(restoredDraft ?? latestText);
  const [showRestored, setShowRestored] = useState(restoredDraft !== null);
  const [viewing, setViewing] = useState<number | null>(null);
  const id = useId();
  const promptsId = useId();
  const min = r.data?.min_words ?? 150;
  const max = r.data?.max_words ?? 200;
  const { cjk, en } = countWords(text);
  const total = cjk + en;
  const inRange = (n: number) => n >= min && n <= max;
  const ok = inRange(cjk) || inRange(en) || inRange(total);
  const dirty = text !== latestText;
  const old = viewing !== null ? r.data?.versions.find((v) => v.version === viewing) : null;

  const setText = (v: string) => {
    setTextState(v);
    writeDraft(phase, v === latestText ? null : v);
  };
  const discard = () => {
    setTextState(latestText);
    writeDraft(phase, null);
    setShowRestored(false);
  };

  return (
    <div className="grid gap-5 p-4 lg:grid-cols-[1fr_240px]">
      <div>
        <label htmlFor={id} className="block text-[15px] font-medium text-ink">
          {PHASE_LABEL[phase]}階段的反思
        </label>
        <div id={promptsId} className="mb-2 mt-1 text-sm text-ink-2">
          可以從這三個問題寫起：
          <ol className="mt-1 list-decimal space-y-0.5 pl-5">
            {PROMPTS.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ol>
        </div>
        {showRestored && !old && (
          <div
            role="status"
            className="mb-2 flex flex-wrap items-center gap-2 rounded-md border border-info/25 bg-info-soft px-3 py-2 text-sm text-info"
          >
            <span className="flex-1">已還原上次還沒儲存的草稿。</span>
            <Button size="sm" variant="ghost" onClick={discard}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
              捨棄草稿，回到{r.data?.latest ? `第 ${r.data.latest.version} 版` : "空白"}
            </Button>
          </div>
        )}
        {old ? (
          <div className="rounded-md border border-line bg-surface-2 p-3">
            <div className="mb-2 flex items-center justify-between text-xs text-ink-3">
              <span>
                第 {old.version} 版・{fmtTime(old.created_at)}（唯讀）
              </span>
              <Button size="sm" variant="ghost" onClick={() => setViewing(null)}>
                回到編輯
              </Button>
            </div>
            <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-ink-2">{old.text}</p>
          </div>
        ) : (
          <Textarea
            id={id}
            rows={8}
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-describedby={promptsId}
            className="field-sizing-content min-h-56 max-h-[60vh] text-[15px] leading-7"
          />
        )}
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <WordMeter cjk={cjk} en={en} min={min} max={max} ok={ok} />
          <div className="ml-auto flex items-center gap-2">
            {dirty && !old && <span className="text-xs text-ink-3">有未儲存的修改（草稿已自動保留）</span>}
            <Button
              disabled={!dirty || !text.trim() || !!old}
              loading={save.isPending}
              onClick={() => save.mutate(text)}
            >
              儲存為新版本
            </Button>
          </div>
        </div>
        <p className="mt-1.5 text-xs text-ink-3">中文以字計、英文以單字計；中文的計法請向助教確認。</p>
        <ErrorBox error={save.error} className="mt-2" />
      </div>
      <div>
        <div className="mb-1 flex items-center gap-1.5 text-sm font-medium text-ink-2">
          <History className="h-4 w-4" aria-hidden />
          版本紀錄
        </div>
        {!r.data?.versions.length && <p className="text-xs text-ink-3">還沒有儲存過。</p>}
        <ul className="space-y-1">
          {[...(r.data?.versions ?? [])].reverse().map((v) => (
            <li key={v.id}>
              <button
                type="button"
                onClick={() => setViewing(v.version === r.data?.latest?.version ? null : v.version)}
                aria-pressed={viewing === v.version}
                className={cn(
                  "w-full rounded px-2 py-1.5 text-left text-xs hover:bg-surface-2",
                  viewing === v.version && "bg-surface-2",
                )}
              >
                <span className="font-medium text-ink">v{v.version}</span>
                {v.version === r.data?.latest?.version && (
                  <span className="ml-1 text-accent-strong">最新</span>
                )}
                <span className="ml-1.5 text-ink-3">{fmtTime(v.created_at)}</span>
                <span className="ml-1.5 text-ink-3">
                  {v.cjk_chars} 字＋{v.en_words} 詞
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function ReflectionsPage() {
  const [params, setParams] = useSearchParams();
  const fromUrl = params.get("phase") as Phase | null;
  const phase: Phase = fromUrl && PHASES.includes(fromUrl) ? fromUrl : "task";
  const setPhase = (p: Phase) => setParams({ phase: p }, { replace: true });
  const list = useReflections();
  const tabIds = useId();
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // 分頁的鍵盤操作：左右鍵切換、Home／End 到頭尾
  const onTabKey = (e: KeyboardEvent, i: number) => {
    const n = PHASES.length;
    const to =
      e.key === "ArrowRight"
        ? (i + 1) % n
        : e.key === "ArrowLeft"
          ? (i - 1 + n) % n
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? n - 1
              : -1;
    if (to < 0) return;
    e.preventDefault();
    setPhase(PHASES[to]!);
    tabRefs.current[to]?.focus();
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-6">
        <PageHeader title={t.nav.reflections} description={t.pageDesc.reflections} />
        <Card>
          <CardHeader
            title="各 Phase 反思"
            description="反思是你自己的寫作，可以修改；每次儲存都會保留舊版本。"
          />
          <div
            role="tablist"
            aria-label="Phase"
            className="flex gap-1 overflow-x-auto border-b border-line px-3 pt-2"
          >
            {PHASES.map((p, i) => {
              const st = list.data?.phases[i];
              const selected = phase === p;
              return (
                <button
                  key={p}
                  ref={(el) => {
                    tabRefs.current[i] = el;
                  }}
                  role="tab"
                  type="button"
                  id={`${tabIds}-tab-${p}`}
                  aria-selected={selected}
                  aria-controls={`${tabIds}-panel`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setPhase(p)}
                  onKeyDown={(e) => onTabKey(e, i)}
                  className={cn(
                    "-mb-px flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm",
                    selected
                      ? "border-accent font-medium text-accent-strong"
                      : "border-transparent text-ink-3 hover:text-ink",
                  )}
                >
                  {PHASE_LABEL[p]}
                  {st?.in_range && <CheckCircle2 className="h-3.5 w-3.5 text-success" aria-hidden />}
                  {st && !st.in_range && <CircleDot className="h-3.5 w-3.5 text-warning" aria-hidden />}
                  <span className="sr-only">
                    {!st ? "（未寫）" : st.in_range ? "（已完成）" : "（字數未達標）"}
                  </span>
                </button>
              );
            })}
          </div>
          <div role="tabpanel" id={`${tabIds}-panel`} aria-labelledby={`${tabIds}-tab-${phase}`}>
            <Editor phase={phase} />
          </div>
        </Card>
      </div>
    </div>
  );
}
