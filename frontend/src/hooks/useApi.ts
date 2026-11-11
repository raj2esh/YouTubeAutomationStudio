import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useEffect } from "react";
import { api, ApiError } from "@/services/api";
import type { AiStatus, Analytics, DashboardStats, Paged, QueueResponse, ScheduleItem, SettingsResponse, Video, YouTubeStatus, ActivityItem } from "@/types/api";
import { useToast } from "@/components/ui/toast";

export const qk = {
  stats: ["stats"] as const, videos: (p: object) => ["videos", p] as const, video: (id: string) => ["video", id] as const, approvals: ["approvals"] as const, review: (id: string, p: object) => ["review", id, p] as const,
  queue: ["queue"] as const, history: (p: number) => ["history", p] as const, schedules: ["schedules"] as const, yt: ["yt"] as const, settings: ["settings"] as const, ai: ["ai"] as const,
  activity: ["activity"] as const, analytics: ["analytics"] as const, versions: (id: string) => ["versions", id] as const,
};

const qs = (p: Record<string, unknown>) => { const u = new URLSearchParams(); Object.entries(p).forEach(([k, v]) => v !== undefined && v !== "" && v !== null && u.set(k, String(v))); const s = u.toString(); return s ? `?${s}` : ""; };

export const useStats = () => useQuery({ queryKey: qk.stats, queryFn: () => api.get<DashboardStats>("/dashboard/stats"), refetchInterval: 15000 });
export const useVideos = (p: { q?: string; status?: string; classification?: string; sort?: string; page?: number; page_size?: number }) =>
  useQuery({ queryKey: qk.videos(p), queryFn: () => api.get<Paged<Video>>(`/videos${qs(p)}`), placeholderData: (prev) => prev });
export const useVideo = (id: string) => useQuery({ queryKey: qk.video(id), queryFn: () => api.get<Video>(`/videos/${id}`) });
export const useApprovals = () => useQuery({ queryKey: qk.approvals, queryFn: () => api.get<{ needs_review: Video[]; approved: Video[]; rejected: Video[] }>("/approvals") });
export const useQueue = () => useQuery({ queryKey: qk.queue, queryFn: () => api.get<QueueResponse>("/uploads/queue"), refetchInterval: 4000 });
export const useHistory = (page: number) => useQuery({ queryKey: qk.history(page), queryFn: () => api.get<Paged<QueueResponse["jobs"][number]>>(`/uploads/history?page=${page}&page_size=15`), placeholderData: (p) => p });
export const useSchedules = () => useQuery({ queryKey: qk.schedules, queryFn: () => api.get<{ timezone: string; items: ScheduleItem[] }>("/schedules") });
export const useYouTube = () => useQuery({ queryKey: qk.yt, queryFn: () => api.get<YouTubeStatus>("/youtube/status") });
export const useSettings = () => useQuery({ queryKey: qk.settings, queryFn: () => api.get<SettingsResponse>("/settings") });
export const useAiStatus = () => useQuery({ queryKey: qk.ai, queryFn: () => api.get<AiStatus>("/ai/status"), retry: false });
export const useActivity = (limit = 30) => useQuery({ queryKey: [...qk.activity, limit], queryFn: () => api.get<{ items: ActivityItem[] }>(`/activity?limit=${limit}`), refetchInterval: 10000 });
export const useAnalytics = () => useQuery({ queryKey: qk.analytics, queryFn: () => api.get<Analytics>("/analytics") });

/** Mutation helper: shows API errors as toasts, success message optional, invalidates keys. */
export function useAction<TVars, TRes>(fn: (v: TVars) => Promise<TRes>, opts: { success?: string | ((r: TRes) => string); invalidate?: QueryKey[]; onSuccess?: (r: TRes) => void } = {}) {
  const qc = useQueryClient(); const toast = useToast();
  return useMutation<TRes, ApiError, TVars>({
    mutationFn: fn,
    onSuccess: (r) => {
      (opts.invalidate ?? [["videos"], ["video"], qk.stats, qk.approvals, qk.queue, ["history"], qk.schedules]).forEach((k) => qc.invalidateQueries({ queryKey: k }));
      if (opts.success) toast.show({ tone: "ok", title: typeof opts.success === "function" ? opts.success(r) : opts.success });
      opts.onSuccess?.(r);
    },
    onError: (e) => toast.show({ tone: "bad", title: e.message, body: e.body?.suggested_action ?? undefined }),
  });
}

/** Live job progress over Server-Sent Events; patches the queue cache so progress bars move without polling. */
export function useLiveJobs() {
  const qc = useQueryClient();
  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    const es = new EventSource("/api/v1/events");
    es.addEventListener("jobs", (ev) => {
      try {
        const live = JSON.parse((ev as MessageEvent).data) as { id: string; status: string; progress: number; bytes: number; total: number; attempt: number; error: string | null }[];
        qc.setQueryData<QueueResponse>(qk.queue, (old) => old && { ...old, jobs: old.jobs.map((j) => { const l = live.find((x) => x.id === j.id); return l ? { ...j, status: l.status, progress_percent: l.progress, bytes_uploaded: l.bytes, total_bytes: l.total, attempt_count: l.attempt, last_error: l.error } : j; }) });
        if (live.some((l) => l.status === "UPLOADING")) qc.invalidateQueries({ queryKey: qk.stats });
      } catch { /* ignore malformed frame */ }
    });
    es.onerror = () => { /* the browser reconnects automatically */ };
    return () => es.close();
  }, [qc]);
}
