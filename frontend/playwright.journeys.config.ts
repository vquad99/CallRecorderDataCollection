import { writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { defineConfig, devices } from "@playwright/test";

// User journeys (Option D): a real browser against the real backend, database and file storage.
// The backend must already be running (VITE_BACKEND_URL, default http://127.0.0.1:8000), seeded
// with `python -m app.cli seed-dev`, writing emails to E2E_OUTBOX. See frontend/journeys/README.md.
const channel = process.env.PW_CHANNEL;
const port = 5181;

/** What the fake microphone plays (D-185): Chromium's own beep is a full-scale square wave that
 * clips, and a clipped recording cannot go to QC. Two "voices" take turns (220 Hz, then 330 Hz),
 * at 30 % of full scale, with a tenth of a second of quiet in each second; the browser loops it.
 * WAV, 48 kHz, 16-bit, mono, written to the temp folder for each run. */
function voiceFile(): string {
  const rate = 48_000;
  const frames = rate * 4;
  const wav = Buffer.alloc(44 + frames * 2);
  wav.write("RIFF", 0);
  wav.writeUInt32LE(36 + frames * 2, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20); // PCM
  wav.writeUInt16LE(1, 22); // mono
  wav.writeUInt32LE(rate, 24);
  wav.writeUInt32LE(rate * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(frames * 2, 40);
  for (let n = 0; n < frames; n++) {
    const quiet = n % rate >= rate * 0.9;
    const pitch = Math.floor(n / rate) % 2 === 0 ? 220 : 330;
    const value = quiet ? 0 : 0.3 * Math.sin((2 * Math.PI * pitch * n) / rate);
    wav.writeInt16LE(Math.round(value * 32767), 44 + n * 2);
  }
  const path = join(tmpdir(), "ccp-journey-voice.wav");
  writeFileSync(path, wav);
  return path;
}

const fakeMedia = {
  launchOptions: {
    args: [
      "--use-fake-device-for-media-stream",
      "--use-fake-ui-for-media-stream",
      `--use-file-for-fake-audio-capture=${voiceFile()}`,
      "--autoplay-policy=no-user-gesture-required",
    ],
  },
};

export default defineConfig({
  testDir: "./journeys",
  timeout: 180_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${port}`, trace: "retain-on-failure" },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], ...(channel ? { channel } : {}), ...fakeMedia },
    },
    ...(process.env.PW_EDGE === "1"
      ? [{ name: "edge", use: { ...devices["Desktop Edge"], channel: "msedge", ...fakeMedia } }]
      : []),
  ],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${port} --strictPort`,
    url: `http://127.0.0.1:${port}`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
