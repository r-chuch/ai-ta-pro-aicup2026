import { lazy, Suspense, type ReactElement } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";

import { Spinner } from "@/components/ui/primitives";
import { AssistantPage } from "@/features/assistant/AssistantPage";

import { AppLayout } from "./AppLayout";
import { DevLayout } from "./DevLayout";

// 對話頁先載入，其他頁面用到時才載入
const HistoryPage = lazy(() => import("@/features/history/HistoryPage").then((m) => ({ default: m.HistoryPage })));
const MapPage = lazy(() => import("@/features/map/MapPage").then((m) => ({ default: m.MapPage })));
const TopicPage = lazy(() => import("@/features/map/TopicPage").then((m) => ({ default: m.TopicPage })));
const LibraryPage = lazy(() => import("@/features/library/LibraryPage").then((m) => ({ default: m.LibraryPage })));

// 評估與系統工具（/dev）
const ClassicChatPage = lazy(() => import("@/features/chat/ChatPage").then((m) => ({ default: m.ChatPage })));
const DashboardPage = lazy(() =>
  import("@/features/dashboard/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
const ReflectionsPage = lazy(() =>
  import("@/features/reflections/ReflectionsPage").then((m) => ({ default: m.ReflectionsPage })),
);
const BenchmarkPage = lazy(() =>
  import("@/features/benchmark/BenchmarkPage").then((m) => ({ default: m.BenchmarkPage })),
);
const KnowledgePage = lazy(() =>
  import("@/features/knowledge/KnowledgePage").then((m) => ({ default: m.KnowledgePage })),
);
const LogsPage = lazy(() => import("@/features/logs/LogsPage").then((m) => ({ default: m.LogsPage })));
const SettingsPage = lazy(() =>
  import("@/features/settings/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);

const page = (el: ReactElement) => <Suspense fallback={<Spinner className="p-6" />}>{el}</Suspense>;

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<AssistantPage />} />
          <Route path="c/:sessionId" element={<AssistantPage />} />
          <Route path="history" element={page(<HistoryPage />)} />
          <Route path="map" element={page(<MapPage />)} />
          <Route path="map/:topicId" element={page(<TopicPage />)} />
          <Route path="library" element={page(<LibraryPage />)} />
        </Route>
        <Route path="dev" element={<DevLayout />}>
          <Route index element={<Navigate to="benchmark" replace />} />
          <Route path="classic" element={page(<ClassicChatPage />)} />
          <Route path="dashboard" element={page(<DashboardPage />)} />
          <Route path="reflections" element={page(<ReflectionsPage />)} />
          <Route path="benchmark" element={page(<BenchmarkPage />)} />
          <Route path="knowledge" element={page(<KnowledgePage />)} />
          <Route path="logs" element={page(<LogsPage />)} />
          <Route path="settings" element={page(<SettingsPage />)} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
