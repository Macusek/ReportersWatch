import { expect, test, type Page } from "@playwright/test";

async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Login", { exact: true }).fill("test");
  await page.getByLabel("Hasło", { exact: true }).fill("test");
  await page.getByRole("button", { name: "Zaloguj się", exact: true }).click();
  await expect(
    page.getByRole("navigation").getByRole("link", { name: "Nowe zadanie" }),
  ).toBeVisible();
}

async function verifySound(page: Page, selector: "audio" | "video") {
  const editor = page.locator(".editor-workspace");
  const player = editor.locator(selector);
  await expect(player).toBeVisible({ timeout: 120_000 });
  await expect
    .poll(() =>
      player.evaluate((element: HTMLMediaElement) => element.readyState),
    )
    .toBeGreaterThan(0);
  const play = editor.getByRole("button", { name: "Odtwórz", exact: true });
  await play.click();
  await expect
    .poll(() =>
      player.evaluate((element: HTMLMediaElement) => element.currentTime),
    )
    .toBeGreaterThan(0.35);
  await expect
    .poll(() =>
      player.evaluate(
        (element: HTMLMediaElement & { webkitAudioDecodedByteCount: number }) =>
          element.webkitAudioDecodedByteCount,
      ),
    )
    .toBeGreaterThan(0);
  const slider = editor.getByRole("slider", { name: "Głośność" });
  await slider.focus();
  await slider.press("Home");
  await expect
    .poll(() => player.evaluate((el: HTMLMediaElement) => el.volume))
    .toBe(0);
  await slider.press("End");
  await expect
    .poll(() => player.evaluate((el: HTMLMediaElement) => el.volume))
    .toBe(1);
  const rms = await player.evaluate(async (element: HTMLMediaElement) => {
    const bytes = await (await fetch(element.currentSrc)).arrayBuffer();
    const context = new OfflineAudioContext(1, 1, 16000);
    const decoded = await context.decodeAudioData(bytes);
    const channel = decoded.getChannelData(0);
    return Math.sqrt(
      channel.reduce((power, x) => power + x * x, 0) / channel.length,
    );
  });
  expect(rms).toBeGreaterThan(0.001);
  console.log(`decoded_audio_rms=${rms.toFixed(5)}`);
}

test("actual local UAT plays the AAC draft and opens the long protected clip", async ({
  page,
}) => {
  const job = process.env.RW_CRITICAL_LIVE_JOB;
  test.skip(!job || !process.env.RW_E2E_BASE_URL);
  test.setTimeout(60_000);
  await login(page);
  await page.goto(`/materials/${job}`);
  await verifySound(page, "video");
  const preview = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith("/uncertainty/preview"),
  );
  await page
    .getByRole("button", { name: /^Zweryfikuj chroniony przedział/ })
    .click();
  const result = await preview;
  expect(result.status()).toBe(200);
  expect(result.request().postDataJSON()).toMatchObject({
    start_ms: 3392,
    end_ms: 28385,
  });
  expect(await result.finished()).toBeNull();
  const player = page.getByLabel("Chroniony fragment oryginału");
  await expect(player).toBeVisible();
  await expect
    .poll(() => player.evaluate((el: HTMLVideoElement) => el.duration))
    .toBeGreaterThan(24);
  await expect(page.getByText(/Podgląd bez dźwięku/)).toBeVisible();
  await page
    .locator(".editor-workspace")
    .getByRole("button", { name: "Usuń", exact: true })
    .click();
  await expect(page.getByText(/Zaplanowane usunięcie/)).toBeVisible();
  const state = await page.request.get(`/api/jobs/${job}`);
  expect((await state.json()).version).toBe(1);
});

for (const kind of ["MP4", "MP3"] as const) {
  test(`Compose VOICE ${kind} plays decoded audio with working volume`, async ({
    page,
  }) => {
    const fixture = process.env[`RW_CRITICAL_${kind}`];
    test.skip(!fixture || !process.env.RW_E2E_BASE_URL);
    test.setTimeout(160_000);
    await login(page);
    await page
      .getByRole("navigation")
      .getByRole("link", { name: "Nowe zadanie" })
      .click();
    await page.getByLabel("Plik do importu").setInputFiles(fixture!);
    for (const feature of ["Twarz", "Tekst"]) {
      await page
        .getByRole("checkbox", { name: feature, exact: true })
        .uncheck();
    }
    await page.getByRole("checkbox", { name: "Głos", exact: true }).check();
    await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
    await verifySound(page, kind === "MP3" ? "audio" : "video");
  });
}
