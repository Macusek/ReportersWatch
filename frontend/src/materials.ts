import type { Job } from "./api";

export const statusLabels = {
  NEW: "Nowe zadanie",
  VALIDATING: "Sprawdzanie pliku",
  QUEUED: "W kolejce",
  PROCESSING: "Anonimizacja",
  IN_REVIEW: "Do przeglądu",
  APPROVED: "Zatwierdzony",
  EXPORTED: "Wyeksportowany",
  FAILED: "Błąd przetwarzania",
  SAFE_BLOCKED: "Bezpiecznie zablokowany",
  EXPIRED: "Wygasł",
} satisfies Record<Job["status"], string>;

export const isProcessing = (job: Job) =>
  ["NEW", "VALIDATING", "QUEUED", "PROCESSING"].includes(job.status);
export const canReview = (job: Job) =>
  job.preview_available &&
  ["IN_REVIEW", "APPROVED", "EXPORTED"].includes(job.status);

export function materialName(job: Job) {
  return (
    job.display_name ||
    (job.status === "EXPIRED"
      ? "Materiał wygasł"
      : job.metadata.audio_codec && !job.metadata.video_codec
        ? "Materiał audio bez nazwy"
        : "Materiał bez nazwy")
  );
}

export const materialPath = (id: string) =>
  `/materials/${encodeURIComponent(id)}`;
export const displayDate = (date: string) =>
  new Date(date).toLocaleString("pl-PL", {
    dateStyle: "medium",
    timeStyle: "short",
  });
