// Generated from contracts/openapi.json. Run npm run api:generate.
export type AdapterInfo = { "name": string; "modality": "image" | "audio"; "is_placeholder": boolean }

export type AdapterReadiness = { "worker_ready"?: boolean; "FACE"?: boolean; "TEXT"?: boolean; "VOICE"?: boolean }

export type ApproveRequest = { "version": number; "acknowledged": true }

export type BoundingBox = { "x": number; "y": number; "width": number; "height": number }

export type CodedMediaErrorResponse = { "detail": string; "code"?: (MediaErrorCode | null) }

export type ContractResponse = { "version"?: "0.4.0"; "roles": Array<Role>; "statuses": Array<JobStatus>; "mode"?: "demo-foundation" }

export type CorrectionRequest = { "version": number; "masks": Array<MaskCorrection>; "protected_changes"?: Array<GrantedCorrection>; "protected_acknowledged"?: (true | null); "protected_reason"?: (string | null) }

export type GrantedCorrection = { "start_ms": number; "end_ms": number; "receipt": string; "decision": "remove" | "replace"; "boxes"?: Array<BoundingBox>; "timed_boxes"?: Array<TimedMask>; "grant_start_ms": number; "grant_end_ms": number }

export type HTTPValidationError = { "detail"?: Array<ValidationError> }

export type HealthResponse = { "status": "ok" | "degraded"; "api"?: "ok"; "db": "ok" | "unavailable" }

export type JobListResponse = { "items": Array<JobResponse>; "total": number }

export type JobResponse = { "id": string; "display_name"?: (string | null); "status": JobStatus; "selected_features": Array<"FACE" | "TEXT" | "VOICE">; "reporter_profile_id": (string | null); "created_at": string; "expires_at": string; "version": number; "metadata": MetadataResponse; "demo"?: true; "warning"?: string; "status_history": Array<StatusHistoryEntry>; "preview_available": boolean; "processing_error": (string | null); "processing_error_code"?: (MediaErrorCode | null); "approved_version": (number | null); "export_available": boolean; "statistics": Statistics; "processing_stage"?: (JobStage | null) }

export type JobStage = { "name": Stage; "at": string }

export type JobStatus = "NEW" | "VALIDATING" | "QUEUED" | "PROCESSING" | "IN_REVIEW" | "APPROVED" | "EXPORTED" | "FAILED" | "SAFE_BLOCKED" | "EXPIRED"
export const JOBSTATUS_VALUES = ["NEW","VALIDATING","QUEUED","PROCESSING","IN_REVIEW","APPROVED","EXPORTED","FAILED","SAFE_BLOCKED","EXPIRED"] as const

export type LoginRequest = { "login": string; "password": string; "totp"?: (string | null) }

export type ManualVerification = { "start_ms": number; "end_ms": number; "boxes"?: Array<BoundingBox>; "timed_boxes"?: Array<TimedMask> }

export type MaskCorrection = { "start_ms": number; "end_ms": number; "bbox": BoundingBox; "keyframes"?: Array<MaskKeyframe>; "id": string; "event_id"?: (string | null); "track_id"?: (string | null); "operation"?: "replace" | "remove"; "kind": "FACE" | "PLATE" | "TEXT" }

export type MaskKeyframe = { "at_ms": number; "bbox": BoundingBox }

export type MediaErrorCode = "INVALID_MEDIA" | "OCR_ADAPTER_UNAVAILABLE" | "ASR_ADAPTER_UNAVAILABLE" | "ASR_INFERENCE_FAILED" | "WORKER_UNAVAILABLE" | "REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE" | "UNSUPPORTED_VFR" | "RESOURCE_BUDGET_EXCEEDED" | "MEDIA_DECODE_FAILED" | "FAIL_SAFE_MASK_PROTECTED" | "OFFLINE_PROCESSING_FAILED"
export const MEDIAERRORCODE_VALUES = ["INVALID_MEDIA","OCR_ADAPTER_UNAVAILABLE","ASR_ADAPTER_UNAVAILABLE","ASR_INFERENCE_FAILED","WORKER_UNAVAILABLE","REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE","UNSUPPORTED_VFR","RESOURCE_BUDGET_EXCEEDED","MEDIA_DECODE_FAILED","FAIL_SAFE_MASK_PROTECTED","OFFLINE_PROCESSING_FAILED"] as const

export type MetadataResponse = { "container": string; "duration_ms": number; "video_codec"?: (string | null); "audio_codec"?: (string | null); "width"?: (number | null); "height"?: (number | null) }

export type RecoveryRequest = { "totp": string; "reason": string }

export type ReporterProfile = { "id"?: "demo-reporter"; "display_name"?: string; "is_placeholder"?: true }

export type ReporterProfilesResponse = { "items": Array<ReporterProfile>; "total": number }

export type RetentionResponse = { "seconds": number }

export type ReviewEvent = { "start_ms": number; "end_ms": number; "id": string; "kind": "FACE" | "PLATE" | "TEXT" | "AUDIO_PII" | "VOICE"; "bbox"?: (BoundingBox | null); "track_id"?: (string | null); "confidence"?: (number | null); "is_placeholder": boolean; "adapter": string; "is_fail_safe"?: boolean }

export type ReviewResponse = { "duration_ms": number; "width"?: (number | null); "height"?: (number | null); "media_type": "video/mp4" | "audio/mpeg"; "events"?: Array<ReviewEvent>; "adapters"?: Array<AdapterInfo>; "demo"?: boolean; "warning": string; "manual_verifications"?: Array<ManualVerification>; "job_id": string; "version": number; "preview_url": string; "corrections": Array<MaskCorrection>; "statistics": Statistics }

export type Role = "EDITOR" | "ADMIN" | "ORIGINAL_RECOVERY"
export const ROLE_VALUES = ["EDITOR","ADMIN","ORIGINAL_RECOVERY"] as const

export type SessionResponse = { "user": UserResponse; "csrf_token": string; "synthetic_clip_review"?: boolean }

export type Stage = "PREPARE" | "VIDEO" | "AUDIO_DECODE" | "ASR" | "AUDIO_REDACT" | "ENCODE" | "STORE"
export const STAGE_VALUES = ["PREPARE","VIDEO","AUDIO_DECODE","ASR","AUDIO_REDACT","ENCODE","STORE"] as const

export type Statistics = { "face_count"?: number; "plate_count"?: number; "text_count"?: number; "audio_pii_count"?: number; "voice_count"?: number; "processing_ms"?: (number | null) }

export type StatusHistoryEntry = { "status": JobStatus; "at": string }

export type TimedMask = { "start_ms": number; "end_ms": number; "bbox": BoundingBox; "keyframes"?: Array<MaskKeyframe> }

export type UncertaintyDecisionRequest = { "start_ms": number; "end_ms": number; "receipt": string; "decision": "remove" | "replace"; "boxes"?: Array<BoundingBox>; "timed_boxes"?: Array<TimedMask>; "version": number; "acknowledged": true; "reason": string }

export type UncertaintyPreviewRequest = { "version": number; "start_ms": number; "end_ms": number; "totp"?: (string | null); "reason": string }

export type UserResponse = { "id": string; "login": string; "role": Role }

export type ValidationError = { "loc": Array<(string | number)>; "msg": string; "type": string; "input"?: unknown; "ctx"?: Record<string, unknown> }

export type VersionRequest = { "version": number }
