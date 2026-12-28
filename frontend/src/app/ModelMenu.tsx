import { ChevronDown, Cloud, Cpu, Loader2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { useModelRoles, useSwitchModel, type ModelProfile } from "@/api/agent";
import { Popover } from "@/components/Popover";
import { Button, ErrorBox } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

/** 右上角的模型切換。選外部模型時，要先確認對話內容會送出這台電腦。 */
export function ModelMenu() {
  const q = useModelRoles();
  const sw = useSwitchModel();
  const [confirm, setConfirm] = useState<ModelProfile | null>(null);
  const tutor = q.data?.roles.find((r) => r.role === "tutor");
  const current = q.data?.profiles.find((p) => p.name === tutor?.profile);
  const mixed = !!q.data && new Set(q.data.roles.map((r) => r.profile)).size > 1;

  const choose = (p: ModelProfile, close: () => void) => {
    setConfirm(null);
    sw.mutate(p.name, { onSuccess: close });
  };

  return (
    <Popover
      label="切換模型"
      className="w-72"
      triggerClass="flex h-9 items-center gap-1.5 rounded-md px-2.5 text-[13px] text-ink-2 hover:bg-surface-2"
      trigger={
        <>
          {sw.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
          ) : current?.remote ? (
            <Cloud className="h-4 w-4 text-warning" aria-hidden />
          ) : (
            <Cpu className="h-4 w-4" aria-hidden />
          )}
          <span className="hidden max-w-40 truncate sm:inline">{current?.label ?? tutor?.model ?? "模型"}</span>
          <ChevronDown className="h-3.5 w-3.5 text-ink-3" aria-hidden />
        </>
      }
    >
      {(close) => (
        <div className="space-y-3">
          <ErrorBox error={sw.error ?? q.error} />
          {confirm ? (
            <div className="space-y-2.5 text-sm">
              <p className="font-medium text-ink">要改用外部模型 {confirm.label}？</p>
              <p className="leading-relaxed text-ink-2">
                你的提問、學習地圖摘要和參考文件會送到這台電腦以外的服務，可能產生費用。
              </p>
              <div className="flex gap-2">
                <Button size="sm" loading={sw.isPending} onClick={() => choose(confirm, close)}>
                  改用這個模型
                </Button>
                <Button size="sm" variant="outline" onClick={() => setConfirm(null)}>
                  取消
                </Button>
              </div>
            </div>
          ) : (
            <ul className="-mx-1 space-y-0.5">
              {q.data?.profiles.map((p) => {
                const on = p.name === tutor?.profile;
                return (
                  <li key={p.name}>
                    <button
                      type="button"
                      aria-pressed={on}
                      disabled={sw.isPending}
                      onClick={() => (on ? close() : p.remote ? setConfirm(p) : choose(p, close))}
                      className={cn(
                        "flex w-full items-center gap-2.5 rounded-md px-2 py-2 text-left hover:bg-surface-2 disabled:opacity-60",
                        on && "bg-accent-soft hover:bg-accent-soft",
                      )}
                    >
                      {p.remote ? (
                        <Cloud className="h-4 w-4 shrink-0 text-warning" aria-hidden />
                      ) : (
                        <Cpu className="h-4 w-4 shrink-0 text-ink-3" aria-hidden />
                      )}
                      <span className="min-w-0 flex-1">
                        <span className={cn("block truncate text-sm", on && "font-medium text-accent-strong")}>
                          {p.label}
                        </span>
                        <span className="block text-xs text-ink-3">
                          {p.remote ? "外部服務，內容會送出這台電腦" : "在這台電腦上執行"}
                        </span>
                      </span>
                      {on && <span className="text-xs font-medium text-accent-strong">使用中</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {mixed && (
            <p className="text-xs leading-relaxed text-ink-3">
              目前各角色用不同的模型：{q.data?.roles.map((r) => `${r.label} ${r.model}`).join("、")}
            </p>
          )}
          <div className="border-t border-line pt-2.5">
            <Link to="/dev" onClick={close} className="text-[13px] text-ink-3 hover:text-ink hover:underline">
              評估與系統工具
            </Link>
          </div>
        </div>
      )}
    </Popover>
  );
}
