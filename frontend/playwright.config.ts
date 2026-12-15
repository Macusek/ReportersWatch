import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  use: {
    channel: process.env.RW_E2E_BROWSER_CHANNEL,
    baseURL: process.env.RW_E2E_BASE_URL ?? "http://127.0.0.1:4173",
    viewport: { width: 1440, height: 1100 },
  },
  webServer: process.env.RW_E2E_BASE_URL
    ? undefined
    : {
        command: "npm run build && npm run preview -- --port 4173",
        url: "http://127.0.0.1:4173",
        reuseExistingServer: !process.env.CI,
      },
  reporter: "list",
});
