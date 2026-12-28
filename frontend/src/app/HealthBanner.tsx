import { TriangleAlert } from "lucide-react";
import { Link, useLocation } from "react-router";

import { useHealth } from "@/api/hooks";

/** 系統檢查沒過時的提醒，帶到有修正指令的頁面。 */
export function HealthBanner() {
  const health = useHealth(false);
  const { pathname } = useLocation();
  const failed = health.data?.checks.filter((c) => !c.ok) ?? [];
  if ((!failed.length && !health.isError) || pathname === "/dev/settings") return null;
  return (
    <div className="flex items-center gap-2 border-b border-warning/30 bg-warning-soft px-4 py-2 text-sm text-warning">
      <TriangleAlert className="h-4 w-4 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1 truncate">
        {health.isError
          ? "連不到後端：先執行 ai-ta serve"
          : `系統檢查未通過：${failed.map((c) => c.label).join("、")}`}
      </span>
      <Link to="/dev/settings" className="font-medium underline underline-offset-2">
        查看修正方式
      </Link>
    </div>
  );
}
