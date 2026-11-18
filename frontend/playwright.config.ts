import { defineConfig } from "@playwright/test";

// End-to-end tests run against the production build served by `vite preview` with NO backend,
// using the installed Microsoft Edge (no browser download needed).
export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:4173",
    channel: "msedge",
    headless: true,
    viewport: { width: 1366, height: 768 },
  },
  webServer: {
    command: "npm run preview -- --port 4173 --strictPort",
    url: "http://localhost:4173",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
