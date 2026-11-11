import { format, formatDistanceToNow } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import clsx, { type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export const cn = (...i: ClassValue[]) => twMerge(clsx(i));

export function bytes(n: number | null | undefined): string {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v >= 10 || i === 0 ? Math.round(v) : v.toFixed(1)} ${u[i]}`;
}
export function duration(sec: number | null | undefined): string {
  if (sec == null) return "—";
  const s = Math.round(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}` : `${m}:${String(r).padStart(2, "0")}`;
}
export const ago = (iso: string | null | undefined) => (iso ? formatDistanceToNow(new Date(iso), { addSuffix: true }) : "—");
export const dateTime = (iso: string, tz = "UTC") => formatInTimeZone(new Date(iso), tz, "d MMM yyyy, HH:mm zzz");
export const shortDate = (iso: string) => format(new Date(iso), "d MMM");

export const STATUS_LABEL: Record<string, string> = {
  IMPORTED: "Imported", INSPECTING: "Inspecting", READY_FOR_METADATA: "Needs metadata", METADATA_READY: "Needs review", PENDING_APPROVAL: "Needs review", APPROVED: "Approved", REJECTED: "Rejected",
  QUEUED: "Queued", UPLOADING: "Uploading", UPLOADED: "Uploaded", SCHEDULED: "Scheduled", PUBLISHED: "Published", FAILED: "Failed", CANCELLED: "Cancelled",
  RETRY_WAIT: "Retrying", PAUSED: "Paused", VERIFYING: "Verifying", COMPLETED: "Completed",
};
export type Tone = "neutral" | "ok" | "warn" | "bad" | "info" | "accent";
export const STATUS_TONE: Record<string, Tone> = {
  IMPORTED: "neutral", INSPECTING: "info", READY_FOR_METADATA: "neutral", METADATA_READY: "warn", PENDING_APPROVAL: "warn", APPROVED: "accent", REJECTED: "bad", QUEUED: "info", UPLOADING: "accent",
  UPLOADED: "ok", SCHEDULED: "info", PUBLISHED: "ok", FAILED: "bad", CANCELLED: "neutral", RETRY_WAIT: "warn", PAUSED: "warn", VERIFYING: "info", COMPLETED: "ok",
};
export const TYPE_LABEL: Record<string, string> = { LONG_FORM: "Long-form", SHORT: "Short", REVIEW_REQUIRED: "Review type" };
export const LANGUAGES: Record<string, string> = { en: "English", hi: "Hindi", es: "Spanish", fr: "French", de: "German", pt: "Portuguese", ja: "Japanese", ko: "Korean", ar: "Arabic", id: "Indonesian", ru: "Russian", it: "Italian", tr: "Turkish" };
export const TIMEZONES = ["UTC", "America/Los_Angeles", "America/Denver", "America/Chicago", "America/New_York", "America/Sao_Paulo", "Europe/London", "Europe/Paris", "Europe/Berlin", "Europe/Moscow", "Africa/Cairo", "Asia/Dubai", "Asia/Kolkata", "Asia/Bangkok", "Asia/Singapore", "Asia/Shanghai", "Asia/Tokyo", "Australia/Sydney", "Pacific/Auckland"];
