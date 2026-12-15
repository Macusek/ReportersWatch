import { expect, test } from "@playwright/test";
import { join } from "node:path";

test("UAT editor draws a timed replacement and exports only after approval", async ({
  page,
  context,
}) => {
  const file = process.env.RW_E2E_PERF_FILE;
  test.skip(!file || !process.env.RW_E2E_BASE_URL);
  test.setTimeout(120_000);
  await page.goto("/");
  await page.getByLabel("Login", { exact: true }).fill("test");
  await page.getByLabel("Hasło", { exact: true }).fill("test");
  await page.getByRole("button", { name: "Zaloguj się", exact: true }).click();
  await expect(
    page.getByText("UAT · TYLKO MATERIAŁY SYNTETYCZNE"),
  ).toBeVisible();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page.getByLabel("Plik do importu").setInputFiles(file!);
  for (const feature of ["Tekst", "Głos"])
    await page.getByRole("checkbox", { name: feature, exact: true }).uncheck();
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  const artifactDir = process.env.RW_E2E_PERF_ARTIFACTS;
  const processing = page
    .getByRole("status")
    .filter({ hasText: /Analiza i kodowanie obrazu|Przygotowanie materiału/ });
  await expect(processing).toBeVisible({ timeout: 60_000 });
  if (artifactDir)
    await page.screenshot({ path: join(artifactDir, "przetwarzanie.png") });
  const protectedButton = page.getByRole("button", {
    name: /^Zweryfikuj chroniony przedział/,
  });
  await expect(protectedButton).toHaveCount(1, { timeout: 60_000 });
  await page.getByRole("button", { name: /Przejdź do Pełna maska/ }).click();
  const editor = page.locator(".editor-workspace");
  const material = page.url().split("/").filter(Boolean).at(-1);
  const endpoint = `/api/jobs/${material}`;
  const report = await (await context.request.get(endpoint + "/review")).json();
  await editor.getByRole("button", { name: "Wybierz zakres" }).click();
  const ruler = (await editor.locator(".editor-clock").boundingBox())!;
  await page.mouse.move(ruler.x, ruler.y + ruler.height / 2);
  await page.mouse.down();
  await page.mouse.move(
    ruler.x + (ruler.width * 4000) / report.duration_ms,
    ruler.y + ruler.height / 2,
    { steps: 6 },
  );
  await page.mouse.up();
  await protectedButton.click();
  const video = editor.getByLabel("Chroniony fragment oryginału");
  await expect(page.getByLabel("Świeży kod TOTP")).toHaveCount(0);
  await video.evaluate(async (element) => {
    await (element as HTMLVideoElement).play();
  });
  await expect(editor.getByText(/Klip odtworzony/)).toBeVisible();
  for (const x of [0.15, 0.48]) {
    await editor.getByRole("button", { name: "Rysuj", exact: true }).click();
    const surface = editor.locator(".editor-overlay");
    await surface.scrollIntoViewIfNeeded();
    const box = (await surface.boundingBox())!;
    await page.mouse.move(box.x + x * box.width, box.y + 0.25 * box.height);
    await page.mouse.down();
    await page.mouse.move(
      box.x + (x + 0.12) * box.width,
      box.y + 0.43 * box.height,
      { steps: 4 },
    );
    await page.mouse.up();
    if (x === 0.15) await editor.getByLabel("Koniec (s)").fill("2");
  }
  await editor.getByLabel("Początek (s)").fill("2");
  await video.evaluate((element) => {
    (element as HTMLVideoElement).currentTime = 1;
  });
  if (artifactDir) {
    await editor.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: join(artifactDir, "edytor-maskowania.png"),
      fullPage: true,
    });
  }
  await editor
    .getByRole("button", { name: "Zapisz wszystkie korekty" })
    .click();
  const summary = page.getByRole("dialog", { name: "Zapis wszystkich korekt" });
  await summary
    .getByLabel("Uzasadnienie wszystkich zmian ochrony")
    .fill("Zweryfikowano oba odcinki syntetycznej próbki");
  await summary.getByRole("checkbox").check();
  await summary
    .getByRole("button", { name: "Potwierdź i przelicz wersję" })
    .click();
  const info = await (await context.request.get("/api/auth/me")).json();
  const exportResult = () =>
    context.request.post(endpoint + "/export", {
      headers: { "X-CSRF-Token": info.csrf_token },
      data: { version: 2 },
    });
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 2" }),
  ).toBeVisible({ timeout: 60_000 });
  expect((await exportResult()).status()).toBe(409);
  const review = await (await context.request.get(endpoint + "/review")).json();
  expect(review.manual_verifications[0].timed_boxes).toHaveLength(2);
  const approved = await context.request.post(endpoint + "/approve", {
    headers: { "X-CSRF-Token": info.csrf_token },
    data: { version: 2, acknowledged: true },
  });
  expect(approved.status()).toBe(200);
  expect((await exportResult()).status()).toBe(200);
});
