import { expect, test, type Locator, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";

async function move(
  page: Page,
  target: Locator,
  dx: number,
  dy: number,
  x = 0.5,
  y = 0.5,
) {
  await target.scrollIntoViewIfNeeded();
  const rect = (await target.boundingBox())!;
  const startX = rect.x + rect.width * x;
  const startY = rect.y + rect.height * y;
  await page.mouse.move(startX, startY);
  await page.mouse.down();
  await page.mouse.move(startX + dx, startY + dy, { steps: 6 });
  await page.mouse.up();
}

test("UAT saves ordinary edits and two protected decisions as one rendered version", async ({
  page,
  context,
}) => {
  const sample = process.env.RW_E2E_SESSION_FILE;
  const output = process.env.RW_E2E_SESSION_OUTPUT;
  test.skip(!sample || !output || !process.env.RW_E2E_BASE_URL);
  test.setTimeout(180_000);
  await mkdir(output!, { recursive: true });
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
  await page.getByLabel("Plik do importu").setInputFiles(sample!);
  for (const feature of ["Tekst", "Głos"])
    await page.getByRole("checkbox", { name: feature, exact: true }).uncheck();
  await page.getByRole("button", { name: "Rozpocznij anonimizację" }).click();
  const editor = page.locator(".editor-workspace");
  await expect(editor).toBeVisible({ timeout: 60_000 });
  const url = `/api/jobs/${page.url().split("/").filter(Boolean).at(-1)}`;
  const me = await (await context.request.get("/api/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  expect(
    (
      await context.request.post(url + "/approve", {
        headers,
        data: { version: 1, acknowledged: true },
      })
    ).status(),
  ).toBe(200);
  await page.reload();
  const snapshot = async (version: number) => {
    const report = await (await context.request.get(url + "/review")).json();
    expect(report.version).toBe(version);
    const draft = await context.request.get(url + "/preview");
    expect(draft.status()).toBe(200);
    await writeFile(
      join(output!, `version-${version}.mp4`),
      await draft.body(),
    );
    await writeFile(
      join(output!, `version-${version}.json`),
      JSON.stringify(report),
    );
    return report;
  };
  const source = await snapshot(1);
  const ordinary = editor.locator("rect.editor-box:not(.locked):not(.planned)");
  await expect(ordinary).toHaveCount(2);
  const x = Number(await ordinary.first().getAttribute("x"));
  await move(page, ordinary.first(), 18, 8);
  await expect
    .poll(async () =>
      Number(
        await editor.locator("rect.editor-box.selected").getAttribute("x"),
      ),
    )
    .toBeGreaterThan(x);
  await ordinary.first().click();
  const width = Number(
    await editor.locator("rect.editor-box.selected").getAttribute("width"),
  );
  await move(page, editor.locator('[data-handle="se"]'), 15, 11);
  await expect
    .poll(async () =>
      Number(
        await editor.locator("rect.editor-box.selected").getAttribute("width"),
      ),
    )
    .toBeGreaterThan(width);
  await editor.getByRole("button", { name: "Rysuj" }).click();
  await move(page, editor.locator("svg.editor-overlay"), 50, 37, 0.7, 0.62);
  await expect(
    editor.getByRole("button", { name: /^Lokalna maska 3/ }),
  ).toBeVisible();
  await editor.focus();
  await page.keyboard.press("Control+z");
  await expect(
    editor.getByRole("button", { name: /^Lokalna maska 3/ }),
  ).toHaveCount(0);
  await page.keyboard.press("Control+y");
  await expect(
    editor.getByRole("button", { name: /^Lokalna maska 3/ }),
  ).toBeVisible();
  await editor
    .getByRole("button", { name: /^Przejdź do Lokalna maska 1/ })
    .click();
  await editor.getByRole("button", { name: "Dodaj klatkę kluczową" }).click();
  const draftPlayer = page.getByLabel("Chroniony podgląd wersji roboczej", {
    exact: true,
  });
  await draftPlayer.evaluate((element) => {
    (element as HTMLVideoElement).currentTime = 1.7;
  });
  await expect
    .poll(() =>
      draftPlayer.evaluate((element) => (element as HTMLVideoElement).seeking),
    )
    .toBe(false);
  await editor.getByRole("button", { name: "Dodaj klatkę kluczową" }).click();
  await move(page, editor.locator("rect.editor-box.selected"), 22, -9);
  await editor
    .getByRole("button", { name: /^Przejdź do Lokalna maska 1/ })
    .click();
  await move(
    page,
    editor.getByRole("button", { name: "Przesuń koniec segmentu" }),
    -13,
    0,
  );
  await expect(editor.locator(".editor-key-marker")).toHaveCount(3);
  await editor.getByRole("button", { name: "Przybliż oś czasu" }).click();
  await expect(editor.getByText("2×")).toBeVisible();
  await editor.getByRole("button", { name: "Oddal oś czasu" }).click();
  const outline = editor.locator("rect.editor-box.selected");
  const sourceX = await outline.getAttribute("x");
  await page.setViewportSize({ width: 1100, height: 840 });
  await expect(outline).toHaveAttribute("x", sourceX!);
  await page.setViewportSize({ width: 1440, height: 1000 });

  const protectedButton = editor.getByRole("button", {
    name: /^Przejdź do Pełna maska/,
  });
  const full = source.events.filter(
    (event: { is_fail_safe: boolean }) => event.is_fail_safe,
  );
  const base = full[0].start_ms;
  const ruler = editor.locator(".editor-clock");
  async function mark(start: number, end: number) {
    await editor.getByRole("button", { name: "Wybierz zakres" }).click();
    const widthPx = (await ruler.boundingBox())!.width;
    await move(
      page,
      ruler,
      (widthPx * (end - start)) / source.duration_ms,
      0,
      start / source.duration_ms,
    );
  }
  async function pick(start: number, end: number) {
    await protectedButton.first().click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await mark(start, end);
  }
  async function watch() {
    const player = page.getByLabel("Chroniony fragment oryginału");
    await expect(player).toBeVisible();
    await editor.getByRole("button", { name: "Odtwórz", exact: true }).click();
    await expect(editor.getByText(/Klip odtworzony/)).toBeVisible();
  }
  await pick(base + 100, base + 1050);
  const locked = editor.locator("rect.editor-box.locked");
  await expect(locked).toBeVisible();
  await move(page, locked, 18, 6);
  await watch();
  await editor.getByRole("button", { name: "Rysuj" }).click();
  await move(page, editor.locator("svg.editor-overlay"), 65, 50, 0.65, 0.56);
  await expect(editor.getByText(/Zaplanowane zastąpienie/)).toBeVisible();
  await mark(base + 240, base + 980);
  await editor
    .getByRole("button", { name: "Zastosuj zakres do korekty" })
    .click();
  await expect(editor.getByLabel("Chroniony fragment oryginału")).toBeVisible();
  await editor.getByRole("button", { name: "Wróć do wersji roboczej" }).click();
  let reopenedThroughApi = 0;
  const countAccess = (request: { url: () => string }) => {
    if (request.url().endsWith("/uncertainty/preview")) reopenedThroughApi++;
  };
  page.on("request", countAccess);
  await editor
    .getByRole("button", { name: "Wróć do chronionego zakresu" })
    .click();
  await expect(editor.getByLabel("Chroniony fragment oryginału")).toBeVisible();
  await expect(editor.getByText(/Klip odtworzony/)).toBeVisible();
  await mark(base + 110, base + 200);
  await editor.getByRole("button", { name: "Usuń", exact: true }).click();
  await expect(editor.getByText(/Zaplanowane usunięcie/)).toBeVisible();
  await expect(editor.getByText(/Zaplanowane zastąpienie/)).toBeVisible();
  expect(reopenedThroughApi).toBe(0);
  await editor.focus();
  await page.keyboard.press("Control+z");
  await expect(editor.getByText(/Zaplanowane usunięcie/)).toHaveCount(0);
  page.off("request", countAccess);
  await editor.getByRole("button", { name: "Wróć do wersji roboczej" }).click();
  await pick(base + 1300, base + 2200);
  await editor.focus();
  await page.keyboard.press("Delete");
  await watch();
  await expect(editor.getByText(/Zaplanowane usunięcie/)).toBeVisible();
  await editor.getByRole("button", { name: "Wróć do wersji roboczej" }).click();
  expect((await (await context.request.get(url)).json()).version).toBe(1);
  await editor.getByRole("button", { name: "Rozszerz edytor" }).click();
  await editor
    .getByRole("button", { name: /^Przejdź do Lokalna maska 1/ })
    .click();
  await editor.scrollIntoViewIfNeeded();
  await page.screenshot({ path: join(output!, "edytor.png") });
  let requests = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/corrections"))
      requests++;
  });
  await editor
    .getByRole("button", { name: "Zapisz wszystkie korekty" })
    .click();
  const dialog = page.getByRole("dialog", { name: "Zapis wszystkich korekt" });
  await expect(dialog.getByText("Zastąpienie pełnej maski")).toBeVisible();
  await expect(dialog.getByText("Usunięcie pełnej maski")).toBeVisible();
  await expect(
    dialog
      .getByRole("list", { name: "Zmiany zwykłych masek" })
      .getByRole("listitem"),
  ).toHaveCount(3);
  await dialog
    .getByLabel("Uzasadnienie wszystkich zmian ochrony")
    .fill("Zweryfikowano oba chronione odcinki syntetyczne");
  await dialog.getByRole("checkbox").check();
  await page.screenshot({ path: join(output!, "zbiorczy-zapis.png") });
  await dialog
    .getByRole("button", { name: "Potwierdź i przelicz wersję" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Akceptacja i eksport wersji 2" }),
  ).toBeVisible({ timeout: 60_000 });
  expect(requests).toBe(1);
  const saved = await snapshot(2);
  expect(saved.corrections).toHaveLength(3);
  expect(saved.manual_verifications).toHaveLength(2);
  expect(saved.manual_verifications[0].start_ms).toBeGreaterThan(base + 150);
  expect(saved.manual_verifications[0].end_ms).toBeLessThan(base + 1050);
  const job = await (await context.request.get(url)).json();
  expect(
    job.status_history.filter(
      (entry: { status: string }) => entry.status === "PROCESSING",
    ),
  ).toHaveLength(2);
  for (const version of [1, 2])
    expect(
      (
        await context.request.post(url + "/export", {
          headers,
          data: { version },
        })
      ).status(),
    ).toBe(409);
  await editor
    .getByRole("checkbox", { name: /Przejrzałem bieżącą wersję/ })
    .check();
  await editor.getByRole("button", { name: "Zatwierdź wersję 2" }).click();
  const download = page.waitForEvent("download");
  await editor.getByRole("button", { name: "Eksportuj wersję 2" }).click();
  await (await download).saveAs(join(output!, "export.mp4"));
});
