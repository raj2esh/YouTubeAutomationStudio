export interface ApiErrorBody { message: string; category: string; code: string; timestamp: string; retryable: boolean; suggested_action: string | null; video_id?: string | null; job_id?: string | null; details?: { fields?: { field: string; message: string }[] } }

export interface Metadata {
  version: number; title: string; description: string; tags: string[]; hashtags: string[]; category_id: string; language: string; thumbnail_path: string | null;
  made_for_kids: boolean; contains_synthetic_media: boolean; ai_provider: string | null; ai_model: string | null; ai_generated: boolean; manually_edited: boolean;
  generation_timestamp: string | null; suggestions: { titles?: string[]; pinned_comment?: string; thumbnail_concept?: string; thumbnail_texts?: string[] }; created_at: string;
}
export interface JobBrief {
  id: string; status: string; progress_percent: number; bytes_uploaded: number; total_bytes: number; attempt_count: number; max_attempts: number; youtube_video_id: string | null;
  last_error: string | null; error_code: string | null; suggested_action: string | null; retryable: boolean | null; thumbnail_status: string | null; thumbnail_error: string | null;
  privacy_status: string; publish_at: string | null; next_retry_at: string | null; completed_at: string | null;
}
export interface Video {
  id: string; original_filename: string; file_size: number; sha256_hash: string; duration_seconds: number | null; width: number | null; height: number | null; aspect_ratio: number | null;
  frame_rate: number | null; video_codec: string | null; audio_codec: string | null; has_audio: boolean; resolution: string | null; classification: "LONG_FORM" | "SHORT" | "REVIEW_REQUIRED";
  classification_confidence: number | null; classification_reason: string | null; status: string; topic: string | null; transcript: string | null; summary: string | null;
  copy_number: number; created_at: string; updated_at: string; title: string | null; meta: Metadata | null; job: JobBrief | null; has_thumbnail: boolean; youtube_url: string | null;
}
export interface Paged<T> { items: T[]; total: number; page: number; page_size: number }
export interface QueueJob extends JobBrief { video_id: string; title: string; filename: string; has_thumbnail: boolean; priority: number; error_category: string | null; started_at: string | null; youtube_url: string | null; created_at: string }
export interface QueueResponse { paused: boolean; connected: boolean; quota_blocked_until: string | null; jobs: QueueJob[] }
export interface Problem { field: string; message: string }
export interface ImportResult { filename: string; status: "imported" | "duplicate" | "rejected"; error: string | null; duplicate_of: string | null; video: Video | null }
export interface ScheduleItem { id: string; video_id: string; scheduled_at_utc: string; timezone: string; publish_privacy: string; status: string; title: string | null; thumbnail: boolean; video_status: string | null; display_time: string | null }
export interface YouTubeStatus { client_configured: boolean; client_secrets_path: string; connected: boolean; status: string; scopes: string[]; channel?: { id: string; title: string; thumbnail: string | null }; connected_at?: string; last_verified_at?: string | null }
export interface DashboardStats {
  totals: { videos: number; shorts: number; pending_approval: number; queued: number; uploading: number; uploaded: number; failed: number; scheduled: number };
  upload_activity: { date: string; uploads: number }[]; recent_videos: Video[]; pending_approvals: Video[]; upcoming: ScheduleItem[]; timezone: string;
}
export interface AppSettings {
  default_language: string; default_privacy: string; timezone: string; upload_concurrency: number; chunk_size_mb: number; max_attempts: number; queue_paused: boolean; auto_upload_after_approval: boolean;
  ai_provider: string; ai_endpoint: string; ai_model: string; ai_temperature: number; ai_max_tokens: number; ai_timeout_seconds: number; creator_tone: string; title_style: string; creator_name: string;
  onboarding_complete: boolean; import_roots: string[];
}
export interface SettingsResponse { settings: AppSettings; storage: Record<string, string>; categories: Record<string, string>; external_ai_api_enabled: boolean }
export interface AiStatus { provider: string; available: boolean; detail: string; models: string[]; selected_model: string }
export interface ActivityItem { id: string; event_type: string; message: string; video_id: string | null; upload_job_id: string | null; details: Record<string, unknown>; created_at: string }
export interface Analytics { jobs: { total: number; completed: number; failed: number; success_rate: number | null }; avg_upload_seconds: number | null; bytes_uploaded: number; videos_by_status: Record<string, number>; videos_by_type: Record<string, number>; note: string }
export interface ReviewResponse { video: Video; metadata_version: number; fingerprint: string; problems: Problem[]; active_approval: string | null; timezone: string; classification_note: string }
