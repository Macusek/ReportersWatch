// Generated from contracts/openapi.json. Run npm run api:generate.
export type ContractResponse = { version?: "0.1.0"; roles: Array<Role>; statuses: Array<JobStatus>; mode?: "demo-foundation" }

export type HealthResponse = { status: "ok" | "degraded"; api?: "ok"; db: "ok" | "unavailable" }

export type JobListResponse = { items: Array<MediaJobSummary>; total: number }

export type JobStatus = "NEW" | "VALIDATING" | "QUEUED" | "PROCESSING" | "IN_REVIEW" | "APPROVED" | "EXPORTED" | "FAILED" | "SAFE_BLOCKED" | "EXPIRED"
export const JOBSTATUS_VALUES = ["NEW","VALIDATING","QUEUED","PROCESSING","IN_REVIEW","APPROVED","EXPORTED","FAILED","SAFE_BLOCKED","EXPIRED"] as const

export type MediaJobSummary = { id: string; status: JobStatus; expires_at: string; version: number }

export type Role = "EDITOR" | "ADMIN" | "ORIGINAL_RECOVERY"
export const ROLE_VALUES = ["EDITOR","ADMIN","ORIGINAL_RECOVERY"] as const
