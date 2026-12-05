import { expect, test } from '@playwright/test'

test('real web → API → database readiness', async ({ page, request }) => {
  test.skip(!process.env.RW_E2E_BASE_URL, 'Set RW_E2E_BASE_URL to the running Compose web URL; this test never mocks the API.')
  const readiness = await request.get('/api/ready')
  expect(readiness.status()).toBe(200)
  expect(await readiness.json()).toEqual({ status: 'ok', api: 'ok', db: 'ok' })
  await page.goto('/')
  await page.getByRole('button', { name: /Otwórz dashboard demo/ }).click()
  await expect(page.getByText('Tu pojawią się Twoje materiały')).toBeVisible()
  await expect(page.getByText('API: ok · DB: ok')).toBeVisible()
  await page.screenshot({ path: '../reports/sprint-01/artifacts/dashboard-compose.png', fullPage: true })
})
