import { defineConfig } from "@playwright/test";

// Expects the API on :8000 and the web app on :3000 to be running already (see .github/workflows/ci.yml, job "e2e", or e2e/README.md).
// Shops are reached as <slug>.localhost, which Chromium sends to this machine; PLATFORM_DOMAIN must be "localhost".
export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  retries: 0,
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: { trace: "retain-on-failure", screenshot: "only-on-failure" },
});
