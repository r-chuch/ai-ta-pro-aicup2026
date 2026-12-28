import {
  ArrowLeft,
  ClipboardList,
  FlaskConical,
  LayoutDashboard,
  Library,
  MessagesSquare,
  NotebookPen,
  Settings2,
  ShieldCheck,
  ShieldX,
  type LucideIcon,
} from "lucide-react";
import { useEffect } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";

import { useHealth, useVerify } from "@/api/hooks";
import { Badge } from "@/components/ui/primitives";
import { t } from "@/i18n/zh-TW";
import { cn } from "@/lib/utils";

import { HealthBanner } from "./HealthBanner";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

// 學生每天用的放前面；作業要求與系統工具放後面，用分隔線隔開
const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: t.nav.groupLearn,
    items: [
      { to: "/dev/classic", label: t.nav.chat, icon: MessagesSquare },
      { to: "/dev/reflections", label: t.nav.reflections, icon: NotebookPen },
      { to: "/dev/dashboard", label: t.nav.dashboard, icon: LayoutDashboard },
    ],
  },
  {
    label: t.nav.groupTools,
    items: [
      { to: "/dev/benchmark", label: t.nav.benchmark, icon: FlaskConical },
      { to: "/dev/knowledge", label: t.nav.knowledge, icon: Library },
      { to: "/dev/logs", label: t.nav.logs, icon: ClipboardList },
      { to: "/dev/settings", label: t.nav.settings, icon: Settings2 },
    ],
  },
];

const ALL_NAV = NAV_GROUPS.flatMap((g) => g.items);

/** 評估與系統工具的外框：舊版按鈕流程、基準測試、紀錄、設定。學生平常用的頁面在 AppLayout。 */
export function DevLayout() {
  const health = useHealth(false);
  const verify = useVerify();
  const loc = useLocation();
  const env = health.data?.env;

  // 瀏覽器分頁標題跟著頁面變，開很多分頁時也分得出來
  useEffect(() => {
    const cur = ALL_NAV.find((n) => loc.pathname.startsWith(n.to));
    document.title = cur ? `${cur.label}｜${t.appName}` : t.appName;
  }, [loc.pathname]);

  return (
    <div className="flex h-full flex-col">
      <a href="#main" className="skip-link">
        跳到主要內容
      </a>
      <header className="flex h-14 shrink-0 items-center gap-4 border-b border-line bg-surface px-4">
        <Link to="/" className="flex items-center gap-1.5 whitespace-nowrap text-sm text-ink-2 hover:text-ink">
          <ArrowLeft className="h-4 w-4" aria-hidden />
          回到助教
        </Link>
        <nav className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto" aria-label="主要頁面">
          {NAV_GROUPS.map((g, gi) => (
            <div key={g.label} role="group" aria-label={g.label} className="flex items-center gap-0.5">
              {gi > 0 && <span className="mx-2 h-5 w-px shrink-0 bg-line" aria-hidden />}
              {g.items.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
                      isActive
                        ? "bg-accent-soft text-accent-strong"
                        : gi === 0
                          ? "text-ink-2 hover:bg-surface-2 hover:text-ink"
                          : "text-ink-3 hover:bg-surface-2 hover:text-ink",
                    )
                  }
                >
                  <Icon className="h-4 w-4" aria-hidden />
                  {label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="flex shrink-0 items-center gap-2">
          {env && env !== "prod" && (
            <Badge tone="warning" title="非正式環境：紀錄不會進入作業用的 app.db">
              {env}
            </Badge>
          )}
          {verify.data && (
            <NavLink to="/dev/logs" title={`已檢查 ${verify.data.count} 筆紀錄，點開看細節`}>
              <Badge tone={verify.data.ok ? "success" : "danger"}>
                {verify.data.ok ? (
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
                ) : (
                  <ShieldX className="h-3.5 w-3.5" aria-hidden />
                )}
                {/* 手機上只留圖示，把空間讓給導覽；螢幕閱讀器仍會念出文字 */}
                <span className="sr-only lg:not-sr-only">
                  {verify.data.ok ? "紀錄完整" : "紀錄驗證失敗"}
                </span>
              </Badge>
            </NavLink>
          )}
        </div>
      </header>
      <HealthBanner />
      <main id="main" tabIndex={-1} className="relative min-h-0 flex-1 overflow-clip focus:outline-none">
        <Outlet />
      </main>
    </div>
  );
}
