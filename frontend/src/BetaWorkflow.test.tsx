import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import * as api from "./api";
import ReviewPanel from "./ReviewPanel";
import RecoveryControl from "./RecoveryControl";
import RetentionSettings from "./RetentionSettings";
const session: api.AuthSession = {
  user: { id: "editor", login: "synthetic-editor", role: "EDITOR" },
  csrf_token: "csrf-fixture",
};
const job: api.Job = {
  id: "beta-job",
  status: "IN_REVIEW",
  version: 1,
  selected_features: ["FACE"],
  reporter_profile_id: null,
  created_at: "2026-12-13T00:00:00Z",
  expires_at: "2026-12-14T00:00:00Z",
  metadata: { container: "mp4", duration_ms: 2000, width: 1280, height: 720 },
  status_history: [],
  preview_available: true,
  processing_error: null,
  approved_version: null,
  export_available: false,
  statistics: {},
};
const report: api.Review = {
  job_id: job.id,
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
      bbox: { x: 10, y: 20, width: 80, height: 90 },
      start_ms: 0,
      end_ms: 1000,
      is_placeholder: true,
      adapter: "fixture",
    },
  ],
  adapters: [],
  demo: true,
  warning: "Synthetic fixture",
  corrections: [],
  statistics: {},
};
afterEach(() => vi.restoreAllMocks());
it("requires explicit current-version acknowledgement and never enables export before approval", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  const approve = vi.spyOn(api, "approveJob").mockResolvedValue({
    ...job,
    status: "APPROVED",
    approved_version: 1,
    export_available: true,
  });
  const updated = vi.fn();
  render(
    <ReviewPanel
      job={job}
      session={session}
      onUnauthorized={vi.fn()}
      onJobUpdated={updated}
    />,
  );
  await screen.findByLabelText("Chroniony podgląd wersji roboczej");
  expect(
    screen.getByRole("button", { name: "Zatwierdź wersję 1" }),
  ).toBeDisabled();
  expect(
    screen.getByRole("button", { name: "Eksportuj wersję 1" }),
  ).toBeDisabled();
  await userEvent.click(
    screen.getByRole("checkbox", { name: /Przejrzałem bieżącą wersję/ }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Zatwierdź wersję 1" }),
  );
  expect(approve).toHaveBeenCalledWith(job.id, 1, session.csrf_token);
  expect(updated).toHaveBeenCalled();
});
it("loads saved corrections and posts the full modified model with current version", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue({
    ...report,
    corrections: [
      {
        id: "saved-mask",
        event_id: null,
        kind: "TEXT",
        start_ms: 0,
        end_ms: 2000,
        bbox: { x: 20, y: 30, width: 40, height: 50 },
      },
    ],
  });
  const save = vi.spyOn(api, "saveCorrections").mockResolvedValue({
    ...job,
    version: 2,
    status: "QUEUED",
    preview_available: false,
  });
  render(
    <ReviewPanel
      job={job}
      session={session}
      onUnauthorized={vi.fn()}
      onJobUpdated={vi.fn()}
    />,
  );
  expect(await screen.findByLabelText("X (px)")).toHaveValue(20);
  fireEvent.change(screen.getByLabelText("X (px)"), {
    target: { value: "35" },
  });
  expect(screen.getByRole("checkbox", { name: /Przejrzałem/ })).toBeDisabled();
  await userEvent.click(
    screen.getByRole("button", { name: "Zapisz wszystkie korekty" }),
  );
  expect(save).toHaveBeenCalledWith(
    job.id,
    1,
    [
      {
        id: "saved-mask",
        event_id: null,
        kind: "TEXT",
        start_ms: 0,
        end_ms: 2000,
        bbox: { x: 35, y: 30, width: 40, height: 50 },
      },
    ],
    session.csrf_token,
  );
});
it("creates an event override and a new added mask without silently approving", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  const save = vi
    .spyOn(api, "saveCorrections")
    .mockResolvedValue({ ...job, version: 2, status: "QUEUED" });
  const approve = vi.spyOn(api, "approveJob");
  render(<ReviewPanel job={job} session={session} onUnauthorized={vi.fn()} />);
  await userEvent.click(
    await screen.findByText("Szczegółowe wykrycia, adaptery i diagnostyka"),
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "Skoryguj zdarzenie face-1" }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Dodaj lokalną maskę" }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Zapisz wszystkie korekty" }),
  );
  const masks = save.mock.calls[0][2];
  expect(masks).toHaveLength(2);
  expect(masks[0].event_id).toBe("face-1");
  expect(masks[1].event_id).toBeNull();
  expect(approve).not.toHaveBeenCalled();
});
it("refreshes current job on stale approval and keeps export blocked", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  vi.spyOn(api, "approveJob").mockRejectedValue(
    new api.ApiError(409, "Wersja zmieniona"),
  );
  vi.spyOn(api, "getJob").mockResolvedValue({
    ...job,
    version: 2,
    status: "QUEUED",
    preview_available: false,
  });
  const updated = vi.fn();
  render(
    <ReviewPanel
      job={job}
      session={session}
      onUnauthorized={vi.fn()}
      onJobUpdated={updated}
    />,
  );
  await userEvent.click(
    await screen.findByRole("checkbox", { name: /Przejrzałem/ }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Zatwierdź wersję 1" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Wersja zmieniona",
  );
  await waitFor(() =>
    expect(updated).toHaveBeenCalledWith(
      expect.objectContaining({ version: 2 }),
    ),
  );
  expect(
    screen.getByRole("button", { name: "Eksportuj wersję 1" }),
  ).toBeDisabled();
});
it("downloads binary only for approved current version and refreshes EXPORTED state", async () => {
  vi.spyOn(api, "getReview").mockResolvedValue(report);
  const blob = new Blob(["synthetic result"], { type: "video/mp4" });
  const exportJob = vi.spyOn(api, "exportJob").mockResolvedValue(blob);
  const download = vi.spyOn(api, "downloadBlob").mockImplementation(() => {});
  vi.spyOn(api, "getJob").mockResolvedValue({
    ...job,
    status: "EXPORTED",
    approved_version: 1,
    export_available: true,
  });
  render(
    <ReviewPanel
      job={{
        ...job,
        status: "APPROVED",
        approved_version: 1,
        export_available: true,
      }}
      session={session}
      onUnauthorized={vi.fn()}
    />,
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "Eksportuj wersję 1" }),
  );
  expect(exportJob).toHaveBeenCalledWith(job.id, 1, session.csrf_token);
  expect(download).toHaveBeenCalledWith(
    blob,
    expect.stringContaining("-v1.mp4"),
  );
});
it.each(["EDITOR", "ADMIN", "ORIGINAL_RECOVERY"] as const)(
  "offers recovery with fresh MFA and reason for %s",
  async (role) => {
    const recover = vi
      .spyOn(api, "recoverJob")
      .mockResolvedValue(
        new Blob(["synthetic original"], { type: "video/mp4" }),
      );
    vi.spyOn(api, "downloadBlob").mockImplementation(() => {});
    render(
      <RecoveryControl
        job={job}
        session={{ ...session, user: { ...session.user, role } }}
        onUnauthorized={vi.fn()}
      />,
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Odzyskaj oryginał" }),
    );
    await userEvent.type(
      screen.getByLabelText("Uzasadnienie odzyskania"),
      "Test syntetyczny odzyskania",
    );
    await userEvent.type(screen.getByLabelText("Świeży kod TOTP"), "123456");
    await userEvent.click(
      screen.getByRole("button", { name: "Potwierdź i pobierz oryginał" }),
    );
    expect(recover).toHaveBeenCalledWith(
      job.id,
      "123456",
      "Test syntetyczny odzyskania",
      session.csrf_token,
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  },
);
it("keeps authenticated session after wrong recovery MFA and clears code", async () => {
  vi.spyOn(api, "recoverJob").mockRejectedValue(
    new api.ApiError(401, "Błędny kod MFA"),
  );
  vi.spyOn(api, "getSession").mockResolvedValue(session);
  const unauthorized = vi.fn();
  render(
    <RecoveryControl
      job={job}
      session={session}
      onUnauthorized={unauthorized}
    />,
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Odzyskaj oryginał" }),
  );
  await userEvent.type(
    screen.getByLabelText("Uzasadnienie odzyskania"),
    "Test syntetyczny odzyskania",
  );
  await userEvent.type(screen.getByLabelText("Świeży kod TOTP"), "123456");
  await userEvent.click(
    screen.getByRole("button", { name: "Potwierdź i pobierz oryginał" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent("Błędny kod MFA");
  expect(screen.getByLabelText("Świeży kod TOTP")).toHaveValue("");
  expect(unauthorized).not.toHaveBeenCalled();
});
it("allows ADMIN retention update only for future jobs", async () => {
  vi.spyOn(api, "getRetention").mockResolvedValue({ seconds: 86400 });
  const put = vi.spyOn(api, "setRetention").mockResolvedValue({ seconds: 5 });
  render(
    <RetentionSettings
      session={{ ...session, user: { ...session.user, role: "ADMIN" } }}
      onUnauthorized={vi.fn()}
    />,
  );
  const input = await screen.findByLabelText(
    "Retencja nowych importów (sekundy)",
  );
  fireEvent.change(input, { target: { value: "5" } });
  await userEvent.click(
    screen.getByRole("button", { name: "Zapisz retencję" }),
  );
  expect(put).toHaveBeenCalledWith(5, session.csrf_token);
  expect(await screen.findByRole("status")).toHaveTextContent(
    "Terminy istniejących zadań nie zmieniły się",
  );
});
