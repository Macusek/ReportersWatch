import type { HealthResponse } from "./generated/api";
export type { HealthResponse } from "./generated/api";
import type {
  SessionResponse,
  JobResponse,
  ReporterProfile,
  LoginRequest,
  ReviewResponse,
  MaskCorrection as GeneratedMaskCorrection,
  RetentionResponse,
  UncertaintyPreviewRequest,
  CorrectionRequest,
  AdapterReadiness,
} from "./generated/api";
export type AuthSession = SessionResponse;
export type { AdapterReadiness };
export type Job = JobResponse;
export type Profile = ReporterProfile;
export type Feature = JobResponse["selected_features"][number];
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
function errorText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (
    detail &&
    typeof detail === "object" &&
    "message" in detail &&
    typeof detail.message === "string"
  )
    return detail.message;
  // Do not echo Pydantic input: validation errors may contain passwords or TOTP.
  return "Żądanie odrzucone. Sprawdź dane formularza i uprawnienia.";
}
async function responseFor(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      ...init,
      credentials: "same-origin",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new ApiError(
      0,
      "Nie można połączyć się z API. Sprawdź połączenie i spróbuj ponownie.",
    );
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, errorText(body.detail));
  }
  return response;
}
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await responseFor(path, init);
  if (response.status === 204) return undefined as T;
  return response.json();
}
export const getSession = (signal?: AbortSignal) =>
  request<AuthSession>("auth/me", { signal });
export const getTestMode = (signal: AbortSignal) =>
  request<{ enabled: boolean }>("auth/test-mode", { signal });
export const login = (values: LoginRequest) =>
  request<AuthSession>("auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(values),
  });
export const logout = (csrf: string) =>
  request<void>("auth/logout", {
    method: "POST",
    headers: { "X-CSRF-Token": csrf },
  });
export const getJobs = (signal?: AbortSignal) =>
  request<{ items: Job[]; total: number }>("jobs", { signal });
export const getJob = (id: string, signal?: AbortSignal) =>
  request<Job>(`jobs/${encodeURIComponent(id)}`, { signal });
export const getHealth = (signal?: AbortSignal) =>
  request<HealthResponse>("health", { signal });
export const getAdapters = (signal?: AbortSignal) =>
  request<AdapterReadiness>("adapters", { signal });
export const getProfiles = (signal?: AbortSignal) =>
  request<{ items: Profile[]; total: number }>("reporter-profiles", { signal });
export function upload(
  file: File,
  features: Feature[],
  profile: string,
  csrf: string,
): Promise<Job> {
  const body = new FormData();
  body.append("file", file);
  features.forEach((feature) => body.append("features", feature));
  if (profile) body.append("reporter_profile_id", profile);
  return request<Job>("jobs", {
    method: "POST",
    body,
    headers: { "X-CSRF-Token": csrf },
  });
}
export type Review = ReviewResponse & {
  events: NonNullable<ReviewResponse["events"]>;
  adapters: NonNullable<ReviewResponse["adapters"]>;
  width: NonNullable<ReviewResponse["width"]> | null;
  height: NonNullable<ReviewResponse["height"]> | null;
};
export const getReview = async (
  id: string,
  signal?: AbortSignal,
): Promise<Review> => {
  const value = await request<ReviewResponse>(
    `jobs/${encodeURIComponent(id)}/review`,
    { signal },
  );
  return {
    ...value,
    events: value.events ?? [],
    adapters: value.adapters ?? [],
    width: value.width ?? null,
    height: value.height ?? null,
  };
};
export type MaskCorrection = GeneratedMaskCorrection;
export type ReviewBox = GeneratedMaskCorrection["bbox"];

export async function previewUncertainty(
  id: string,
  value: UncertaintyPreviewRequest,
  csrf: string,
  signal: AbortSignal,
) {
  const response = await responseFor(
    `jobs/${encodeURIComponent(id)}/uncertainty/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(value),
      signal,
    },
  );
  const receipt = response.headers.get("X-Review-Receipt");
  if (
    !receipt ||
    !response.headers.get("Content-Type")?.startsWith("video/mp4")
  ) {
    throw new Error("Serwer nie potwierdził chronionego podglądu.");
  }
  return { receipt, blob: await response.blob() };
}
const mutate = <T>(
  path: string,
  value: unknown,
  csrf: string,
  method = "POST",
) =>
  request<T>(path, {
    method,
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify(value),
  });
export const saveCorrections = (
  id: string,
  version: number,
  masks: MaskCorrection[],
  csrf: string,
  protectedBatch?: Pick<
    CorrectionRequest,
    "protected_changes" | "protected_reason" | "protected_acknowledged"
  >,
) =>
  mutate<Job>(
    `jobs/${encodeURIComponent(id)}/corrections`,
    { version, masks, ...protectedBatch },
    csrf,
  );
export const approveJob = (id: string, version: number, csrf: string) =>
  mutate<Job>(
    `jobs/${encodeURIComponent(id)}/approve`,
    { version, acknowledged: true },
    csrf,
  );
export const getRetention = (signal?: AbortSignal) =>
  request<RetentionResponse>("settings/retention", { signal });
export const setRetention = (seconds: number, csrf: string) =>
  mutate<RetentionResponse>("settings/retention", { seconds }, csrf, "PUT");
async function binary(
  path: string,
  value: unknown,
  csrf: string,
): Promise<Blob> {
  const response = await responseFor(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify(value),
  });
  try {
    const blob = await response.blob();
    const disposition = response.headers.get("content-disposition") ?? "";
    const name =
      /filename="([^"]+)"/i.exec(disposition)?.[1] ??
      /filename=([^;]+)/i.exec(disposition)?.[1];
    if (name)
      downloadNames.set(blob, name.slice(0, 180).replace(/[^\w.-]/g, "_"));
    return blob;
  } catch {
    throw new ApiError(
      0,
      "Pobieranie przerwano. Nie zapisano niepełnego pliku.",
    );
  }
}
const downloadNames = new WeakMap<Blob, string>();
export const exportJob = (id: string, version: number, csrf: string) =>
  binary(`jobs/${encodeURIComponent(id)}/export`, { version }, csrf);
export const recoverJob = (
  id: string,
  totp: string,
  reason: string,
  csrf: string,
) => binary(`jobs/${encodeURIComponent(id)}/recover`, { totp, reason }, csrf);
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = (downloadNames.get(blob) ?? filename).replace(
    /[^\w.-]/g,
    "_",
  );
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
