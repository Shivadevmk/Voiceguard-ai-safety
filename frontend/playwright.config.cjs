const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const windowsPython = path.join(root, "backend", "venv", "Scripts", "python.exe");
const python = process.env.VOICEGUARD_PYTHON
  || (process.platform === "win32" && fs.existsSync(windowsPython) ? `"${windowsPython}"` : "python");
const databasePath = path.join(os.tmpdir(), `voiceguard-e2e-${process.pid}.db`).replace(/\\/g, "/");

module.exports = {
  testDir: "./e2e",
  testMatch: "**/*.spec.cjs",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:5174",
    headless: true,
  },
  webServer: [
    {
      command: `${python} -m uvicorn backend.main:app --host 127.0.0.1 --port 8767`,
      cwd: root,
      env: {
        DATABASE_URL: `sqlite:///${databasePath}`,
        VOICEGUARD_EVALUATOR: "rules",
      },
      url: "http://127.0.0.1:8767/health",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "npm run dev -- --port 5174",
      cwd: __dirname,
      env: {
        VOICEGUARD_API_TARGET: "http://127.0.0.1:8767",
        VOICEGUARD_FRONTEND_PORT: "5174",
      },
      url: "http://127.0.0.1:5174",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
};
