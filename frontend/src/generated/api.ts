// Generated from contracts/openapi.json. Run npm run api:generate.
export type AdapterInfo = { "name": string; "modality": "image" | "audio"; "is_placeholder": boolean }

export type BoundingBox = { "x": number; "y": number; "width": number; "height": number }

export type ContractResponse = { "version"?: "0.3.0"; "roles": Array<Role>; "statuses": Array<JobStatus>; "mode"?: "demo-foundation" }

export type HTTPValidationError = { "detail"?: Array<ValidationError> }

export type HealthResponse = { "status": "ok" | "degraded"; "api"?: "ok"; "db": "ok" | "unavailable" }

export type JobListResponse = { "items": Array<JobResponse>; "total": number }

export type JobResponse = { "id": string; "status": JobStatus; "selected_features": Array<"FACE" | "TEXT" | "VOICE">; "reporter_profile_id": (string | null); "created_at": string; "expires_at": string; "version": number; "metadata": MetadataResponse; "demo"?: true; "warning"?: string; "status_history": Array<StatusHistoryEntry>; "preview_available": boolean; "processing_error": (string | null) }

export type JobStatus = "NEW" | "VALIDATING" | "QUEUED" | "PROCESSING" | "IN_REVIEW" | "APPROVED" | "EXPORTED" | "FAILED" | "SAFE_BLOCKED" | "EXPIRED"
export const JOBSTATUS_VALUES = ["NEW","VALIDATING","QUEUED","PROCESSING","IN_REVIEW","APPROVED","EXPORTED","FAILED","SAFE_BLOCKED","EXPIRED"] as const

export type LoginRequest = { "login": string; "password": string; "totp": string }

export type MetadataResponse = { "container": string; "duration_ms": number; "video_codec"?: (string | null); "audio_codec"?: (string | null); "width"?: (number | null); "height"?: (number | null) }

export type ReporterProfile = { "id"?: "demo-reporter"; "display_name"?: string; "is_placeholder"?: true }

export type ReporterProfilesResponse = { "items": Array<ReporterProfile>; "total": number }

export type ReviewEvent = { "start_ms": number; "end_ms": number; "id": string; "kind": "FACE" | "PLATE" | "TEXT" | "AUDIO_PII" | "VOICE"; "bbox"?: (BoundingBox | null); "track_id"?: (string | null); "confidence"?: (number | null); "is_placeholder": boolean; "adapter": string }

export type ReviewResponse = { "duration_ms": number; "width"?: (number | null); "height"?: (number | null); "media_type": "video/mp4" | "audio/mpeg"; "events"?: Array<ReviewEvent>; "adapters"?: Array<AdapterInfo>; "demo"?: boolean; "warning": string; "job_id": string; "version": number; "preview_url": string }

export type Role = "EDITOR" | "ADMIN" | "ORIGINAL_RECOVERY"
export const ROLE_VALUES = ["EDITOR","ADMIN","ORIGINAL_RECOVERY"] as const

export type SessionResponse = { "user": UserResponse; "csrf_token": string }

export type StatusHistoryEntry = { "status": JobStatus; "at": string }

export type UserResponse = { "id": string; "login": string; "role": Role }

export type ValidationError = { "loc": Array<(string | number)>; "msg": string; "type": string; "input"?: unknown; "ctx"?: Record<string, unknown> }
