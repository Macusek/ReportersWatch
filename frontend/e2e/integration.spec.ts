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
function totp(secret: string): string {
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
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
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
  await page.goto("/");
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
      page.getByRole("heading", { name: "Twoje materiały", exact: true }),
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
  await expect(page.getByLabel("Plik do importu")).toBeVisible();
  const cookie = (await context.cookies()).find(
    (value) => value.name === "rw_session",
  );
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Strict");
  await page
    .getByLabel("Plik do importu")
    .setInputFiles(resolve("../demo_data/synthetic.mp4"));
  await page.getByLabel("Profil reportera").selectOption("demo-reporter");
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).click();
  await expect(
    page.getByRole("heading", { name: "Szczegóły zadania" }),
  ).toBeVisible();
  await expect(page.getByText(/Zaimportowano zadanie/)).toContainText(
    "Eksport niedostępny",
  );
  await expect(page.getByText("API: ok · DB: ok")).toBeVisible();
  await page.screenshot({
    path: "../reports/sprint-03/artifacts/dashboard-compose.png",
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
    page.getByRole("heading", { name: "Twoje materiały", exact: true }),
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
  await expect(page.getByText("Rola ORIGINAL_RECOVERY")).toBeVisible();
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
    .getByLabel("Plik do importu")
    .setInputFiles(resolve("../demo_data/offline-demo.mp4"));
  await page.getByLabel("Profil reportera").selectOption("demo-reporter");
  await page.getByRole("button", { name: "Importuj bezpiecznie" }).click();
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
  await page.getByRole("button", { name: "Dodaj lokalną maskę" }).click();
  await page.getByLabel("X (px)", { exact: true }).fill("25");
  await page.getByRole("button", { name: /Przesuń lokalną maskę 1/ }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByLabel("X (px)", { exact: true })).toHaveValue("26");
  await expect(page.locator(".local-mask-overlay span")).toHaveCount(1);
  await expect(
    page.getByText(/Korekty lokalne, niezapisane i niewygenerowane/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /eksportuj|zatwierdź|zapisz korekty/i }),
  ).toHaveCount(0);
  await page.locator(".review-panel").screenshot({
    path: "../reports/sprint-03/artifacts/review-compose.png",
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
