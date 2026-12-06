import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";
import { existsSync, mkdtempSync, mkdirSync } from "node:fs";
const root = resolve(".."),
  base = resolve(root, ".test-output");
mkdirSync(base, { recursive: true });
const data = mkdtempSync(resolve(base, "browser-"));
const win = process.platform === "win32";
const chrome =
  process.env.BIDSURE_BROWSER ||
  (win && existsSync("C:/Program Files/Google/Chrome/Application/chrome.exe")
    ? "C:/Program Files/Google/Chrome/Application/chrome.exe"
    : undefined);
export default defineConfig({
  testDir: "./tests",
  timeout: 90000,
  workers: 1,
  reporter: "list",
  outputDir: resolve(base, "browser-results"),
  use: {
    baseURL: "http://127.0.0.1:5174",
    viewport: { width: 1440, height: 960 },
    launchOptions: { executablePath: chrome },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command:
        (win ? ".venv\\Scripts\\python.exe" : ".venv/bin/python") +
        " -m uvicorn app.main:app --port 8001 --host 127.0.0.1",
      cwd: resolve(root, "backend"),
      url: "http://127.0.0.1:8001/api/v1/health",
      timeout: 90000,
      reuseExistingServer: false,
      env: {
        BIDSURE_MODE: "demo",
        BIDSURE_DATA_DIR: data,
        DATABASE_URL:
          "sqlite:///" + resolve(data, "browser.db").replaceAll("\\", "/"),
        JWT_SECRET: "isolated-browser-test-only-session-secret",
        SMTP_HOST: "",
      },
    },
    {
      command:
        "node node_modules/vite/bin/vite.js " +
        (process.env.BIDSURE_TEST_BUILD === "1" ? "preview " : "") +
        "--port 5174 --host 127.0.0.1",
      url: "http://127.0.0.1:5174",
      reuseExistingServer: false,
      env: { BIDSURE_API_PROXY: "http://127.0.0.1:8001" },
    },
  ],
});
