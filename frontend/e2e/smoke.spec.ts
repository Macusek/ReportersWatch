import { expect, test } from '@playwright/test'

test('login preview to empty dashboard with public demo contract', async ({ page }) => {
  await page.route('**/api/jobs', route => route.fulfill({ json: { items: [], total: 0 } }))
  await page.route('**/api/health', route => route.fulfill({ json: { status: 'ok', api: 'ok', db: 'ok' } }))
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Przestrzeń bezpiecznej redakcji.')
  await page.screenshot({ path: '../reports/sprint-01/artifacts/login.png', fullPage: true })
  await page.getByRole('button', { name: /Otwórz dashboard demo/ }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Tu pojawią się Twoje materiały')).toBeVisible()
  await expect(page.getByRole('heading', { level: 1 })).toBeFocused()
  await expect(page.getByText('API: ok · DB: ok')).toBeVisible()
  await page.screenshot({ path: '../reports/sprint-01/artifacts/dashboard.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.screenshot({ path: '../reports/sprint-01/artifacts/dashboard-mobile.png', fullPage: true })
})

test('failed API is visible and retry recovers', async ({ page }) => {
  let failing = true
  await page.route('**/api/jobs', route => failing ? route.fulfill({ status: 503, body: '{}' }) : route.fulfill({ json: { items: [], total: 0 } }))
  await page.route('**/api/health', route => route.fulfill({ json: { status: 'ok', api: 'ok', db: 'ok' } }))
  await page.goto('/')
  await page.getByRole('button', { name: /Otwórz dashboard demo/ }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  failing = false
  await page.getByRole('button', { name: 'Spróbuj ponownie' }).click()
  await expect(page.getByText('Tu pojawią się Twoje materiały')).toBeVisible()
})
