import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import ReviewPanel from "./ReviewPanel";
import * as api from "./api";
const job: api.Job = {
  id: "review-fixture",
  status: "IN_REVIEW",
  selected_features: ["FACE"],
  reporter_profile_id: null,
  created_at: "2026-12-10T12:00:00Z",
  expires_at: "2026-12-11T12:00:00Z",
  version: 1,
  metadata: { container: "mp4", duration_ms: 2000, width: 1280, height: 720 },
  preview_available: true,
  status_history: [],
  processing_error: null,
  approved_version: null,
  export_available: false,
  statistics: {},
};
const report: api.Review = {
  job_id: job.id,
  corrections: [],
  statistics: {},
  version: 1,
  duration_ms: 2000,
  width: 1280,
  height: 720,
  media_type: "video/mp4",
  preview_url: `/jobs/${job.id}/preview`,
  events: [
    {
      id: "face-1",
      kind: "FACE",
      start_ms: 500,
      end_ms: 1500,
      bbox: { x: 10, y: 20, width: 80, height: 90 },
      track_id: "track-1",
      confidence: null,
      is_placeholder: true,
      adapter: "fixture-face",
    },
  ],
  adapters: [{ name: "fixture-face", modality: "image", is_placeholder: true }],
  demo: true,
  warning: "Syntetyczny fixture. Brak gwarancji jakości.",
};
afterEach(() => vi.restoreAllMocks());
it("keeps dense reports bounded and exposes the last event without a default frame list", async () => {
  const events = Array.from({ length: 140 }, (_, i) => ({
    ...report.events[0],
    id: `independent-${i}`,
    track_id: null,
    start_ms: 20 * i,
    end_ms: 20 * i + 19,
  }));
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    duration_ms: 3000,
    events,
  });
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  expect(
    await screen.findAllByRole("button", { name: /Przejdź do Twarz/ }),
  ).toHaveLength(48);
  expect(
    screen.queryByRole("button", { name: /Skoryguj zdarzenie/ }),
  ).not.toBeInTheDocument();
  await userEvent.click(
    screen.getByRole("button", { name: "Następne segmenty" }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Następne segmenty" }),
  );
  expect(
    screen.getAllByRole("button", { name: /Przejdź do Twarz/ }),
  ).toHaveLength(44);
  await userEvent.click(
    screen.getByText("Szczegółowe wykrycia, adaptery i diagnostyka"),
  );
  expect(
    await screen.findAllByRole("button", { name: /Skoryguj zdarzenie/ }),
  ).toHaveLength(24);
  expect(
    screen.getByRole("button", { name: "Następne wykrycia" }),
  ).toBeEnabled();
});
it("labels the protected interval and offers correction only for ordinary masks", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    events: [
      ...report.events,
      {
        ...report.events[0],
        id: "safe-frame-000003",
        is_fail_safe: true,
        is_placeholder: false,
        bbox: { x: 0, y: 0, width: 1280, height: 720 },
      },
    ],
  });
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  const player = await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej",
  );
  fireEvent.loadedMetadata(player);
  const segment = screen.getByRole("button", {
    name: /Przejdź do Pełna maska/,
  });
  segment.focus();
  await userEvent.keyboard("{Enter}");
  expect(segment).toHaveFocus();
  expect(
    document.querySelector(".review-mask-overlay .protected"),
  ).toBeTruthy();
  expect(screen.getAllByText(/Maska jest chroniona/).length).toBeGreaterThan(0);
  await userEvent.click(
    screen.getByText("Szczegółowe wykrycia, adaptery i diagnostyka"),
  );
  await userEvent.click(await screen.findByLabelText("Tylko wybrany segment"));
  expect(
    await screen.findByRole("button", { name: "Skoryguj zdarzenie face-1" }),
  ).toBeEnabled();
  expect(
    screen.queryByRole("button", { name: /Skoryguj zdarzenie safe-frame/ }),
  ).toBeNull();
});
it("loads only relative protected draft URL and labels placeholders without fake confidence or export", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  const player = await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej",
  );
  expect(player).toHaveAttribute("src", "/api/jobs/review-fixture/preview");
  expect(player).toHaveAttribute("controlslist", "nodownload");
  expect(screen.queryByText("Pewność: brak oceny")).not.toBeInTheDocument();
  await userEvent.click(
    screen.getByText("Szczegółowe wykrycia, adaptery i diagnostyka"),
  );
  expect(await screen.findByText("Pewność: brak oceny")).toBeInTheDocument();
  expect(screen.getByText("Placeholder / fixture")).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: /zatwierdź|eksportuj|pobierz/i }),
  ).not.toBeInTheDocument();
});
it("rejects external or original preview paths", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    preview_url: "https://external.invalid/original.mp4",
  });
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Nieprawidłowy adres",
  );
  expect(
    screen.queryByLabelText("Chroniony podgląd wersji roboczej"),
  ).not.toBeInTheDocument();
});
it("seeks from timeline and edits masks only locally via numeric fields and keyboard", async () => {
  const get = vi.spyOn(api, "getReview").mockResolvedValue(report);
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  const player = (await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej",
  )) as HTMLVideoElement;
  fireEvent.loadedMetadata(player);
  await userEvent.click(
    screen.getByRole("button", { name: /Przejdź do Twarz/ }),
  );
  expect(player.currentTime).toBe(0.5);
  await userEvent.click(
    screen.getByRole("button", { name: "Dodaj lokalną maskę" }),
  );
  const x = screen.getByLabelText("X (px)");
  fireEvent.change(x, { target: { value: "40" } });
  const move = screen.getByRole("button", { name: /Przesuń lokalną maskę 1/ });
  move.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(x).toHaveValue(41);
  fireEvent.change(screen.getByLabelText("Szerokość (px)"), {
    target: { value: "9999" },
  });
  expect(screen.getByLabelText("Szerokość (px)")).toHaveValue(1239);
  fireEvent.timeUpdate(player, { target: { currentTime: 1 } });
  expect(
    document.querySelectorAll(".editor-overlay rect.planned"),
  ).toHaveLength(1);
  expect(
    screen.getByText(/Niezapisane korekty. Nakładki są planem zmian/),
  ).toBeInTheDocument();
  expect(get).toHaveBeenCalledTimes(1);
  await userEvent.click(screen.getByRole("button", { name: /^Usuń$/ }));
  expect(
    document.querySelectorAll(".editor-overlay rect.planned"),
  ).toHaveLength(0);
});
it("blocks local overlay outside its time interval", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  const player = await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej",
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Dodaj lokalną maskę" }),
  );
  fireEvent.change(screen.getByLabelText("Początek (s)"), {
    target: { value: "1" },
  });
  fireEvent.timeUpdate(player, { target: { currentTime: 0.5 } });
  expect(
    document.querySelectorAll(".editor-overlay rect.planned"),
  ).toHaveLength(0);
  fireEvent.timeUpdate(player, { target: { currentTime: 1.5 } });
  expect(
    document.querySelectorAll(".editor-overlay rect.planned"),
  ).toHaveLength(1);
});
it("does not present a numeric placeholder score as confidence", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    events: [{ ...report.events[0], confidence: 0.99 }],
  });
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  await userEvent.click(
    await screen.findByText("Szczegółowe wykrycia, adaptery i diagnostyka"),
  );
  expect(await screen.findByText("Pewność: brak oceny")).toBeInTheDocument();
  expect(screen.queryByText(/0.99/)).not.toBeInTheDocument();
});

it("keeps precise VFR correction coordinates and times on a later frame of a grouped segment", async () => {
  const first = { ...report.events[0], start_ms: 477, end_ms: 553 };
  const second = {
    ...first,
    id: "face-next",
    start_ms: 553,
    end_ms: 582,
    bbox: { x: 65, y: 23, width: 82, height: 91 },
  };
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    events: [first, second],
  });
  const save = vi
    .spyOn(api, "saveCorrections")
    .mockResolvedValue({ ...job, version: 2, status: "QUEUED" });
  const updated = vi.fn();
  render(
    <ReviewPanel
      job={job}
      onUnauthorized={vi.fn()}
      onJobUpdated={updated}
      session={
        {
          csrf_token: "mock",
          user: { id: "demo", login: "demo", role: "EDITOR" },
        } as api.AuthSession
      }
    />,
  );
  const player = await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej",
  );
  fireEvent.loadedMetadata(player);
  const buttons = screen.getAllByRole("button", { name: /Przejdź do Twarz/ });
  expect(buttons).toHaveLength(1);
  await userEvent.click(buttons[0]);
  expect((player as HTMLVideoElement).currentTime).toBe(0.477);
  fireEvent.timeUpdate(player, { target: { currentTime: 0.553 } });
  await userEvent.click(
    screen.getByText("Szczegółowe wykrycia, adaptery i diagnostyka"),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Skoryguj zdarzenie face-next" }),
  );
  expect(screen.getByLabelText("X (px)")).toHaveValue(65);
  expect(screen.getByLabelText("Początek (s)")).toHaveValue(0.553);
  expect(screen.getByLabelText("Koniec (s)")).toHaveValue(0.582);
  expect(
    screen.getByRole("button", { name: "Eksportuj wersję 1" }),
  ).toBeDisabled();
  await userEvent.click(
    screen.getByRole("button", { name: "Zapisz wszystkie korekty" }),
  );
  expect(save).toHaveBeenCalledWith(
    job.id,
    1,
    [
      expect.objectContaining({
        event_id: second.id,
        bbox: second.bbox,
        start_ms: 553,
        end_ms: 582,
      }),
    ],
    "mock",
  );
  expect(updated).toHaveBeenCalledWith(
    expect.objectContaining({ version: 2, status: "QUEUED" }),
  );
});
it("reports media playback errors without an original fallback", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  const player = await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej",
  );
  fireEvent.error(player);
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Brak podglądu oryginału",
  );
  expect(
    screen.getByRole("button", { name: "Dodaj lokalną maskę" }),
  ).toBeDisabled();
});
it("handles protected review session expiration", async () => {
  vi.spyOn(api, "getReview").mockRejectedValue(
    new api.ApiError(401, "expired"),
  );
  const unauthorized = vi.fn();
  render(<ReviewPanel job={job} onUnauthorized={unauthorized} />);
  await waitFor(() => expect(unauthorized).toHaveBeenCalled());
});
it("renders the authenticated audio draft with seek events and no image mask controls", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    media_type: "audio/mpeg",
    width: null,
    height: null,
    events: [{ ...report.events[0], kind: "VOICE", bbox: null }],
  });
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  const player = (await screen.findByLabelText(
    "Chroniony podgląd wersji roboczej audio",
  )) as HTMLAudioElement;
  fireEvent.loadedMetadata(player);
  await userEvent.click(
    screen.getByRole("button", { name: /Przejdź do Transformacja głosu/ }),
  );
  expect(player.currentTime).toBe(0.5);
  expect(player).toHaveAttribute("src", "/api/jobs/review-fixture/preview");
  expect(
    screen.queryByRole("button", { name: "Dodaj lokalną maskę" }),
  ).not.toBeInTheDocument();
});
it("shows expired review failure and never mounts a player", async () => {
  vi.spyOn(api, "getReview").mockRejectedValue(
    new api.ApiError(410, "Dane wygasły"),
  );
  render(<ReviewPanel job={job} onUnauthorized={vi.fn()} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Dane wygasły");
  expect(document.querySelector("video,audio")).toBeNull();
  expect(
    screen.getByRole("button", { name: "Ponów pobranie podglądu" }),
  ).toBeInTheDocument();
});
