import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
const session = {
  user: { id: "editor-fixture", login: "synthetic-editor", role: "EDITOR" },
  csrf_token: "csrf-fixture",
};
const job = {
  id: "job-fixture",
  status: "SAFE_BLOCKED",
  selected_features: ["FACE", "TEXT", "VOICE"],
  reporter_profile_id: "demo-reporter",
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
  warning: "Pipeline anonimizacji nie jest gotowy. Eksport jest zablokowany.",
};
async function mockApi(page: Page, invalid = false) {
  let signedIn = false;
  let jobs: (typeof job)[] = [];
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/auth/me")
      return route.fulfill({
        status: signedIn ? 200 : 401,
        json: signedIn ? session : { detail: "Brak sesji" },
      });
    if (path === "/api/auth/login") {
      signedIn = true;
      return route.fulfill({ json: session });
    }
    if (path === "/api/auth/logout") {
      signedIn = false;
      return route.fulfill({ status: 204 });
    }
    if (path === "/api/health")
      return route.fulfill({ json: { status: "ok", api: "ok", db: "ok" } });
    if (path === "/api/reporter-profiles")
      return route.fulfill({
        json: {
          items: [
            {
              id: "demo-reporter",
              display_name: "Reporter demo — placeholder",
              is_placeholder: true,
            },
          ],
          total: 1,
        },
      });
    if (path === "/api/jobs" && route.request().method() === "POST") {
      expect(route.request().headers()["x-csrf-token"]).toBe("csrf-fixture");
      if (invalid)
        return route.fulfill({
          status: 422,
          json: { detail: "Plik nie ma poprawnej sygnatury." },
        });
      jobs = [job];
      return route.fulfill({ status: 201, json: job });
    }
    if (path.startsWith("/api/jobs/")) return route.fulfill({ json: job });
    if (path === "/api/jobs")
      return route.fulfill({ json: { items: jobs, total: jobs.length } });
    return route.fulfill({ status: 404 });
  });
}
async function loginFixture(page: Page) {
  await page.getByLabel("Login", { exact: true }).fill("synthetic-editor");
  await page
    .getByLabel("Hasło", { exact: true })
    .fill("synthetic-only-password");
  await page.getByLabel("Kod TOTP", { exact: true }).fill("123456");
  await page.getByRole("button", { name: "Zaloguj się", exact: true }).click();
}
test("MFA form, empty dashboard, multipart upload, blocked detail, keyboard and mobile", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByLabel("Kod TOTP")).toBeVisible();
  await page.screenshot({
    path: "../reports/sprint-03/artifacts/login.png",
    fullPage: true,
  });
  await loginFixture(page);
  await expect(page.getByText("Tu pojawią się Twoje materiały")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await page.getByLabel("Plik do importu").setInputFiles({
    name: "synthetic.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("mocked synthetic bytes; real media tested separately"),
  });
  await page.getByLabel("Profil reportera").selectOption("demo-reporter");
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("heading", { name: "Szczegóły zadania" }),
  ).toBeVisible();
  await expect(page.getByText("1280 × 720", { exact: false })).toBeVisible();
  await expect(page.getByRole("status")).toContainText("SAFE_BLOCKED");
  await expect(
    page.getByRole("link", { name: /eksport|pobierz/i }),
  ).toHaveCount(0);
  await page.screenshot({
    path: "../reports/sprint-03/artifacts/dashboard-mocked.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../reports/sprint-03/artifacts/dashboard-mobile-mocked.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Wyloguj" }).click();
  await expect(page.getByLabel("Kod TOTP")).toBeVisible();
});
test("invalid upload is rejected visibly; checkbox selection is required", async ({
  page,
}) => {
  await mockApi(page, true);
  await page.goto("/");
  await loginFixture(page);
  await page.getByLabel("Plik do importu").setInputFiles({
    name: "corrupt.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("bad"),
  });
  for (const label of ["Twarz", "Tekst", "Głos"])
    await page.getByLabel(label, { exact: true }).uncheck();
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).click();
  await expect(page.getByRole("alert")).toContainText("co najmniej jedną");
  await page.getByLabel("Twarz", { exact: true }).check();
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).click();
  await expect(page.getByRole("alert")).toContainText("sygnatury");
  await expect(page.getByRole("alert")).toBeFocused();
});

test("queued processing review timeline and unsaved local mask corrections", async ({
  page,
}) => {
  await mockApi(page);
  let imported = false;
  let polls = 0;
  const history = [
    "NEW",
    "VALIDATING",
    "QUEUED",
    "PROCESSING",
    "IN_REVIEW",
  ].map((status, index) => ({
    status,
    at: new Date(Date.UTC(2026, 11, 10, 12, 0, index)).toISOString(),
  }));
  const ready = {
    ...job,
    status: "IN_REVIEW",
    preview_available: true,
    processing_error: null,
    status_history: history,
    metadata: { ...job.metadata, duration_ms: 2000 },
    warning: "Syntetyczny draft, bez gwarancji jakości.",
  };
  const report = {
    job_id: job.id,
    version: 1,
    duration_ms: 2000,
    width: 1280,
    height: 720,
    media_type: "video/mp4",
    preview_url: `/jobs/${job.id}/preview`,
    events: [
      {
        id: "event-1",
        kind: "FACE",
        start_ms: 500,
        end_ms: 1500,
        bbox: { x: 10, y: 20, width: 80, height: 90 },
        track_id: "track-fixture",
        confidence: null,
        is_placeholder: true,
        adapter: "fixture-face",
      },
    ],
    adapters: [
      { name: "fixture-face", modality: "image", is_placeholder: true },
    ],
    demo: true,
    warning: ready.warning,
  };
  const media = await readFile("../demo_data/synthetic.mp4");
  await page.route("**/api/jobs**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/preview")) {
      const range = route.request().headers()["range"];
      if (range) {
        const parts = /^bytes=(\d+)-(\d*)$/.exec(range);
        if (!parts) return route.fulfill({ status: 416 });
        const start = Number(parts[1]);
        const end = parts[2]
          ? Math.min(Number(parts[2]), media.length - 1)
          : media.length - 1;
        return route.fulfill({
          status: 206,
          contentType: "video/mp4",
          headers: {
            "Content-Range": `bytes ${start}-${end}/${media.length}`,
            "Accept-Ranges": "bytes",
          },
          body: media.subarray(start, end + 1),
        });
      }
      return route.fulfill({
        contentType: "video/mp4",
        headers: { "Accept-Ranges": "bytes" },
        body: media,
      });
    }
    if (path.endsWith("/review")) return route.fulfill({ json: report });
    if (path === "/api/jobs" && route.request().method() === "POST") {
      imported = true;
      return route.fulfill({
        status: 201,
        json: {
          ...ready,
          status: "QUEUED",
          preview_available: false,
          status_history: history.slice(0, 3),
        },
      });
    }
    if (path === "/api/jobs") {
      if (!imported) return route.fulfill({ json: { items: [], total: 0 } });
      polls++;
      return route.fulfill({
        json: {
          items: [
            {
              ...ready,
              ...(polls < 2
                ? {
                    status: "PROCESSING",
                    preview_available: false,
                    status_history: history.slice(0, 4),
                  }
                : {}),
            },
          ],
          total: 1,
        },
      });
    }
    return route.fulfill({ json: ready });
  });
  await page.goto("/");
  await loginFixture(page);
  await page.getByLabel("Plik do importu").setInputFiles({
    name: "synthetic.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("mock upload"),
  });
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).click();
  await expect(
    page.getByText(/Zaimportowano zadanie.*Status: QUEUED/),
  ).toBeVisible();
  await expect(
    page.getByText("PROCESSING", { exact: true }).first(),
  ).toBeVisible({ timeout: 5000 });
  const player = page.getByLabel("Chroniony podgląd wersji roboczej", {
    exact: true,
  });
  await expect(player).toBeVisible({ timeout: 7000 });
  await expect(page.getByText("Pewność: brak oceny")).toBeVisible();
  await expect
    .poll(
      () =>
        player.evaluate((element) => (element as HTMLVideoElement).readyState),
      { timeout: 10000 },
    )
    .toBeGreaterThan(0);
  await page.getByRole("button", { name: /Przejdź do Twarz/ }).click();
  await expect
    .poll(() =>
      player.evaluate((element) => (element as HTMLVideoElement).currentTime),
    )
    .toBeCloseTo(0.5, 1);
  await page.getByRole("button", { name: "Dodaj lokalną maskę" }).click();
  await page.getByLabel("X (px)", { exact: true }).fill("25");
  await page.getByRole("button", { name: /Przesuń lokalną maskę 1/ }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByLabel("X (px)", { exact: true })).toHaveValue("26");
  await expect(page.locator(".local-mask-overlay span")).toHaveCount(1);
  await expect
    .poll(
      () =>
        player.evaluate((element) => (element as HTMLVideoElement).readyState),
      { timeout: 10000 },
    )
    .toBeGreaterThanOrEqual(2);
  await player.evaluate(
    () =>
      new Promise((resolveFrame) =>
        requestAnimationFrame(() => requestAnimationFrame(resolveFrame)),
      ),
  );
  await expect(
    page.getByText(/Korekty lokalne, niezapisane i niewygenerowane/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /eksportuj|zatwierdź|zapisz korekty/i }),
  ).toHaveCount(0);
  await page.locator(".review-panel").screenshot({
    path: "../reports/sprint-03/artifacts/review-mocked.png",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.locator(".review-panel").screenshot({
    path: "../reports/sprint-03/artifacts/review-mobile-mocked.png",
  });
});

test("worker failure never reveals a preview or original fallback", async ({
  page,
}) => {
  await mockApi(page);
  await page.route("**/api/jobs", async (route) =>
    route.request().method() === "POST"
      ? route.fulfill({
          status: 201,
          json: {
            ...job,
            status: "FAILED",
            preview_available: false,
            processing_error:
              "Adapter wymagany przez politykę jest niedostępny.",
            status_history: [],
          },
        })
      : route.fulfill({ json: { items: [], total: 0 } }),
  );
  await page.goto("/");
  await loginFixture(page);
  await page.getByLabel("Plik do importu").setInputFiles({
    name: "failed.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("mock upload"),
  });
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).click();
  await expect(
    page.getByText(/Błąd przetwarzania: Adapter wymagany/),
  ).toBeVisible();
  await expect(page.locator("video, audio")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: /eksportuj|zatwierdź|pobierz/i }),
  ).toHaveCount(0);
});
