import type { HealthResponse } from "./generated/api";
export type { HealthResponse } from "./generated/api";
import type {
  SessionResponse,
  JobResponse,
  ReporterProfile,
  LoginRequest,
  ReviewResponse,
} from "./generated/api";
export type AuthSession = SessionResponse;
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
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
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
  if (response.status === 204) return undefined as T;
  return response.json();
}
export const getSession = (signal?: AbortSignal) =>
  request<AuthSession>("auth/me", { signal });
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
export const getJob = (id: string) =>
  request<Job>(`jobs/${encodeURIComponent(id)}`);
export const getHealth = (signal?: AbortSignal) =>
  request<HealthResponse>("health", { signal });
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
