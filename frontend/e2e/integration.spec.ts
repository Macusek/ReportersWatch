import { createHmac } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
test.use({ trace: "off", screenshot: "off", video: "off" });
interface Account {
  login: string;
  password: string;
  totp_secret: string;
  role: string;
}
function totp(secret: string, now = Date.now()): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = secret
    .toUpperCase()
    .replace(/=+$/, "")
    .split("")
    .map((char) => {
      const index = alphabet.indexOf(char);
      if (index < 0) throw new Error("Invalid private TOTP fixture");
      return index.toString(2).padStart(5, "0");
    })
    .join("");
  const key = Buffer.from(
    bits.match(/.{8}/g)!.map((byte) => parseInt(byte, 2)),
  );
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(now / 30000)));
  const digest = createHmac("sha1", key).update(counter).digest();
  const offset = digest[19] & 15;
  return ((digest.readUInt32BE(offset) & 0x7fffffff) % 1000000)
    .toString()
    .padStart(6, "0");
}
async function privateLogin(page: Page, account: Account) {
  // Wait for a fresh step to avoid replay of a code consumed by an earlier run.
  await new Promise((resolveWait) =>
    setTimeout(resolveWait, 31000 - (Date.now() % 30000)),
  );
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.getByLabel("Kod TOTP")).toBeVisible();
  // Assign uncontrolled form inputs in one evaluation; private values are never
  // included in locator.fill call logs, screenshots, traces, or attachments.
  await page.evaluate(
    (values) => {
      for (const [name, value] of Object.entries(values)) {
        const input = document.querySelector<HTMLInputElement>(
          `input[name="${name}"]`,
        );
        if (!input) throw new Error("Login input unavailable");
        input.value = value;
      }
    },
    {
      login: account.login,
      password: account.password,
      totp: totp(account.totp_secret),
    },
  );
  try {
    await page
      .getByRole("button", { name: "Zaloguj się", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: "Moje materiały", exact: true }),
    ).toBeVisible();
  } finally {
    // Error-context snapshots must never retain real MFA form values either.
    await page
      .evaluate(() => {
        document
          .querySelectorAll<HTMLInputElement>(
            'input[name="password"], input[name="totp"]',
          )
          .forEach((input) => {
            input.value = "";
          });
      })
      .catch(() => undefined);
  }
}
test("real MFA, encrypted import MP4/MOV/MP3, invalid files and session", async ({
  page,
  context,
}) => {
  test.setTimeout(150000);
  test.skip(
    !process.env.RW_E2E_BASE_URL || !process.env.RW_E2E_CREDENTIALS_FILE,
    "Requires running Compose and private credential fixture; no mocked API in this test.",
  );
  const privateData = JSON.parse(
    await readFile(process.env.RW_E2E_CREDENTIALS_FILE!, "utf8"),
  ) as { accounts: Account[] };
  const editor = privateData.accounts.find(
    (account) => account.role === "EDITOR",
  );
  const recovery = privateData.accounts.find(
    (account) => account.role === "ORIGINAL_RECOVERY",
  );
  if (!editor || !recovery)
    throw new Error("Required private role fixtures are missing");
  const ready = await context.request.get("/api/ready");
  expect(ready.status()).toBe(200);
  expect((await context.request.get("/api/jobs")).status()).toBe(401);
  await privateLogin(page, editor);
  console.info("Real editor MFA verified; starting browser import.");
  await expect(
    page.getByRole("heading", { name: "Moje materiały" }),
  ).toBeVisible();
  const cookie = (await context.cookies()).find(
    (value) => value.name === "rw_session",
  );
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Strict");
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(resolve("../demo_data/synthetic.mp4"));
  await page.getByLabel("Profil reportera").selectOption("demo-reporter");
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  await expect(
    page.getByRole("heading", { name: "synthetic.mp4", exact: true }),
  ).toBeVisible();
  await expect(page).toHaveURL(/\/materials\/[a-f0-9-]+$/);
  await page.screenshot({
    path:
      (process.env.RW_E2E_ARTIFACT_DIR ?? "../reports/sprint-04/artifacts") +
      "/frontend-dashboard-compose.png",
    fullPage: true,
  });
  const me = await context.request.get("/api/auth/me");
  const session = await me.json();
  const headers = { "X-CSRF-Token": session.csrf_token };
  for (const extension of ["mov", "mp3"]) {
    console.info(`Checking real ${extension.toUpperCase()} import.`);
    const imported = await context.request.post("/api/jobs", {
      headers,
      multipart: {
        file: {
          name: `synthetic.${extension}`,
          mimeType: extension === "mp3" ? "audio/mpeg" : "video/quicktime",
          buffer: await readFile(
            resolve(`../demo_data/synthetic.${extension}`),
          ),
        },
        features: "VOICE",
      },
    });
    expect(imported.status()).toBe(201);
    const job = await imported.json();
    expect(["QUEUED", "PROCESSING", "SAFE_BLOCKED", "FAILED"]).toContain(
      job.status,
    );
    expect(job.selected_features).toEqual(["VOICE"]);
    expect((await context.request.get(`/api/jobs/${job.id}`)).status()).toBe(
      200,
    );
    expect(JSON.stringify(job)).not.toMatch(
      /storage_path|encrypted_path|password|totp_secret/,
    );
  }
  for (const fixture of [
    { name: "corrupt.mp4", buffer: Buffer.from("not media") },
    {
      name: "fake.mp4",
      buffer: await readFile(resolve("../demo_data/synthetic.mp3")),
    },
  ]) {
    console.info("Checking invalid media rejection.");
    const rejected = await context.request.post("/api/jobs", {
      headers,
      multipart: {
        file: { ...fixture, mimeType: "video/mp4" },
        features: "FACE",
      },
    });
    expect(rejected.status()).toBe(422);
  }
  expect(
    (
      await context.request.post("/api/jobs", {
        multipart: {
          file: {
            name: "x.mp4",
            mimeType: "video/mp4",
            buffer: Buffer.from("bad"),
          },
          features: "FACE",
        },
      })
    ).status(),
  ).toBe(403);
  await page.reload();
  console.info("Checking session restore and logout.");
  await expect(
    page.getByRole("heading", { name: "synthetic.mp4", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Moje materiały" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Moje materiały", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Wyloguj" }).click();
  await expect(page.getByLabel("Kod TOTP")).toBeVisible();
  expect((await context.request.get("/api/jobs")).status()).toBe(401);
});

test("real recovery role is denied upload", async ({ page, context }) => {
  test.setTimeout(120000);
  test.skip(
    !process.env.RW_E2E_BASE_URL || !process.env.RW_E2E_CREDENTIALS_FILE,
    "Requires running Compose and private credential fixture.",
  );
  const privateData = JSON.parse(
    await readFile(process.env.RW_E2E_CREDENTIALS_FILE!, "utf8"),
  ) as { accounts: Account[] };
  const account = privateData.accounts.find(
    (item) => item.role === "ORIGINAL_RECOVERY",
  );
  if (!account) throw new Error("Required private recovery fixture missing");
  await privateLogin(page, account);
  console.info("Real recovery MFA verified; checking denied import.");
  await expect(page.getByRole("link", { name: "Nowe zadanie" })).toHaveCount(0);
  await expect(page.getByLabel("Plik do importu")).toHaveCount(0);
  const session = await (await context.request.get("/api/auth/me")).json();
  const forbidden = await context.request.post("/api/jobs", {
    headers: { "X-CSRF-Token": session.csrf_token },
    multipart: {
      file: {
        name: "x.mp4",
        mimeType: "video/mp4",
        buffer: Buffer.from("bad"),
      },
      features: "FACE",
    },
  });
  expect(forbidden.status()).toBe(403);
  await page.getByRole("button", { name: "Wyloguj" }).click();
  await expect(page.getByLabel("Kod TOTP")).toBeVisible();
});

test("real queued worker review protected Range player and local-only corrections", async ({
  page,
  context,
}) => {
  test.setTimeout(150000);
  test.skip(
    !process.env.RW_E2E_BASE_URL || !process.env.RW_E2E_CREDENTIALS_FILE,
    "Requires Compose worker and private credential fixture.",
  );
  const privateData = JSON.parse(
    await readFile(process.env.RW_E2E_CREDENTIALS_FILE!, "utf8"),
  ) as { accounts: Account[] };
  const editor = privateData.accounts.find(
    (account) => account.role === "EDITOR",
  );
  if (!editor) throw new Error("Required private editor fixture missing");
  await privateLogin(page, editor);
  const createdResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/jobs" &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(resolve("../demo_data/offline-demo.mp4"));
  await page.getByLabel("Profil reportera").selectOption("demo-reporter");
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  const imported = await createdResponse;
  expect(imported.status()).toBe(201);
  const created = await imported.json();
  expect(["QUEUED", "PROCESSING", "IN_REVIEW"]).toContain(created.status);
  console.info(
    "Canonical synthetic fixture accepted; waiting for real worker review.",
  );
  const player = page.getByLabel("Chroniony podgląd wersji roboczej", {
    exact: true,
  });
  await expect(player).toBeVisible({ timeout: 60000 });
  const latest = await context.request.get(`/api/jobs/${created.id}`);
  expect(latest.status()).toBe(200);
  const completed = await latest.json();
  expect(completed.status).toBe("IN_REVIEW");
  expect(completed.preview_available).toBe(true);
  for (const status of [
    "NEW",
    "VALIDATING",
    "QUEUED",
    "PROCESSING",
    "IN_REVIEW",
  ])
    expect(
      completed.status_history.some(
        (entry: { status: string }) => entry.status === status,
      ),
    ).toBe(true);
  const reviewResponse = await context.request.get(
    `/api/jobs/${created.id}/review`,
  );
  expect(reviewResponse.status()).toBe(200);
  const review = await reviewResponse.json();
  expect(review.events.length).toBeGreaterThan(0);
  for (const kind of ["FACE", "TEXT", "AUDIO_PII", "VOICE"])
    expect(
      review.events.some((event: { kind: string }) => event.kind === kind),
    ).toBe(true);
  expect(
    review.adapters.some(
      (adapter: { is_placeholder: boolean }) => adapter.is_placeholder,
    ),
  ).toBe(true);
  expect(review.demo).toBe(true);
  expect(JSON.stringify(review)).not.toMatch(
    /transcript|recognized_text|storage_path|encrypted_path|totp_secret/,
  );
  const ranged = await context.request.get(`/api${review.preview_url}`, {
    headers: { Range: "bytes=0-1023" },
  });
  expect(ranged.status()).toBe(206);
  expect(ranged.headers()["cache-control"]).toContain("no-store");
  expect(ranged.headers()["content-range"]).toMatch(/^bytes 0-1023\//);
  await expect
    .poll(
      () =>
        player.evaluate((element) => {
          const video = element as HTMLVideoElement;
          return video.readyState >= 2 && video.videoWidth > 0;
        }),
      { timeout: 15000 },
    )
    .toBe(true);
  await page
    .getByRole("button", { name: /Przejdź do Twarz/ })
    .first()
    .click();
  if (process.env.RW_E2E_ARTIFACT_DIR) {
    await page.locator(".review-timeline").screenshot({
      path: `${process.env.RW_E2E_ARTIFACT_DIR}/rw05-timeline-compose.png`,
    });
  }
  await page.getByRole("button", { name: "Dodaj lokalną maskę" }).click();
  await page.getByText("Zaawansowane współrzędne", { exact: true }).click();
  await page.getByLabel("X (px)", { exact: true }).fill("25");
  await page.getByRole("button", { name: /Przesuń lokalną maskę 1/ }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByLabel("X (px)", { exact: true })).toHaveValue("26");
  await expect(page.locator(".editor-overlay rect.planned")).toHaveCount(1);
  await expect(
    page.getByText(/Niezapisane korekty. Nakładki są planem zmian/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /Eksportuj wersję/ }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: /Zatwierdź wersję/ }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Zapisz wszystkie korekty" }),
  ).toBeEnabled();
  await page.locator(".editor-workspace").screenshot({
    path:
      (process.env.RW_E2E_ARTIFACT_DIR ?? "../reports/sprint-04/artifacts") +
      "/frontend-review-compose.png",
  });
  const unchanged = await (
    await context.request.get(`/api/jobs/${created.id}/review`)
  ).json();
  expect(unchanged.version).toBe(review.version);
  expect(unchanged.events).toEqual(review.events);
  await page.getByRole("button", { name: "Wyloguj" }).click();
  expect(
    (await context.request.get(`/api${review.preview_url}`)).status(),
  ).toBe(401);
  console.info(
    "Worker review, authenticated206, local-only masks and post-logout401 verified.",
  );
});

async function recoverThroughUi(
  page: Page,
  account: Account,
  original: Buffer,
) {
  await page
    .getByRole("button", { name: "Odzyskaj oryginał", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page
    .getByLabel("Uzasadnienie odzyskania")
    .fill("Syntetyczny test beta: kontrola zgodnosci oryginalu.");
  await new Promise((resolveWait) =>
    setTimeout(resolveWait, 31000 - (Date.now() % 30000)),
  );
  await page.getByLabel("Świeży kod TOTP").evaluate((element, code) => {
    (element as HTMLInputElement).value = code;
  }, totp(account.totp_secret));
  try {
    const downloaded = page.waitForEvent("download");
    await page
      .getByRole("button", { name: "Potwierdź i pobierz oryginał" })
      .click();
    const result = await downloaded;
    const path = await result.path();
    if (!path) throw new Error("Recovery download unavailable");
    expect((await readFile(path)).equals(original)).toBe(true);
    await expect(page.getByRole("dialog")).toHaveCount(0);
  } finally {
    await page
      .evaluate(() => {
        document
          .querySelectorAll<HTMLInputElement>(
            'input[name="totp"],input[name="password"]',
          )
          .forEach((input) => {
            input.value = "";
          });
        document
          .querySelectorAll<HTMLTextAreaElement>('textarea[name="reason"]')
          .forEach((input) => {
            input.value = "";
          });
      })
      .catch(() => undefined);
  }
}

test("real beta correction version approval export invalidation and all-role recovery", async ({
  page,
  context,
}) => {
  test.setTimeout(360000);
  test.skip(
    !process.env.RW_E2E_BASE_URL || !process.env.RW_E2E_CREDENTIALS_FILE,
    "Requires fresh beta Compose and private role fixtures.",
  );
  const accounts = (
    JSON.parse(
      await readFile(process.env.RW_E2E_CREDENTIALS_FILE!, "utf8"),
    ) as { accounts: Account[] }
  ).accounts;
  const editor = accounts.find((account) => account.role === "EDITOR");
  const admin = accounts.find((account) => account.role === "ADMIN");
  const recovery = accounts.find(
    (account) => account.role === "ORIGINAL_RECOVERY",
  );
  if (!editor || !admin || !recovery)
    throw new Error("Required private beta role fixtures missing");
  const original = await readFile(resolve("../demo_data/beta-demo.mp4"));
  await privateLogin(page, editor);
  const shots = process.env.RW_E2E_WORKFLOW_SHOTS;
  const importedResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/jobs" &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(resolve("../demo_data/beta-demo.mp4"));
  await page.getByLabel("Profil reportera").selectOption("demo-reporter");
  if (shots) await page.screenshot({ path: `${shots}/import.png` });
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  const imported = await importedResponse;
  expect(imported.status()).toBe(201);
  const initial = await imported.json();
  await expect(page).toHaveURL(new RegExp(`/materials/${initial.id}$`));
  await expect(
    page.getByRole("heading", { name: "beta-demo.mp4", exact: true }),
  ).toBeVisible();
  if (shots) {
    await expect(
      page.getByRole("heading", { name: "Przetwarzanie materiału" }),
    ).toBeVisible();
    await page.screenshot({ path: `${shots}/przetwarzanie.png` });
  }
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 1" }),
  ).toBeVisible({ timeout: 60000 });
  const csrf = (await (await context.request.get("/api/auth/me")).json())
    .csrf_token;
  expect(
    (
      await context.request.post(`/api/jobs/${initial.id}/export`, {
        headers: { "X-CSRF-Token": csrf },
        data: { version: 1 },
      })
    ).status(),
  ).toBe(409);
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 1" }),
  ).toBeDisabled();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 1" }),
  ).toBeVisible();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Moje materiały" })
    .click();
  await expect(page.locator(`a[href="/materials/${initial.id}"]`)).toHaveText(
    "beta-demo.mp4",
  );
  await expect(page.locator(".editor-workspace")).toHaveCount(0);
  if (shots) await page.screenshot({ path: `${shots}/materialy.png` });
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/materials/${initial.id}$`));
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 1" }),
  ).toBeVisible();
  if (shots) {
    await expect
      .poll(() =>
        page
          .locator("video")
          .evaluate((element) => (element as HTMLVideoElement).readyState),
      )
      .toBeGreaterThanOrEqual(2);
    await page.screenshot({ path: `${shots}/edytor.png` });
  }
  await page.getByText("Szczegółowe wykrycia, adaptery i diagnostyka").click();
  await page
    .getByRole("button", { name: /Skoryguj zdarzenie/ })
    .first()
    .click();
  await page.getByRole("button", { name: "Dodaj lokalną maskę" }).click();
  await page.getByText("Zaawansowane współrzędne", { exact: true }).click();
  await page.getByLabel("X (px)", { exact: true }).fill("40");
  const correctionsResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/jobs/${initial.id}/corrections`) &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Zapisz wszystkie korekty" }).click();
  const corrected = await correctionsResponse;
  expect(corrected.status()).toBe(200);
  expect((await corrected.json()).version).toBe(2);
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 2" }),
  ).toBeVisible({ timeout: 60000 });
  const v2 = await (
    await context.request.get(`/api/jobs/${initial.id}/review`)
  ).json();
  expect(v2.corrections).toHaveLength(2);
  expect(
    v2.corrections.some(
      (mask: { event_id: string | null }) => mask.event_id !== null,
    ),
  ).toBe(true);
  expect(
    (
      await context.request.post(`/api/jobs/${initial.id}/export`, {
        headers: { "X-CSRF-Token": csrf },
        data: { version: 2 },
      })
    ).status(),
  ).toBe(409);
  await expect(
    page.getByRole("button", { name: "Zatwierdź wersję 2" }),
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
  const exported = await download;
  expect(exported.suggestedFilename()).toMatch(/\.mp4$/);
  const exportedPath = await exported.path();
  if (!exportedPath) throw new Error("Beta export unavailable");
  expect((await readFile(exportedPath)).length).toBeGreaterThan(1000);
  await expect(
    page.getByText("Wyeksportowany", { exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: /^Lokalna maska 2/ }).click();
  await page.getByText("Zaawansowane współrzędne", { exact: true }).click();
  await expect(page.getByLabel("X (px)", { exact: true })).toHaveValue("40");
  await page.locator(".editor-workspace").screenshot({
    path:
      (process.env.RW_E2E_ARTIFACT_DIR ?? "../reports/sprint-04/artifacts") +
      "/frontend-beta-v2-exported.png",
  });
  await page.getByLabel("X (px)", { exact: true }).fill("60");
  await page.getByRole("button", { name: "Zapisz wszystkie korekty" }).click();
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 3" }),
  ).toBeVisible({ timeout: 60000 });
  const v3 = await (
    await context.request.get(`/api/jobs/${initial.id}`)
  ).json();
  expect(v3.approved_version).toBeNull();
  expect(v3.export_available).toBe(false);
  for (const version of [2, 3])
    expect(
      (
        await context.request.post(`/api/jobs/${initial.id}/export`, {
          headers: { "X-CSRF-Token": csrf },
          data: { version },
        })
      ).status(),
    ).toBe(409);
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 3" }),
  ).toBeDisabled();
  await recoverThroughUi(page, editor, original);
  console.info(
    "Beta correction v2, explicit approval/export, v3 revocation, EDITOR byte-exact recovery verified.",
  );
  await page.getByRole("button", { name: "Wyloguj" }).click();
  for (const account of [admin, recovery]) {
    await privateLogin(page, account);
    await page.locator(`a[href="/materials/${initial.id}"]`).click();
    if (account.role === "ORIGINAL_RECOVERY") {
      await expect(page.locator(".editor-workspace")).toHaveCount(0);
      await expect(page.getByLabel("Plik do importu")).toHaveCount(0);
    }
    if (account.role === "ADMIN") {
      await page.getByRole("link", { name: "Ustawienia" }).click();
      const previous = await (
        await context.request.get("/api/settings/retention")
      ).json();
      await page.getByLabel("Retencja nowych importów (sekundy)").fill("5");
      await page.getByRole("button", { name: "Zapisz retencję" }).click();
      await expect(
        page.getByText(/Zapisano 5 s dla przyszłych importów/),
      ).toBeVisible();
      expect(
        (await (await context.request.get(`/api/jobs/${initial.id}`)).json())
          .expires_at,
      ).toBe(v3.expires_at);
      await page
        .getByLabel("Retencja nowych importów (sekundy)")
        .fill(String(previous.seconds));
      await page.getByRole("button", { name: "Zapisz retencję" }).click();
      await expect(
        page.getByText(
          new RegExp(`Zapisano ${previous.seconds} s dla przyszłych importów`),
        ),
      ).toBeVisible();
      await page.goBack();
    }
    await recoverThroughUi(page, account, original);
    console.info(`Beta ${account.role} byte-exact recovery verified.`);
    await page.getByRole("button", { name: "Wyloguj" }).click();
  }
});

test("real VFR timeline seeks to a nonuniform PTS and saves exact frame correction", async ({
  page,
  context,
}) => {
  test.skip(
    !process.env.RW_E2E_BASE_URL ||
      !process.env.RW_E2E_CREDENTIALS_FILE ||
      !process.env.RW_E2E_VFR_FILE,
  );
  test.setTimeout(120000);
  const { accounts } = JSON.parse(
    await readFile(process.env.RW_E2E_CREDENTIALS_FILE!, "utf8"),
  ) as { accounts: Account[] };
  await privateLogin(
    page,
    accounts.find((account) => account.role === "EDITOR")!,
  );
  const shots = process.env.RW_E2E_REFRESH_SHOTS;
  if (shots) {
    await page.setViewportSize({ width: 1440, height: 1350 });
    await page
      .getByRole("link", { name: "beta-demo.mp4", exact: true })
      .first()
      .click();
    await expect
      .poll(() =>
        page
          .locator("video")
          .evaluate((element) => (element as HTMLVideoElement).readyState),
      )
      .toBeGreaterThanOrEqual(2);
    await expect(
      page.getByRole("heading", { name: "Oś czasu wykryć i transformacji" }),
    ).toBeVisible();
    await page.locator("video").evaluate(async (element) => {
      const video = element as HTMLVideoElement;
      const seeked = new Promise((resolve) =>
        video.addEventListener("seeked", resolve, { once: true }),
      );
      video.currentTime = 0.8;
      await seeked;
      await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      );
    });
    await page.screenshot({ path: `${shots}/edytor.png` });
    await page.setViewportSize({ width: 1440, height: 1100 });
  }
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  if (shots) {
    await page
      .getByLabel("Plik do importu")
      .setInputFiles(resolve("../demo_data/beta-demo.mp4"));
    await page.getByLabel("Profil reportera").selectOption("demo-reporter");
    await page.screenshot({ path: `${shots}/import.png` });
  }
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(process.env.RW_E2E_VFR_FILE!);
  await page.getByRole("checkbox", { name: /Tekst/i }).uncheck();
  await page.getByRole("checkbox", { name: /Głos/i }).uncheck();
  const created = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/jobs" &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  const importResult = await created;
  expect(importResult.status()).toBe(201);
  const job = await importResult.json();
  const player = page.getByLabel("Chroniony podgląd wersji roboczej", {
    exact: true,
  });
  await expect(player).toBeVisible({ timeout: 60000 });
  const result = await context.request.get("/api/jobs/" + job.id + "/review");
  expect(result.ok()).toBe(true);
  const report = await result.json();
  const faces = report.events.filter(
    (event: { kind: string; is_fail_safe?: boolean }) =>
      event.kind === "FACE" && !event.is_fail_safe,
  );
  expect(faces.length).toBeGreaterThan(5);
  expect(
    new Set(
      faces.map(
        (event: { start_ms: number; end_ms: number }) =>
          event.end_ms - event.start_ms,
      ),
    ).size,
  ).toBeGreaterThan(1);
  await expect(
    page.getByRole("button", { name: /Przejdź do Twarz/ }),
  ).toHaveCount(1);
  await page.getByText("Szczegółowe wykrycia, adaptery i diagnostyka").click();
  const face = faces[3];
  const row = page.locator(".review-event-details li").filter({
    has: page.getByRole("button", { name: "Skoryguj zdarzenie " + face.id }),
  });
  await row.getByRole("button").first().click();
  await expect
    .poll(() =>
      player.evaluate((element) => (element as HTMLVideoElement).currentTime),
    )
    .toBeCloseTo(face.start_ms / 1000, 3);
  await row.getByRole("button", { name: /Skoryguj zdarzenie/ }).click();
  await expect(page.getByLabel("Początek (s)")).toHaveValue(
    String(face.start_ms / 1000),
  );
  await expect(page.getByLabel("Koniec (s)")).toHaveValue(
    String(face.end_ms / 1000),
  );
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith("/jobs/" + job.id + "/corrections") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Zapisz wszystkie korekty" }).click();
  const response = await saved;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON().masks[0]).toMatchObject({
    event_id: face.id,
    start_ms: face.start_ms,
    end_ms: face.end_ms,
    bbox: face.bbox,
  });
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 2" }),
  ).toBeVisible({ timeout: 60000 });
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 2" }),
  ).toBeDisabled();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(process.env.RW_E2E_VFR_FILE!);
  for (const feature of ["Twarz", "Tekst"])
    await page.getByRole("checkbox", { name: feature, exact: true }).uncheck();
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Bezpiecznie zablokowany" }),
  ).toBeVisible({ timeout: 60000 });
  await expect(page.getByRole("alert")).toContainText(
    "Nieobsługiwany lub uszkodzony materiał",
  );
  await expect(page.getByText(/Ten plik nie ma ścieżki audio/)).toBeVisible();
  await expect(page.locator("video, audio")).toHaveCount(0);
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(resolve("../demo_data/beta-demo.mp3"));
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  await expect(
    page.getByLabel("Chroniony podgląd wersji roboczej audio"),
  ).toBeVisible({ timeout: 60000 });
  await expect(
    page.getByRole("button", { name: "Dodaj lokalną maskę" }),
  ).toHaveCount(0);
});

test("real uncertainty review shows a protected clip and saves a verified removal", async ({
  page,
}) => {
  test.skip(
    !process.env.RW_E2E_BASE_URL ||
      !process.env.RW_E2E_CREDENTIALS_FILE ||
      !process.env.RW_E2E_UAT_FILE,
  );
  test.setTimeout(120000);
  const { accounts } = JSON.parse(
    await readFile(process.env.RW_E2E_CREDENTIALS_FILE!, "utf8"),
  ) as { accounts: Account[] };
  const editor = accounts.find((account) => account.role === "EDITOR")!;
  await privateLogin(page, editor);
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(process.env.RW_E2E_UAT_FILE!);
  for (const feature of ["Tekst", "Głos"])
    await page.getByRole("checkbox", { name: feature, exact: true }).uncheck();
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  await page
    .getByRole("button", { name: /Przejdź do Pełna maska/ })
    .first()
    .click({ timeout: 60000 });
  await page.getByRole("button", { name: "Usuń", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Dostęp do chronionego fragmentu" }),
  ).toBeVisible();
  await expect(page.getByLabel("Chroniony fragment oryginału")).toHaveCount(0);
  await page.evaluate(
    (code) => {
      const input = document.querySelector<HTMLInputElement>('[name="totp"]')!;
      input.value = code;
    },
    totp(editor.totp_secret, Date.now() + 30000),
  );
  await page.getByRole("button", { name: "Otwórz chroniony fragment" }).click();
  const clip = page.getByLabel("Chroniony fragment oryginału");
  await expect(clip).toBeVisible();
  await clip.evaluate(async (element) => {
    const video = element as HTMLVideoElement;
    video.muted = true;
    await video.play();
  });
  await expect(page.getByText(/Klip odtworzony/)).toBeVisible();
  await page.getByRole("button", { name: "Zapisz wszystkie korekty" }).click();
  const summary = page.getByRole("dialog", { name: "Zapis wszystkich korekt" });
  const acknowledgement = summary.getByRole("checkbox", {
    name: /Obejrzałem wszystkie wskazane fragmenty/,
  });
  await expect(summary.getByText("Usunięcie pełnej maski")).toBeVisible();
  await page
    .getByLabel("Uzasadnienie wszystkich zmian ochrony")
    .fill("Cały przedział nie zawiera danych identyfikujących");
  await acknowledgement.check();
  await page
    .getByRole("button", { name: "Potwierdź i przelicz wersję" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 2" }),
  ).toBeVisible({ timeout: 60000 });
  await expect(
    page.getByRole("button", { name: "Eksportuj wersję 2" }),
  ).toBeDisabled();
  await expect(
    page.getByText(/Rozstrzygnięcie ręczne.*Pełna maska usunięta/),
  ).toBeVisible();
});

test("isolated localhost test account logs in without TOTP", async ({
  page,
  context,
}) => {
  test.skip(
    process.env.RW_E2E_TEST_ACCOUNT !== "1" || !process.env.RW_E2E_BASE_URL,
  );
  await page.goto("/");
  await expect(page.getByText(/Izolowany tryb testowy/)).toBeVisible();
  await page.getByLabel("Login", { exact: true }).fill("test");
  await page.getByLabel("Hasło", { exact: true }).fill("test");
  await expect(page.getByLabel("Kod TOTP")).not.toHaveAttribute("required");
  await page.getByRole("button", { name: "Zaloguj się", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Moje materiały", exact: true }),
  ).toBeVisible();
  const identity = await (await context.request.get("/api/auth/me")).json();
  expect(identity.user.role).toBe("EDITOR");
});
