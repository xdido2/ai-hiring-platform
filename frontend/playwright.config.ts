import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

// Runs against a live stack: by default the production path behind nginx
// (backend/ compose stack, fake providers: no key, no spend).
//   E2E_BASE_URL=http://localhost:5173 npm run e2e   # against the dev server
const wav = fileURLToPath(new URL("./e2e/fixtures/answer-ru.wav", import.meta.url));

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:58080",
    locale: "ru-RU",
    trace: "retain-on-failure",
    permissions: ["microphone"],
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 900 },
        launchOptions: {
          args: [
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            `--use-file-for-fake-audio-capture=${wav}`,
            "--autoplay-policy=no-user-gesture-required",
          ],
        },
      },
    },
  ],
});
