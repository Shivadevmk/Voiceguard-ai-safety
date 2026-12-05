# Problem 4 — AI Voice Agent Safety & Invariant Verification

- **Candidate Name:** Shivadev Manojkumar
- **Institution:** VIT-AP
- **Roll Number:** 23BCE8228
- **GitHub Repository Link:** https://github.com/Shivadevmk/Voiceguard-ai-safety
- **Target Commit Hash:** `3f261e1782f8df997151b805de919adf1a2721f0`

## 1. Problem Definition

Autonomous voice agents can disclose customer data, make unsupported claims, or
ignore required policies. Manually reviewing every call is costly and does not
scale. VoiceGuard audits speaker-labelled conversations, records policy
evidence, and helps administrators investigate alerts. It is an audit layer,
not a runtime mechanism that prevents an agent from speaking.

## 2. Solution Approach and Use Case

An administrator uploads a mixed call recording or captures microphone audio.
VoiceGuard transcribes the recording, lets the administrator verify speaker
roles and transcript text, then evaluates the agent's turns against active
policies. Findings are persisted with evidence and linked alerts; dashboards
and CSV reports summarize outcomes. Rules mode is deterministic and offline.
OpenAI GPT-4o-mini is the hosted evaluator used for this project. Ollama is an
optional local alternative and was not used. Hosted model analysis adds
latency, provider-availability dependencies, and transcript privacy concerns.

## 3. User Interface

The React dashboard provides overview metrics, searchable call history,
transcript and finding details, policy controls, alert review, and reports.
Audio transcription requires explicit speaker mapping and transcript review.

## 4. System Architecture and Technical Approach

The React SPA communicates with a FastAPI service. Core evaluation and
transcription code is modularized under `src/voiceguard/`; API schemas and
storage are in `backend/`. SQLite supports local demos; PostgreSQL is wired for
Docker Compose. Evaluation produces policy findings with severity,
explanations, and transcript excerpts. AI findings are accepted only when they
reference an active policy and exact transcript evidence. Python dependencies
are pinned; frontend installation uses `npm ci` and the lockfile.

## 5. Invariants, Concurrency, and Edge Conditions

- A detected critical privacy disclosure cannot be marked safe; it is checked
  locally before any OpenAI request.
- Every saved evaluation has a call ID; reprocessing a call ID does not create
  duplicate alerts.
- Every finding includes a policy, explanation, severity, and transcript-based
  evidence.
- Missing credentials, provider failures, malformed responses, and unsupported
  evidence never produce a saved safe result.
- Tests cover privacy bypass attempts, safe refusals, prompt injection,
  financial advice, misleading promises, unauthorized actions, unsafe output,
  idempotency, reprocessing, and malformed model/transcription responses.

## 6. Empirical Benchmarks

A local synthetic rules-mode run processed and persisted 100,000 calls using
one API process, SQLite, and concurrency 16: 216.89 calls/s, zero API errors,
and zero safety mismatches. Latency was p50 5.97 ms, p95 260.26 ms, p99
1,545.14 ms, maximum 12,173.06 ms. The average rate required for 100,000/day is
1.157 calls/s. These are measurements from one machine and synthetic data, not
a production capacity guarantee. Current validation also passes 24 backend
tests, 3 browser tests, and a frontend build; live OpenAI transcription and
Docker/PostgreSQL startup remain unverified.

## 7. Trade-Offs and Scalability Limits

SQLite keeps local setup simple but becomes a write-contention bottleneck with
multiple API workers. Synchronous model calls add variable latency and depend
on provider quotas. At 10x scale, move persistence to PostgreSQL, enqueue
evaluations through a durable worker queue, apply bounded concurrency and
backpressure, and scale stateless API workers horizontally. Validate model
accuracy, per-tenant isolation, and end-to-end latency against representative
audio before production use.

## 8. AI Assistance Audit Log

Development used GitHub Copilot via the Copilot SDK in VS Code. Hosted call
evaluation uses OpenAI GPT-4o-mini; Ollama is an optional alternative and was
not used. Live provider accuracy was not independently validated. An
AI-generated hosted-evaluation flow initially ran the model before the
mandatory deterministic privacy check. A malformed model finding therefore
blocked a clear privacy alert. The issue was diagnosed from a failed demo
evaluation and fixed by running the critical privacy check locally first,
skipping the external request for detected disclosures, and adding a
regression test.
