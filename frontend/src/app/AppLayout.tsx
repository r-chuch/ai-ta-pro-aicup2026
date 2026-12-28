import { History, Library, Map as MapIcon, MessagesSquare, type LucideIcon } from "lucide-react";
import { useEffect } from "react";
import { Link, Outlet, useLocation } from "react-router";

import { cn } from "@/lib/utils";
import { useUI } from "@/stores/ui";

import { HealthBanner } from "./HealthBanner";
import { ModelMenu } from "./ModelMenu";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  match: (path: string) => boolean;
}

/** 學生使用的外框：四個頁面加上模型切換。 */
export function AppLayout() {
  const chatId = useUI((s) => s.chatId);
  const { pathname } = useLocation();
  const items: NavItem[] = [
    {
      to: chatId ? `/c/${chatId}` : "/",
      label: "對話",
      icon: MessagesSquare,
      match: (p) => p === "/" || p.startsWith("/c/"),
    },
    { to: "/history", label: "歷史對話", icon: History, match: (p) => p.startsWith("/history") },
    { to: "/map", label: "學習地圖", icon: MapIcon, match: (p) => p.startsWith("/map") },
    { to: "/library", label: "知識庫", icon: Library, match: (p) => p.startsWith("/library") },
  ];
  const current = items.find((n) => n.match(pathname))?.label;
  useEffect(() => {
    document.title = current ? `${current}｜AI 助教` : "AI 助教";
  }, [current]);

  return (
    <div className="flex h-full flex-col">
      <a href="#main" className="skip-link">
        跳到主要內容
      </a>
      <header className="flex shrink-0 flex-wrap items-center gap-x-6 border-b border-line bg-surface px-4 md:h-14 md:flex-nowrap">
        <div className="flex h-12 items-baseline gap-2 pt-3 md:h-auto md:pt-0">
          <span className="text-[17px] font-semibold tracking-wide text-ink">AI 助教</span>
          <span className="hidden text-xs text-ink-3 lg:inline">AI CUP 2026 太陽能板瑕疵檢測</span>
        </div>
        <nav
          aria-label="主要頁面"
          className="order-last -mx-4 flex w-[calc(100%+2rem)] self-stretch border-t border-line px-2 md:order-none md:mx-0 md:w-auto md:flex-1 md:border-0 md:px-0"
        >
          {items.map(({ to, label, icon: Icon, match }) => {
            const on = match(pathname);
            return (
              <Link
                key={label}
                to={to}
                aria-current={on ? "page" : undefined}
                className={cn(
                  "relative flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap px-2 py-2.5 text-sm md:flex-none md:px-3.5",
                  "after:absolute after:inset-x-2 after:bottom-0 after:h-0.5 after:rounded-full md:after:inset-x-3",
                  on ? "font-medium text-accent-strong after:bg-accent" : "text-ink-2 hover:text-ink",
                )}
              >
                <Icon className="hidden h-4 w-4 min-[420px]:block" aria-hidden />
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto">
          <ModelMenu />
        </div>
      </header>
      <HealthBanner />
      <main id="main" tabIndex={-1} className="relative min-h-0 flex-1 overflow-clip focus:outline-none">
        <Outlet />
      </main>
    </div>
  );
}
