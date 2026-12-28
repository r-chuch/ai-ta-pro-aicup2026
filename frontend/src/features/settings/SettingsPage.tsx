import { CheckCircle2, RefreshCw, XCircle } from "lucide-react";
import { useId, useState } from "react";

import { useHealth, useModels, useSettings, useUpdateSettings } from "@/api/hooks";
import type { RuntimeSettings } from "@/api/types";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  ErrorBox,
  Input,
  Label,
  PageHeader,
  Select,
  Spinner,
} from "@/components/ui/primitives";
import { t } from "@/i18n/zh-TW";

/** 系統檢查：Ollama、模型、索引、資料庫、雜湊鏈。失敗時直接給修正指令。 */
function SystemCheck() {
  const h = useHealth(true);
  return (
    <Card>
      <CardHeader
        title="系統檢查"
        description="首次啟動或換模型後先看這裡。失敗的項目會附上修正指令。"
        actions={
          <Button size="sm" variant="outline" onClick={() => void h.refetch()} loading={h.isFetching}>
            <RefreshCw className="h-4 w-4" aria-hidden />
            重新檢查
          </Button>
        }
      />
      <div className="p-4">
        {h.isLoading && <Spinner />}
        <ErrorBox error={h.error} onRetry={() => void h.refetch()} />
        <ul className="divide-y divide-line">
          {h.data?.checks.map((c) => (
            <li key={c.name} className="flex gap-3 py-2.5">
              {c.ok ? (
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-success" aria-label="通過" />
              ) : (
                <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-danger" aria-label="失敗" />
              )}
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium text-ink">{c.label}</div>
                <div className="text-[13px] text-ink-3">{c.detail}</div>
                {c.fix && (
                  <div className="mt-1.5 flex items-center gap-2">
                    <code className="rounded bg-surface-2 px-2 py-1 font-mono text-[12px] text-ink">
                      {c.fix}
                    </code>
                    <CopyButton text={c.fix} />
                  </div>
                )}
              </div>
            </li>
          ))}
        </ul>
        {h.data && (
          <p className="mt-2 text-xs text-ink-3">
            環境：<Badge>{h.data.env}</Badge>（prod 寫入 data/app.db；dev 寫入 data/dev.db，不會混進作業紀錄）
          </p>
        )}
      </div>
    </Card>
  );
}

type FieldDef =
  | { key: string; label: string; kind: "number"; step: number; min: number; max: number; help?: string }
  | { key: string; label: string; kind: "select"; options: string[]; help?: string }
  | { key: string; label: string; kind: "bool"; help?: string };

function RuntimeSettingsCard() {
  const s = useSettings();
  const models = useModels();
  const update = useUpdateSettings();
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const baseId = useId();

  const fields: FieldDef[] = [
    {
      key: "llm.model",
      label: "模型",
      kind: "select",
      options: models.data?.models.map((m) => m.name) ?? [String(s.data?.["llm.model"] ?? "")],
      help: "清單來自 ollama list；預設 qwen2.5:3b；想要更快可換 qwen2.5:1.5b，內容正確性會比較差",
    },
    { key: "llm.options.temperature", label: "溫度", kind: "number", step: 0.1, min: 0, max: 1.5 },
    {
      key: "llm.options.max_tokens",
      label: "回覆 token 上限",
      kind: "number",
      step: 64,
      min: 128,
      max: 2048,
    },
    { key: "rag.retrieval.top_k", label: "檢索片段數（top_k）", kind: "number", step: 1, min: 1, max: 8 },
    { key: "rag.retrieval.mode", label: "檢索模式", kind: "select", options: ["hybrid", "bm25", "dense"] },
    {
      key: "tutor.prompt_version",
      label: "Prompt 版本",
      kind: "select",
      options: s.data?.prompt_versions ?? ["v1"],
    },
    { key: "tutor.require_thinking", label: "提問前必須寫想法", kind: "bool" },
    { key: "output_check.max_retries", label: "違規時最多重答次數", kind: "number", step: 1, min: 0, max: 3 },
  ];

  const value = (k: string): unknown =>
    k in draft ? draft[k] : (s.data as RuntimeSettings | undefined)?.[k];
  const dirty = Object.keys(draft).length > 0;

  return (
    <Card>
      <CardHeader
        title="執行期設定"
        description="每次變更都會寫進稽核紀錄（config_changed），每一輪對話也會存下當時的設定。"
        actions={
          <>
            {dirty && (
              <Button size="sm" variant="ghost" onClick={() => setDraft({})}>
                {t.common.cancel}
              </Button>
            )}
            <Button
              size="sm"
              disabled={!dirty}
              loading={update.isPending}
              onClick={() => update.mutate(draft, { onSuccess: () => setDraft({}) })}
            >
              {t.common.save}
            </Button>
          </>
        }
      />
      <div className="p-4">
        {s.isLoading && <Spinner />}
        <ErrorBox error={s.error ?? update.error} />
        {update.isSuccess && !dirty && <p className="mb-3 text-sm text-success">已儲存並寫入稽核紀錄。</p>}
        {s.data && (
          <div className="grid gap-4 sm:grid-cols-2">
            {fields.map((f) => {
              const id = `${baseId}-${f.key}`;
              const v = value(f.key);
              return (
                <div key={f.key}>
                  <Label htmlFor={id}>
                    {f.label}
                    <span className="ml-1.5 font-mono text-[11px] font-normal text-ink-3">{f.key}</span>
                  </Label>
                  {f.kind === "number" && (
                    <Input
                      id={id}
                      type="number"
                      step={f.step}
                      min={f.min}
                      max={f.max}
                      value={String(v ?? "")}
                      onChange={(e) => setDraft((d) => ({ ...d, [f.key]: Number(e.target.value) }))}
                    />
                  )}
                  {f.kind === "select" && (
                    <Select
                      id={id}
                      value={String(v ?? "")}
                      onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                    >
                      {[...new Set([String(v ?? ""), ...f.options])].filter(Boolean).map((o) => (
                        <option key={o} value={o}>
                          {o}
                        </option>
                      ))}
                    </Select>
                  )}
                  {f.kind === "bool" && (
                    <label className="flex h-9 items-center gap-2 text-sm">
                      <input
                        id={id}
                        type="checkbox"
                        className="h-4 w-4 accent-[var(--color-accent)]"
                        checked={Boolean(v)}
                        onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.checked }))}
                      />
                      {v ? "開啟" : "關閉"}
                    </label>
                  )}
                  {f.help && <p className="mt-1 text-xs text-ink-3">{f.help}</p>}
                </div>
              );
            })}
          </div>
        )}
        {s.data && (
          <p className="mt-4 text-xs text-ink-3">
            提供者：{String(s.data["llm.provider"])}。其他設定（例如檢查規則的行數上限）在
            configs/*.yaml，改完需重啟後端。
          </p>
        )}
      </div>
    </Card>
  );
}

export function SettingsPage() {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-6">
        <PageHeader title={t.nav.settings} description={t.pageDesc.settings} />
        <SystemCheck />
        <RuntimeSettingsCard />
      </div>
    </div>
  );
}
