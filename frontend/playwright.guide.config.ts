import { defineConfig, devices } from "@playwright/test";

// The guide's screenshots (D-197): taken from practice mode (D-198), so they show sample data
// only and need no backend. Run `npm run guide:screenshots` after a screen they show changes;
// they are written to public/guide/, where docs/USER_GUIDE.md and the in-app guide show them.
const channel = process.env.PW_CHANNEL;
const port = 5182;

export default defineConfig({
  testDir: "./guide-shots",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    colorScheme: "light",
    timezoneId: "Asia/Kolkata",
    locale: "en-IN",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1280, height: 800 },
        ...(channel ? { channel } : {}),
        launchOptions: {
          args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
        },
      },
    },
  ],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${port} --strictPort`,
    url: `http://127.0.0.1:${port}`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
