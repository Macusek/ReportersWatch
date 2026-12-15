import { expect, test } from "@playwright/test";

test("the Compose workspace reviews audio-only on the shared timeline", async ({
  page,
}) => {
  const file = process.env.RW_E2E_EDITOR_AUDIO;
  test.skip(!file || !process.env.RW_E2E_BASE_URL);
  test.setTimeout(75_000);
  await page.goto("/");
  await page.getByLabel("Login", { exact: true }).fill("test");
  await page.getByLabel("Hasło", { exact: true }).fill("test");
  await page.getByRole("button", { name: "Zaloguj się", exact: true }).click();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Nowe zadanie" })
    .click();
  await page.getByLabel("Plik do importu").setInputFiles(file!);
  for (const feature of ["Twarz", "Tekst"])
    await page.getByRole("checkbox", { name: feature, exact: true }).uncheck();
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  const audio = page.getByLabel("Chroniony podgląd wersji roboczej audio");
  await expect(audio).toBeVisible({ timeout: 60_000 });
  await expect(
    page.getByRole("button", { name: "Dodaj lokalną maskę" }),
  ).toHaveCount(0);
  await page.getByRole("slider", { name: "Pozycja na osi czasu" }).press("End");
  await expect
    .poll(() =>
      audio.evaluate((element) => (element as HTMLAudioElement).currentTime),
    )
    .toBeGreaterThan(1);
});
