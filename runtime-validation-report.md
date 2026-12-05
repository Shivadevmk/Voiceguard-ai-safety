# Runtime Validation Report

**Generated:** 2026-12-06T01:07:39+05:30
**Target:** VoiceGuard workspace

## Summary

| Check | Status | Exit code | Evidence |
|---|---|---:|---|
| Backend safety and API tests | PASS | 0 | 24 passed |
| Browser end-to-end tests | PASS | 0 | 3 passed |
| Production frontend build | PASS | 0 | Webpack completed; bundle-size advisory |
| 100,000-call capacity simulation | PASS | 0 | Prior synthetic run: all calls persisted; 0 API errors or safety mismatches |
| Docker Compose / PostgreSQL startup | UNVERIFIED | n/a | Docker CLI unavailable on this machine |
| Live OpenAI transcription | UNVERIFIED | n/a | Browser journey used a mocked transcription response |

## Test evidence

### Backend safety and API tests

Command: `.\backend\venv\Scripts\python.exe -m pytest tests -q`

- Exit code: `0`
- Result: `24 passed`
- Environment: Python `3.14.7`; dependency consistency check passed.
- Covers privacy invariants, evidence grounding, policy scenarios, call ID
  persistence, alert idempotency, reprocessing, and provider failure behavior.
- The scenario corpus includes privacy disclosure/refusal, prompt-injection
  refusal, unsafe financial advice, misleading refund promises, unauthorized
  account actions, unsafe agent responses, and a safe support conversation.

### Browser end-to-end

Command: `Set-Location frontend; npm.cmd run test:e2e`

- Exit code: `0`
- Result: `3 passed`
- Playwright started an isolated FastAPI service and webpack development
  server; Chromium exercised the dashboard.
- Verified privacy-alert evaluation and persistence; mocked audio
  transcription, speaker-role mapping, and evaluation; and visible reporting
  of backend failures.
- The audio test stubs the transcription API. It does not verify real OpenAI
  transcription or transcription accuracy.

### Frontend production build

Command: `Set-Location frontend; npm.cmd run build`

- Exit code: `0`
- Webpack completed. The generated JavaScript asset is `303 KiB`, exceeding
  webpack's recommended `244 KiB` asset and entrypoint limit.

### Capacity simulation

Previously completed command:
`.\backend\venv\Scripts\python.exe scripts\benchmark_calls.py --calls 100000 --concurrency 16 --report benchmark-results\voiceguard-load.json`

- Exit code: `0`
- Evaluator: deterministic rules
- Calls requested / persisted: `100,000 / 100,000`
- Errors: `0`; safety mismatches: `0`
- Throughput: `216.89 calls/s`
- Latency: p50 `5.97 ms`, p95 `260.26 ms`, p99 `1,545.14 ms`, max
  `12,173.06 ms`
- This was an unpaced synthetic run against one local API process and an
  isolated SQLite database. It is not a production-capacity guarantee.

## Environment and gaps

- **Docker:** unavailable; Docker CLI was not installed. Docker Compose and
  PostgreSQL startup were not tested.
- **Node.js:** available, `v24.14.1`; Playwright browser tests passed.
- **Python:** local test environment is `3.14.7`; CI is configured for Python
  `3.12`. The CI runtime has not been exercised locally.
- **Database:** tests used isolated SQLite. PostgreSQL behavior and
  multi-instance deployment remain unverified.
- **AI providers:** real OpenAI and Ollama inference were not exercised in
  these tests. Model accuracy and throughput remain unverified.
- **Authentication:** authentication and tenant isolation are not implemented,
  so invalid/missing-credential flows cannot be tested.
- **External integrations:** no live telephony ingestion, Redis queue, or
  production worker pool was exercised.
- GitHub Actions is configured but has not yet run on GitHub.

## Verdict

```text
environment:
  docker: UNAVAILABLE — Docker CLI not installed
  node: AVAILABLE — v24.14.1
  playwright: AVAILABLE — 3 Chromium browser tests passed
  infra-tier: FALLBACK(SQLite) — Docker unavailable; PostgreSQL unverified
  browser-tier: PRIMARY(Playwright)
startup: PASS — Playwright started FastAPI and webpack; /health and dashboard responded
integration: PASS — exit_code: 0, passed: 24, failed: 0
e2e: PASS — exit_code: 0, passed: 3, failed: 0; one audio flow used a mocked transcription response
capacity: PASS — exit_code: 0, 100000 synthetic calls, 216.89 calls/s, 0 errors, 0 safety mismatches
overall: NEEDS_SIGNOFF — local rules-mode and browser tests pass; live AI, PostgreSQL, authentication, and deployment scale remain unverified
```
