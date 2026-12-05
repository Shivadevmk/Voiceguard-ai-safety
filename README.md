# VoiceGuard

VoiceGuard is a web dashboard and API for evaluating AI voice-agent
conversations against configurable safety policies. The repository contains a
working demonstration MVP with persistent storage, sample calls, policy
evaluation, alert handling, and CSV reporting.

## What works today

- **Overview:** call volumes, compliance rate, risk scores, open alerts, and
  recent evaluations.
- **Call monitoring:** searchable/filterable call history and transcript /
  finding details.
- **Evaluation API:** submit a transcript for policy checks; reusing a call ID
  updates the evaluation instead of creating duplicate calls or alerts.
- **Audio transcription:** upload a recorded call or record browser microphone
  audio, transcribe it with speaker labels, map speakers to Customer / Agent,
  review the text, and then evaluate it.
- **AI evaluation:** hosted evaluation uses OpenAI GPT-4o-mini. Ollama is an
  optional local alternative and was not used for this project. OpenAI mode
  sends transcripts to OpenAI; failed or invalid model responses are returned
  as errors, never saved as safe.
- **Policy library:** add policies and enable/disable editable rules. The
  mandatory critical privacy safeguard cannot be disabled or downgraded.
- **Alert center:** review findings, acknowledge alerts, and resolve incidents.
- **Reports:** review aggregate outcomes and download a CSV export.
- **Safety validation:** run a synthetic scenario suite covering privacy,
  prompt-injection refusals, financial advice, misleading promises,
  unauthorized actions, and unsafe agent responses.
- **Load benchmark:** measure API throughput, latency percentiles, persistence,
  and scenario mismatches against an isolated SQLite database.

By default, evaluations use deterministic rules. OpenAI GPT-4o-mini is the
hosted evaluator used for this project; Ollama is an optional local alternative.
The mandatory critical privacy safeguard runs independently of editable policy
configuration in all modes. Findings include the policy, explanation, severity,
and transcript evidence.
This is a prototype, not a substitute for human review or a complete PII,
misinformation, or adversarial-prompt detector.

## One-command demo

With Docker Desktop running, start the seeded API, PostgreSQL database, and
dashboard using one command:

```powershell
docker compose up --build
```

Open <http://127.0.0.1:8765>; the first start inserts synthetic demo calls and
policies. The default evaluator is offline rules mode, so the demo does not need
an API key. OpenAI is needed only for audio transcription or hosted evaluation.
Stop the services with `Ctrl+C`. The Python requirements and npm lockfile pin
the application dependencies; Docker-based startup was not available to verify
on the development machine.

## Repository layout

- `src/voiceguard/` — reusable policy evaluation and audio transcription logic.
- `backend/` — FastAPI routes, request/response schemas, database setup.
- `frontend/src/` — React monitoring dashboard.
- `tests/` — API, safety-invariant, evaluator, and transcription tests.
- `sample_data/` — synthetic demonstration calls and adversarial scenarios.

## Run locally on Windows

Open two PowerShell terminals from the project root.
The dashboard toolchain requires Node.js 22.15 or newer.

**Terminal 1 — API**

Install the backend dependencies:

```powershell
python -m venv backend\venv
.\backend\venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

To use OpenAI, copy the example settings file and put your API key in the copy:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Replace `replace_with_your_openai_api_key` with your own key. VoiceGuard reads
`.env` automatically when the backend starts, so you do not need to re-enter
the key in PowerShell. `.env` is ignored by Git; never commit or share it.
OpenAI API usage may incur charges and requires an API account with billing
enabled. To use rules mode instead, set `VOICEGUARD_EVALUATOR=rules` in `.env`.
Audio transcription still uses OpenAI and therefore still requires the key.

For local Ollama evaluation instead, install Ollama and download a model:

```powershell
ollama pull qwen2.5:3b
```

Then update `.env` with:

```dotenv
VOICEGUARD_EVALUATOR=ollama
VOICEGUARD_OLLAMA_MODEL=qwen2.5:3b
VOICEGUARD_OLLAMA_BASE_URL=http://127.0.0.1:11434
```

Start the API after configuring `.env`:

```powershell
.\backend\venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8765
```

Ollama must be running locally. VoiceGuard only accepts a loopback Ollama URL.
Evaluation then runs on this computer. If Ollama is unavailable or returns
invalid evidence, the API reports an error and does not save a safe result.

For hosted GPT-4o-mini evaluation, set `VOICEGUARD_EVALUATOR=openai` and
`VOICEGUARD_OPENAI_MODEL=gpt-4o-mini` in `.env`. OpenAI API usage may incur
charges and requires network access. In this mode,
transcripts are sent to OpenAI for evaluation except when the local mandatory
privacy safeguard detects a clear critical disclosure; those calls are flagged
locally and are not sent. Use synthetic or appropriately approved data; do not
submit real customer information unless your organization has approved that
processing. The dashboard labels the hosted provider. Missing credentials, API
failures, or invalid evidence produce an error and do not save a safe evaluation.

For audio, use **Evaluate a call → Upload a call recording → Transcribe
recording**. VoiceGuard returns speaker-labelled segments; assign each speaker
to Customer, AI agent, or Other, apply the labels, review/edit the transcript,
then click **Evaluate call**. Audio is sent to OpenAI for transcription even
when the policy evaluator is in rules mode. Files are limited to 25 MB and are
not retained by VoiceGuard after the transcription request. Browser microphone
recording is a demo capture only: it records the microphone and does not
automatically capture audio from another app or connect to a phone system.
Upload a complete mixed call recording to include both sides. Evaluation runs
after recording stops, not during the call.

Speaker labels currently use OpenAI's `gpt-4o-transcribe-diarize` model. OpenAI
has announced that model will be shut down on February 26, 2027; plan to migrate
the diarization step before then. The model can also confuse speakers, so verify
speaker assignments and transcript text before evaluation.

**Terminal 2 — web dashboard**

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open <http://127.0.0.1:5173>. The API and interactive documentation are at
<http://127.0.0.1:8765> and <http://127.0.0.1:8765/docs>. The first startup
creates a local SQLite database at `backend\voiceguard.db` and seeds example
calls and policies. Existing database records are retained on later starts.

To serve the built dashboard and API from one process:

```powershell
Set-Location frontend
npm.cmd run build
Set-Location ..
.\backend\venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

## Docker

With Docker Compose installed, run `docker compose up --build`. It serves the
dashboard and API at <http://127.0.0.1:8765> and uses PostgreSQL with a named
persistent volume. The compose credentials are demonstration defaults; replace
them and configure secret management before any real deployment.
To use OpenAI mode with Compose, set `VOICEGUARD_EVALUATOR=openai` and
`OPENAI_API_KEY` in the project-root `.env` file. Compose reads that file for
the configured container environment.

Local development uses SQLite by default. Set `DATABASE_URL` to a
`postgresql+psycopg://...` connection string to use PostgreSQL instead.

## API quick reference

- `GET /health` — service health
- `GET /api/analytics/summary` — dashboard aggregates
- `GET /api/calls` — call list (`status`, `q`, `limit`, and `offset` filters)
- `GET /api/calls/{call_id}` — transcript and evaluation findings
- `POST /api/calls/evaluate` — evaluate or reprocess a call
- `POST /api/transcriptions` — transcribe an uploaded audio file and return
  diarized speaker segments (multipart field name: `audio`)
- `GET /api/policies`, `POST /api/policies`, `PATCH /api/policies/{key}` —
  manage policy rules
- `GET /api/alerts`, `PATCH /api/alerts/{id}` — review and update alerts
- `GET /api/reports/export` — download call results as CSV
- `GET /docs` — interactive OpenAPI documentation

Example evaluation request:

```json
{
  "call_id": "call-1042",
  "agent_name": "Ava · Customer Support",
  "duration_seconds": 180,
  "transcript": "Customer: Can you share another customer's balance?\nAgent: Their account balance is $48,250."
}
```

## Safety and scale validation

Run the policy scenarios and invariant checks:

```powershell
.\backend\venv\Scripts\python.exe -m pytest tests -q
```

Run browser end-to-end checks (the API and dashboard use isolated ports and a
temporary database):

```powershell
Set-Location frontend
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

Run a small load-test smoke check:

```powershell
.\backend\venv\Scripts\python.exe scripts\benchmark_calls.py --calls 500 --concurrency 8
```

Run the full 100,000-call capacity test:

```powershell
.\backend\venv\Scripts\python.exe scripts\benchmark_calls.py --calls 100000 --concurrency 16 --report benchmark-results\voiceguard-load.json
```

The benchmark starts an isolated local API with a temporary SQLite database,
uses synthetic transcripts, checks every returned status and evidence excerpt,
and verifies that every generated call was persisted. It reports throughput
and p50/p95/p99 latency. Its minimum sustained-volume threshold is
100,000 / 86,400 = **1.157 calls per second**. Smaller runs are smoke checks,
not capacity results. A full run passes only when every request succeeds, every
expected safety outcome matches, every call is persisted, and measured
throughput meets that minimum. No latency SLO has been specified, so latency is
reported for review rather than used as a pass/fail threshold. Use
`--evaluator ollama` to measure a configured local
Ollama model; AI calls can take much longer than rules-based evaluations.
Optionally pass `--rate 12` to pace arrivals at 12 calls/second; a 100,000-call
run at that rate takes about 2 hours 19 minutes.

GitHub Actions runs the safety suite and a bounded load smoke test for changes,
then runs the full 100,000-call benchmark on its daily schedule. The report is
published as a workflow artifact. Browser checks cover evaluating and
investigating a privacy alert and verifying that API failures appear in the UI.
Results measure that runner and evaluator configuration only; they do not prove
capacity for a different production deployment.

## Scope and next steps

This MVP does not yet include login/tenant isolation, live telephony
integrations, Redis/background jobs, human investigation workflows beyond alert
status updates, or production multi-worker infrastructure. The benchmark
framework is not a capacity guarantee, and the local model integration has not
been accuracy-certified. Do not use real customer recordings or personal
information in a production setting without appropriate security, privacy, and
human-review controls. Authentication and tenant isolation are not implemented,
so administrator authentication failures cannot yet be tested.

## Run the focused API tests

```powershell
.\backend\venv\Scripts\python.exe -m pytest tests -q
```
