import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const session = {
  user: { id: "editor-id", login: "test-editor", role: "EDITOR" },
  csrf_token: "csrf-fixture",
};
const job = {
  id: "job-fixture",
  status: "SAFE_BLOCKED",
  selected_features: ["FACE", "TEXT", "VOICE"],
  reporter_profile_id: null,
  created_at: "2026-12-09T12:00:00Z",
  expires_at: "2026-12-10T12:00:00Z",
  version: 1,
  metadata: {
    container: "mov,mp4",
    duration_ms: 1000,
    video_codec: "h264",
    audio_codec: "aac",
    width: 1280,
    height: 720,
  },
  demo: true,
  warning: "Brak wyniku anonimowego",
};
const response = (body: unknown, status = 200) => ({
  ok: status < 400,
  status,
  json: async () => body,
});
function install(override?: (path: string, init?: RequestInit) => unknown) {
  const mock = vi.fn(async (path: string, init?: RequestInit) => {
    const special = override?.(path, init);
    if (special !== undefined) return special;
    if (path.endsWith("auth/me") || path.endsWith("auth/login"))
      return response(session);
    if (path.endsWith("auth/logout")) return response(null, 204);
    if (path.endsWith("health"))
      return response({ status: "ok", api: "ok", db: "ok" });
    if (path.endsWith("reporter-profiles"))
      return response({
        items: [
          {
            id: "demo-reporter",
            display_name: "Reporter demo — placeholder",
            is_placeholder: true,
          },
        ],
        total: 1,
      });
    return response({ items: [], total: 0 });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}
afterEach(() => vi.unstubAllGlobals());

describe("protected studio shell", () => {
  it("requires both password and TOTP and submits credentials only to the API", async () => {
    const mock = install((path) =>
      path.endsWith("auth/me")
        ? response({ detail: "Brak sesji" }, 401)
        : undefined,
    );
    render(<App />);
    await userEvent.type(await screen.findByLabelText("Login"), "editor");
    await userEvent.type(screen.getByLabelText("Hasło"), "synthetic-password");
    await userEvent.type(screen.getByLabelText("Kod TOTP"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "Zaloguj się" }));
    expect(
      await screen.findByText("Tu pojawią się Twoje materiały"),
    ).toBeInTheDocument();
    const call = mock.mock.calls.find(([path]) => path.endsWith("auth/login"))!;
    expect(JSON.parse(String(call[1]?.body))).toEqual({
      login: "editor",
      password: "synthetic-password",
      totp: "123456",
    });
    expect(call[1]?.credentials).toBe("same-origin");
    expect(
      mock.mock.calls.every(
        ([, options]) => options?.credentials === "same-origin",
      ),
    ).toBe(true);
  });
  it("restores session, loads empty dashboard, and focuses heading", async () => {
    install();
    render(<App />);
    expect(
      await screen.findByText("Tu pojawią się Twoje materiały"),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
    expect(screen.getByText("API: ok · DB: ok")).toBeInTheDocument();
  });
  it("shows dashboard loading while API is pending", async () => {
    install((path) =>
      path.endsWith("/jobs") ? new Promise(() => {}) : undefined,
    );
    render(<App />);
    expect(await screen.findByText("Wczytywanie zadań")).toBeInTheDocument();
  });
  it("shows API errors and permits retry", async () => {
    let failing = true;
    install((path) =>
      path.endsWith("/jobs") && failing
        ? response({ detail: "API niedostępne" }, 503)
        : undefined,
    );
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Nie udało się pobrać danych",
    );
    failing = false;
    await userEvent.click(
      screen.getByRole("button", { name: "Spróbuj ponownie" }),
    );
    expect(
      await screen.findByText("Tu pojawią się Twoje materiały"),
    ).toBeInTheDocument();
  });
  it("reports DB unavailable honestly", async () => {
    install((path) =>
      path.endsWith("health")
        ? response({ status: "degraded", api: "ok", db: "unavailable" })
        : undefined,
    );
    render(<App />);
    expect(await screen.findByText("Baza niedostępna")).toBeInTheDocument();
  });
  it("uploads one file with repeated features and CSRF, then displays safe blocked metadata", async () => {
    const mock = install((path, init) =>
      path.endsWith("/jobs") && init?.method === "POST"
        ? response(job, 201)
        : undefined,
    );
    render(<App />);
    await userEvent.upload(
      await screen.findByLabelText("Plik do importu"),
      new File(["synthetic"], "test.mp4", { type: "video/mp4" }),
    );
    expect(
      (screen.getByLabelText("Plik do importu") as HTMLInputElement).files,
    ).toHaveLength(1);
    await userEvent.selectOptions(
      screen.getByLabelText("Profil reportera"),
      "demo-reporter",
    );
    // jsdom 27 treats uploaded required files as invalid; browser validation is covered by Playwright.
    fireEvent.submit(screen.getByLabelText("Plik do importu").closest("form")!);
    expect(await screen.findByText("Szczegóły zadania")).toBeInTheDocument();
    const init = mock.mock.calls.find(
      ([path, value]) => path.endsWith("/jobs") && value?.method === "POST",
    )![1]!;
    expect(init.headers).toEqual({ "X-CSRF-Token": "csrf-fixture" });
    expect((init.body as FormData).getAll("features")).toEqual([
      "FACE",
      "TEXT",
      "VOICE",
    ]);
    expect((init.body as FormData).get("reporter_profile_id")).toBe(
      "demo-reporter",
    );
    expect(
      screen.queryByRole("link", { name: /eksport|pobierz/i }),
    ).not.toBeInTheDocument();
  });
  it("requires at least one feature before upload", async () => {
    const mock = install();
    render(<App />);
    await userEvent.upload(
      await screen.findByLabelText("Plik do importu"),
      new File(["x"], "test.mp3", { type: "audio/mpeg" }),
    );
    for (const name of ["Twarz", "Tekst", "Głos"])
      await userEvent.click(screen.getByLabelText(name, { exact: true }));
    // jsdom 27 treats uploaded required files as invalid; browser validation is covered by Playwright.
    fireEvent.submit(screen.getByLabelText("Plik do importu").closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "co najmniej jedną",
    );
    expect(
      mock.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(0);
  });
  it("hides import from recovery role and does not pretend recovery exists", async () => {
    install((path) =>
      path.endsWith("auth/me")
        ? response({
            ...session,
            user: { ...session.user, role: "ORIGINAL_RECOVERY" },
          })
        : undefined,
    );
    render(<App />);
    expect(
      await screen.findByText("Rola ORIGINAL_RECOVERY"),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Plik do importu")).not.toBeInTheDocument();
  });
  it("handles safe backend import errors and moves focus to the error", async () => {
    install((path, init) =>
      path.endsWith("/jobs") && init?.method === "POST"
        ? response({ detail: { message: "Uszkodzony plik" } }, 422)
        : undefined,
    );
    render(<App />);
    await userEvent.upload(
      await screen.findByLabelText("Plik do importu"),
      new File(["bad"], "bad.mp4", { type: "video/mp4" }),
    );
    // jsdom 27 treats uploaded required files as invalid; browser validation is covered by Playwright.
    fireEvent.submit(screen.getByLabelText("Plik do importu").closest("form")!);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Uszkodzony plik");
    await waitFor(() => expect(alert).toHaveFocus());
  });
  it("does not echo sensitive validation input from login errors", async () => {
    install((path) =>
      path.endsWith("auth/me")
        ? response({}, 401)
        : path.endsWith("auth/login")
          ? response({ detail: [{ input: "private-secret", msg: "bad" }] }, 422)
          : undefined,
    );
    render(<App />);
    await userEvent.type(await screen.findByLabelText("Login"), "editor");
    await userEvent.type(screen.getByLabelText("Hasło"), "private-secret");
    await userEvent.type(screen.getByLabelText("Kod TOTP"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "Zaloguj się" }));
    expect(await screen.findByRole("alert")).not.toHaveTextContent(
      "private-secret",
    );
    expect(screen.getByLabelText("Kod TOTP")).toHaveValue("");
  });
  it("sends CSRF on logout and returns to MFA login", async () => {
    const mock = install();
    render(<App />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Wyloguj" }),
    );
    expect(await screen.findByLabelText("Kod TOTP")).toBeInTheDocument();
    expect(
      mock.mock.calls.find(([path]) => path.endsWith("auth/logout"))![1]
        ?.headers,
    ).toEqual({ "X-CSRF-Token": "csrf-fixture" });
  });
  it("returns to login when a protected request loses its session", async () => {
    install((path) =>
      path.endsWith("/jobs") ? response({ detail: "expired" }, 401) : undefined,
    );
    render(<App />);
    expect(await screen.findByLabelText("Kod TOTP")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Sesja wygasła");
  });
  it("polls queued jobs until review and opens only the ready protected draft", async () => {
    let imported = false;
    const queued = {
      ...job,
      status: "QUEUED",
      preview_available: false,
      processing_error: null,
      status_history: [{ status: "QUEUED", at: job.created_at }],
    };
    const ready = {
      ...queued,
      status: "IN_REVIEW",
      preview_available: true,
      status_history: [
        ...queued.status_history,
        { status: "PROCESSING", at: job.created_at },
        { status: "IN_REVIEW", at: job.created_at },
      ],
    };
    install((path, init) => {
      if (path.endsWith("/jobs") && init?.method === "POST") {
        imported = true;
        return response(queued, 201);
      }
      if (path.endsWith("/jobs") && imported)
        return response({ items: [ready], total: 1 });
      if (path.endsWith("/review"))
        return response({
          job_id: job.id,
          version: 1,
          duration_ms: 1000,
          width: 1280,
          height: 720,
          media_type: "video/mp4",
          preview_url: `/jobs/${job.id}/preview`,
          events: [],
          adapters: [],
          demo: true,
          warning: "Draft fixture",
        });
    });
    render(<App />);
    await userEvent.upload(
      await screen.findByLabelText("Plik do importu"),
      new File(["x"], "queued.mp4", { type: "video/mp4" }),
    );
    fireEvent.submit(screen.getByLabelText("Plik do importu").closest("form")!);
    expect(
      await screen.findByText(/Zaimportowano zadanie.*Status: QUEUED/),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Chroniony podgląd wersji roboczej"),
    ).not.toBeInTheDocument();
    await waitFor(
      () =>
        expect(
          screen.getByLabelText("Chroniony podgląd wersji roboczej"),
        ).toBeInTheDocument(),
      { timeout: 4000 },
    );
    expect(screen.getByText("Historia statusów")).toBeInTheDocument();
  });
  it("does not offer a draft after worker failure", async () => {
    const failed = {
      ...job,
      status: "FAILED",
      preview_available: false,
      processing_error: "Przetwarzanie zablokowane",
      status_history: [],
    };
    install((path, init) =>
      path.endsWith("/jobs") && init?.method === "POST"
        ? response(failed, 201)
        : undefined,
    );
    render(<App />);
    await userEvent.upload(
      await screen.findByLabelText("Plik do importu"),
      new File(["x"], "failed.mp4", { type: "video/mp4" }),
    );
    fireEvent.submit(screen.getByLabelText("Plik do importu").closest("form")!);
    expect(
      await screen.findByText(/Błąd przetwarzania: Przetwarzanie zablokowane/),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Chroniony podgląd wersji roboczej"),
    ).not.toBeInTheDocument();
  });
});
