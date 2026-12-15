import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("beta saved correction regenerates version and approval gates binary export", async ({
  page,
}) => {
  const session = {
    user: { id: "editor", login: "synthetic-beta", role: "EDITOR" },
    csrf_token: "csrf-fixture",
  };
  const bytes = await readFile("../demo_data/synthetic.mp4");
  let job = {
    id: "beta-fixture",
    status: "IN_REVIEW",
    version: 1,
    selected_features: ["FACE"],
    reporter_profile_id: null,
    created_at: "2026-12-13T00:00:00Z",
    expires_at: "2026-12-20T00:00:00Z",
    metadata: {
      container: "mp4",
      video_codec: "h264",
      audio_codec: "aac",
      duration_ms: 2000,
      width: 1280,
      height: 720,
    },
    status_history: [],
    preview_available: true,
    processing_error: null,
    approved_version: null as number | null,
    export_available: false,
    statistics: { face_count: 1, text_count: 0, processing_ms: 1234 },
  };
  let corrections: unknown[] = [];
  let regenerating = false;
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/auth/me") return route.fulfill({ json: session });
    if (path === "/api/health")
      return route.fulfill({ json: { status: "ok", api: "ok", db: "ok" } });
    if (path === "/api/reporter-profiles")
      return route.fulfill({ json: { items: [], total: 0 } });
    if (path.endsWith("/corrections")) {
      expect(request.headers()["x-csrf-token"]).toBe(session.csrf_token);
      const body = request.postDataJSON();
      expect(body.version).toBe(job.version);
      corrections = body.masks;
      job = {
        ...job,
        version: job.version + 1,
        status: "QUEUED",
        preview_available: false,
        approved_version: null,
        export_available: false,
      };
      regenerating = true;
      return route.fulfill({ json: job });
    }
    if (path.endsWith("/approve")) {
      expect(request.postDataJSON()).toEqual({
        version: job.version,
        acknowledged: true,
      });
      job = {
        ...job,
        status: "APPROVED",
        approved_version: job.version,
        export_available: true,
      };
      return route.fulfill({ json: job });
    }
    if (path.endsWith("/export")) {
      if (!job.export_available)
        return route.fulfill({
          status: 409,
          json: { detail: "Bieżąca wersja nie jest zatwierdzona." },
        });
      job = { ...job, status: "EXPORTED" };
      return route.fulfill({
        contentType: "video/mp4",
        headers: {
          "Content-Disposition": 'attachment; filename="synthetic-export.mp4"',
        },
        body: bytes,
      });
    }
    if (path.endsWith("/review"))
      return route.fulfill({
        json: {
          job_id: job.id,
          version: job.version,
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
              confidence: null,
              adapter: "fixture",
            },
          ],
          adapters: [
            { name: "fixture", modality: "image", is_placeholder: true },
          ],
          demo: true,
          warning: "Syntetyczny test beta.",
          corrections,
          statistics: job.statistics,
        },
      });
    if (path.endsWith("/preview")) {
      const range = /^bytes=(\d+)-(\d*)$/.exec(
        request.headers()["range"] ?? "",
      );
      if (range) {
        const start = Number(range[1]);
        const end = range[2]
          ? Math.min(Number(range[2]), bytes.length - 1)
          : bytes.length - 1;
        return route.fulfill({
          status: 206,
          contentType: "video/mp4",
          headers: {
            "Accept-Ranges": "bytes",
            "Content-Range": `bytes ${start}-${end}/${bytes.length}`,
          },
          body: bytes.subarray(start, end + 1),
        });
      }
      return route.fulfill({ contentType: "video/mp4", body: bytes });
    }
    if (path === `/api/jobs/${job.id}`) {
      if (regenerating) {
        regenerating = false;
        job = { ...job, status: "IN_REVIEW", preview_available: true };
      }
      return route.fulfill({ json: job });
    }
    if (path === "/api/jobs")
      return route.fulfill({ json: { items: [job], total: 1 } });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.locator('a[href="/materials/beta-fixture"]').click();
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 1" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Dodaj lokalną maskę" }).click();
  await page.getByText("Zaawansowane współrzędne", { exact: true }).click();
  await page.getByLabel("X (px)", { exact: true }).fill("40");
  await page.getByRole("button", { name: "Zapisz wszystkie korekty" }).click();
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 2" }),
  ).toBeVisible({ timeout: 7000 });
  await page.getByText("Zaawansowane współrzędne", { exact: true }).click();
  await expect(page.getByLabel("X (px)", { exact: true })).toHaveValue("40");
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 2" }),
  ).toBeDisabled();
  await page
    .getByRole("checkbox", { name: /Przejrzałem bieżącą wersję 2/ })
    .check();
  await page.getByRole("button", { name: "Zatwierdź wersję 2" }).click();
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 2" }),
  ).toBeEnabled();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Eksportuj wersję 2" }).click();
  expect((await download).suggestedFilename()).toBe("synthetic-export.mp4");
  await expect(
    page.getByText("Wyeksportowany", { exact: true }).first(),
  ).toBeVisible();
  await page.getByText("Zaawansowane współrzędne", { exact: true }).click();
  await page.getByLabel("X (px)", { exact: true }).fill("60");
  await page.getByRole("button", { name: "Zapisz wszystkie korekty" }).click();
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 3" }),
  ).toBeVisible({ timeout: 7000 });
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 3" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("checkbox", { name: /Przejrzałem bieżącą wersję 3/ }),
  ).not.toBeChecked();
  await page.locator(".editor-workspace").screenshot({
    path:
      (process.env.RW_E2E_ARTIFACT_DIR ?? "../reports/sprint-04/artifacts") +
      "/frontend-beta-mocked.png",
  });
});
