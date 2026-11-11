import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ToastProvider } from "@/components/ui/toast";
import AppLayout from "@/layouts/AppLayout";
import Analytics from "@/pages/Analytics";
import AiSettings from "@/pages/AiSettings";
import Approvals from "@/pages/Approvals";
import Calendar from "@/pages/Calendar";
import Channel from "@/pages/Channel";
import Dashboard from "@/pages/Dashboard";
import History from "@/pages/History";
import ImportVideos from "@/pages/ImportVideos";
import Library from "@/pages/Library";
import ReviewPage from "@/pages/Review";
import SettingsPage from "@/pages/Settings";
import Studio from "@/pages/Studio";
import StudioEditor from "@/pages/StudioEditor";
import UploadQueue from "@/pages/UploadQueue";
import Welcome from "@/pages/Welcome";

export const makeClient = () => new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 5000, refetchOnWindowFocus: false } } });

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Dashboard />} />
        <Route path="library" element={<Library />} />
        <Route path="import" element={<ImportVideos />} />
        <Route path="studio" element={<Studio />} />
        <Route path="studio/:id" element={<StudioEditor />} />
        <Route path="approvals" element={<Approvals />} />
        <Route path="approvals/:id" element={<ReviewPage />} />
        <Route path="queue" element={<UploadQueue />} />
        <Route path="calendar" element={<Calendar />} />
        <Route path="history" element={<History />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="channel" element={<Channel />} />
        <Route path="ai-settings" element={<AiSettings />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="welcome" element={<Welcome />} />
        <Route path="*" element={<div className="py-24 text-center text-muted">Page not found.</div>} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={makeClient()}>
      <ToastProvider><BrowserRouter><AppRoutes /></BrowserRouter></ToastProvider>
    </QueryClientProvider>
  );
}
