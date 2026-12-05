import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

if (["blank", "pack"].includes(process.env.PAO_E2E_A5_MODE ?? "")) {
  process.env.PAO_E2E_A2_MODE ??= "turn";
}
const live =
  ["PAO_E2E_LOCAL", "PAO_E2E_DSH", "PAO_E2E_BWC", "PAO_BWC7_LIVE"].some(
    (flag) => process.env[flag] === "1",
  ) || ["desktop", "turn"].includes(process.env.PAO_E2E_A2_MODE ?? "");
const testPort = Number(process.env.PAO_E2E_TEST_PORT ?? 18975);
if (!Number.isInteger(testPort) || testPort < 1024 || testPort > 65534) {
  throw new Error("测试端口必须在 1024 到 65534 之间");
}
const testUrl = `http://127.0.0.1:${testPort}`;
if (process.env.PAO_E2E_BWC === "1") {
  process.env.PAO_E2E_OFFLINE_RUNTIME_URL = `http://127.0.0.1:${testPort + 1}`;
}
const systemChrome =
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
export default defineConfig({
  testDir: "./tests",
  outputDir: fileURLToPath(new URL("../../test-results/playwright/", import.meta.url)),
  use: {
    baseURL: live
      ? testUrl
      : (process.env.PAO_E2E_BASE_URL ?? "http://127.0.0.1:5173"),
    viewport: { width: 1440, height: 1000 },
    launchOptions: {
      executablePath:
        process.env.CHROME_BIN ||
        (existsSync(systemChrome) ? systemChrome : undefined),
    },
  },
  webServer: live
    ? {
        command: `npm run build && cd ../.. && exec .venv/bin/python -m tests.fixtures.live_console ${testPort}`,
        url: testUrl + "/api/v1/health",
        reuseExistingServer: false,
        gracefulShutdown: { signal: "SIGTERM", timeout: 30000 },
      }
    : process.env.PAO_E2E_BASE_URL
      ? undefined
      : {
          command: "npm run dev -- --strictPort",
          url: "http://127.0.0.1:5173",
          reuseExistingServer: true,
        },
});
