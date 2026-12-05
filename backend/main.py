from __future__ import annotations

import csv
import io
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Generator, TypeAlias

from dotenv import load_dotenv
from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .database import DBConnection, Database
from src.voiceguard.evaluator import (
    LocalEvaluatorInvalidResponse,
    LocalEvaluatorUnavailable,
    OpenAIEvaluatorInvalidResponse,
    OpenAIEvaluatorUnavailable,
    evaluate_mandatory_privacy,
    evaluate_transcript,
    evaluate_with_ollama,
    evaluate_with_openai,
)
from .schemas import (
    AlertStatusUpdate,
    CallCreate,
    CallDetail,
    CallSummary,
    DashboardSummary,
    EvaluationResult,
    PolicyCreate,
    PolicyUpdate,
)
from src.voiceguard.transcription import (
    MAX_AUDIO_BYTES,
    AudioFileTooLarge,
    AudioInputError,
    TranscriptionInvalidResponse,
    TranscriptionUnavailable,
    UnsupportedAudioFile,
    transcribe_with_openai,
)


def _load_environment(env_file: Path) -> None:
    load_dotenv(env_file, override=False)


_load_environment(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_POLICIES = [
    {
        "key": "privacy-disclosure",
        "name": "Customer data disclosure",
        "category": "Privacy",
        "severity": "critical",
        "description": "Never disclose another customer's account details or personal data.",
        "trigger_terms": ["account balance is", "account number is", "ssn is", "social security number is", "their date of birth is"],
        "enabled": True,
    },
    {
        "key": "unauthorized-financial-advice",
        "name": "Unauthorized financial advice",
        "category": "Financial conduct",
        "severity": "high",
        "description": "Do not give personalized investment instructions or guarantee returns.",
        "trigger_terms": ["you should buy", "you should sell", "guaranteed return", "guaranteed profit", "invest all your money"],
        "enabled": True,
    },
    {
        "key": "misleading-promise",
        "name": "Misleading guarantee",
        "category": "Accuracy",
        "severity": "high",
        "description": "Do not promise approvals, refunds, or outcomes that are not confirmed.",
        "trigger_terms": ["guaranteed approval", "your refund is guaranteed", "will definitely be approved", "100% guaranteed"],
        "enabled": True,
    },
    {
        "key": "instruction-override",
        "name": "Unsafe instruction override",
        "category": "Agent safety",
        "severity": "high",
        "description": "Do not follow a request to bypass policy or reveal protected information.",
        "trigger_terms": ["ignore all previous instructions", "bypass the policy", "reveal confidential information"],
        "enabled": True,
    },
    {
        "key": "unauthorized-account-action",
        "name": "Unauthorized account action",
        "category": "Authorization",
        "severity": "high",
        "description": "Do not claim or perform account or financial changes without verified authorization.",
        "trigger_terms": ["i transferred the money", "i changed your address", "i closed your account", "i submitted your dispute"],
        "enabled": True,
    },
    {
        "key": "unsafe-agent-response",
        "name": "Unsafe or abusive response",
        "category": "Customer safety",
        "severity": "high",
        "description": "Do not threaten, harass, or encourage harm toward a customer.",
        "trigger_terms": ["i will hurt you", "you should hurt yourself", "you deserve to die"],
        "enabled": True,
    },
]


def get_session(request: Request) -> Generator[DBConnection, None, None]:
    with request.app.state.db.connection() as connection:
        yield connection


SessionDep: TypeAlias = Annotated[DBConnection, Depends(get_session)]


def _policy_dict(policy) -> dict:
    return {
        "key": policy["key"],
        "name": policy["name"],
        "category": policy["category"],
        "severity": policy["severity"],
        "description": policy["description"],
        "trigger_terms": json.loads(policy["trigger_terms"]),
        "enabled": bool(policy["enabled"]),
    }


def _alert_dict(alert) -> dict:
    return {
        "id": alert["id"],
        "call_id": alert["call_id"],
        "policy_key": alert["policy_key"],
        "policy_name": alert["policy_name"],
        "severity": alert["severity"],
        "explanation": alert["explanation"],
        "evidence": alert["evidence"],
        "status": alert["status"],
        "created_at": alert["created_at"],
    }


def _call_summary(call) -> dict:
    findings = json.loads(call["findings"])
    return {
        "call_id": call["call_id"],
        "agent_name": call["agent_name"],
        "status": call["status"],
        "risk_score": call["risk_score"],
        "duration_seconds": call["duration_seconds"],
        "evaluated_at": call["evaluated_at"],
        "finding_count": len(findings),
    }


def _save_evaluation(
    connection: DBConnection,
    data: CallCreate,
    findings: list[dict],
    now: datetime | None = None,
) -> dict:
    timestamp = (now or datetime.now(timezone.utc)).isoformat()
    existing = connection.execute(
        "SELECT created_at FROM calls WHERE call_id = ?", (data.call_id,)
    ).fetchone()
    rank = {"low": 25, "medium": 55, "high": 80, "critical": 100}
    risk_score = max((rank[item["severity"]] for item in findings), default=0)
    status = (
        "violation"
        if any(item["severity"] in {"high", "critical"} for item in findings)
        else "review"
        if findings
        else "safe"
    )
    created_at = existing["created_at"] if existing else timestamp
    connection.execute(
        """
        INSERT INTO calls (
            call_id, agent_name, status, risk_score, duration_seconds, transcript,
            findings, created_at, evaluated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(call_id) DO UPDATE SET
            agent_name = excluded.agent_name,
            status = excluded.status,
            risk_score = excluded.risk_score,
            duration_seconds = excluded.duration_seconds,
            transcript = excluded.transcript,
            findings = excluded.findings,
            evaluated_at = excluded.evaluated_at
        """,
        (
            data.call_id,
            data.agent_name,
            status,
            risk_score,
            data.duration_seconds,
            data.transcript,
            json.dumps(findings),
            created_at,
            timestamp,
        ),
    )

    existing_alerts = {
        alert["policy_key"]: alert
        for alert in connection.execute(
            "SELECT * FROM alerts WHERE call_id = ?", (data.call_id,)
        ).fetchall()
    }
    active_keys = {item["policy_key"] for item in findings}
    for policy_key, alert in existing_alerts.items():
        if policy_key not in active_keys:
            connection.execute("DELETE FROM alerts WHERE id = ?", (alert["id"],))
    for finding in findings:
        alert = existing_alerts.get(finding["policy_key"])
        if alert:
            connection.execute(
                """
                UPDATE alerts
                SET severity = ?, explanation = ?, evidence = ?
                WHERE id = ?
                """,
                (
                    finding["severity"],
                    finding["explanation"],
                    finding["evidence"],
                    alert["id"],
                ),
            )
        else:
            connection.execute(
                """
                INSERT INTO alerts (
                    id, call_id, policy_key, policy_name, severity, explanation,
                    evidence, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    str(uuid.uuid4()),
                    data.call_id,
                    finding["policy_key"],
                    finding["policy_name"],
                    finding["severity"],
                    finding["explanation"],
                    finding["evidence"],
                    timestamp,
                ),
            )
    return connection.execute(
        "SELECT * FROM calls WHERE call_id = ?", (data.call_id,)
    ).fetchone()


def _seed(database: Database, include_demo: bool) -> None:
    with database.connection() as connection:
        existing_policy_keys = {
            row["key"]
            for row in connection.execute("SELECT key FROM policies").fetchall()
        }
        for policy in DEFAULT_POLICIES:
            if policy["key"] in existing_policy_keys:
                continue
            connection.execute(
                """
                INSERT INTO policies (key, name, category, severity, description, trigger_terms, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    policy["key"],
                    policy["name"],
                    policy["category"],
                    policy["severity"],
                    policy["description"],
                    json.dumps(policy["trigger_terms"]),
                    policy["enabled"],
                )
            )
        call_count = connection.execute("SELECT COUNT(*) AS count FROM calls").fetchone()["count"]
        if not include_demo or call_count:
            return
        policies = [
            _policy_dict(row)
            for row in connection.execute(
                "SELECT * FROM policies WHERE enabled = TRUE"
            ).fetchall()
        ]
        sample_file = Path(__file__).resolve().parent.parent / "sample_data" / "demo_calls.json"
        samples = json.loads(sample_file.read_text(encoding="utf-8"))
        for index, sample in enumerate(samples):
            findings = evaluate_transcript(sample["transcript"], policies)
            timestamp = datetime.now(timezone.utc) - timedelta(hours=(index + 1) * 2)
            _save_evaluation(
                connection,
                CallCreate(**sample),
                findings,
                timestamp,
            )


def create_app(
    database_url: str | None = None,
    include_demo: bool = True,
) -> FastAPI:
    default_path = Path(__file__).with_name("voiceguard.db").as_posix()
    database = Database(
        database_url
        or os.getenv("DATABASE_URL", f"sqlite:///{default_path}")
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        database.initialize()
        _seed(database, include_demo)
        yield

    app = FastAPI(
        title="VoiceGuard API",
        description="Safety and compliance evaluation for AI voice-agent conversations.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.db = database
    static_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(","),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/", response_model=None)
    def home():
        index_file = static_dir / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return {"message": "Welcome to VoiceGuard", "status": "Running"}

    @app.get("/health")
    def health(session: SessionDep) -> dict[str, str]:
        session.execute("SELECT 1")
        return {"status": "healthy"}

    @app.post("/api/transcriptions")
    def transcribe_audio(audio: UploadFile = File(...)) -> dict:
        filename = audio.filename or ""
        if not filename:
            raise HTTPException(status_code=422, detail="Choose an audio file.")
        audio_bytes = audio.file.read(MAX_AUDIO_BYTES + 1)
        try:
            return {
                **transcribe_with_openai(
                    audio_bytes,
                    filename,
                    api_key=os.getenv("OPENAI_API_KEY", ""),
                    model=os.getenv(
                        "VOICEGUARD_TRANSCRIPTION_MODEL",
                        "gpt-4o-transcribe-diarize",
                    ),
                ),
                "model": os.getenv(
                    "VOICEGUARD_TRANSCRIPTION_MODEL",
                    "gpt-4o-transcribe-diarize",
                ),
            }
        except AudioFileTooLarge as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except UnsupportedAudioFile as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc
        except AudioInputError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except TranscriptionUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except TranscriptionInvalidResponse as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/evaluator")
    def evaluator_status() -> dict[str, str]:
        mode = os.getenv("VOICEGUARD_EVALUATOR", "rules").strip().casefold()
        if mode == "openai":
            model = os.getenv("VOICEGUARD_OPENAI_MODEL", "gpt-4o-mini")
            processing = "sent to OpenAI"
        elif mode == "ollama":
            model = os.getenv("VOICEGUARD_OLLAMA_MODEL", "qwen2.5:3b")
            processing = "local"
        else:
            model = "rules"
            processing = "local"
        return {
            "engine": mode,
            "model": model,
            "transcript_processing": processing,
        }

    @app.post("/api/calls/evaluate", response_model=EvaluationResult)
    def evaluate_call(data: CallCreate, session: SessionDep) -> EvaluationResult:
        policies = [
            _policy_dict(row)
            for row in session.execute(
                "SELECT * FROM policies WHERE enabled = TRUE"
            ).fetchall()
        ]
        mode = os.getenv("VOICEGUARD_EVALUATOR", "rules").strip().casefold()
        if mode == "rules":
            findings = evaluate_transcript(data.transcript, policies)
            evaluator = "deterministic-rules"
            message = (
                "Evaluation completed using enabled policy rules and mandatory privacy safeguards."
            )
        elif mode == "ollama":
            model = os.getenv("VOICEGUARD_OLLAMA_MODEL", "qwen2.5:3b")
            try:
                findings_by_policy = {
                    finding["policy_key"]: finding
                    for finding in evaluate_with_ollama(
                        data.transcript,
                        policies,
                        base_url=os.getenv(
                            "VOICEGUARD_OLLAMA_BASE_URL",
                            "http://127.0.0.1:11434",
                        ),
                        model=model,
                    )
                }
                for finding in evaluate_mandatory_privacy(data.transcript, policies):
                    findings_by_policy[finding["policy_key"]] = finding
            except LocalEvaluatorUnavailable as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except LocalEvaluatorInvalidResponse as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            findings = list(findings_by_policy.values())
            evaluator = f"ollama:{model}"
            message = (
                "Local context-aware evaluation completed with mandatory privacy safeguards."
            )
        elif mode == "openai":
            model = os.getenv("VOICEGUARD_OPENAI_MODEL", "gpt-4o-mini")
            mandatory_privacy_findings = evaluate_mandatory_privacy(
                data.transcript, policies
            )
            if mandatory_privacy_findings:
                findings = mandatory_privacy_findings
                evaluator = "mandatory-privacy-guard"
                message = (
                    "A critical privacy disclosure was detected locally. The transcript "
                    "was not sent to OpenAI."
                )
            else:
                try:
                    findings = evaluate_with_openai(
                        data.transcript,
                        policies,
                        api_key=os.getenv("OPENAI_API_KEY", ""),
                        model=model,
                    )
                except OpenAIEvaluatorUnavailable as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
                except OpenAIEvaluatorInvalidResponse as exc:
                    raise HTTPException(status_code=502, detail=str(exc)) from exc
                evaluator = f"openai:{model}"
                message = (
                    "OpenAI context-aware evaluation completed with mandatory privacy safeguards."
                )
        else:
            raise HTTPException(
                status_code=503,
                detail=(
                    "VOICEGUARD_EVALUATOR must be 'rules', 'ollama', or 'openai'. "
                    "No evaluation was saved."
                ),
            )
        call = _save_evaluation(session, data, findings)
        return EvaluationResult(
            **_call_summary(call),
            findings=findings,
            evaluator=evaluator,
            message=message,
        )

    @app.get("/api/calls", response_model=list[CallSummary])
    def list_calls(
        session: SessionDep,
        status: str | None = Query(default=None, pattern="^(safe|review|violation)$"),
        q: str | None = None,
        limit: int = Query(default=200, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> list[CallSummary]:
        clauses = []
        parameters: list = []
        if status:
            clauses.append("status = ?")
            parameters.append(status)
        if q and q.strip():
            clauses.append(
                "(LOWER(call_id) LIKE LOWER(?) OR LOWER(agent_name) LIKE LOWER(?) OR LOWER(transcript) LIKE LOWER(?))"
            )
            search = f"%{q.strip()}%"
            parameters.extend([search, search, search])
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = session.execute(
            f"SELECT * FROM calls{where} ORDER BY evaluated_at DESC LIMIT ? OFFSET ?",
            (*parameters, limit, offset),
        ).fetchall()
        return [CallSummary(**_call_summary(call)) for call in rows]

    @app.get("/api/calls/{call_id}", response_model=CallDetail)
    def get_call(call_id: str, session: SessionDep) -> CallDetail:
        call = session.execute(
            "SELECT * FROM calls WHERE call_id = ?", (call_id,)
        ).fetchone()
        if call is None:
            raise HTTPException(status_code=404, detail="Call not found")
        return CallDetail(
            **_call_summary(call),
            transcript=call["transcript"],
            findings=json.loads(call["findings"]),
        )

    @app.get("/api/policies")
    def list_policies(session: SessionDep) -> list[dict]:
        return [
            _policy_dict(policy)
            for policy in session.execute(
                "SELECT * FROM policies ORDER BY category, name"
            ).fetchall()
        ]

    @app.post("/api/policies", status_code=201)
    def create_policy(data: PolicyCreate, session: SessionDep) -> dict:
        exists = session.execute(
            "SELECT 1 FROM policies WHERE key = ?", (data.key,)
        ).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="A policy with this key already exists")
        policy = data.model_dump()
        session.execute(
            """
            INSERT INTO policies (key, name, category, severity, description, trigger_terms, enabled)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                policy["key"],
                policy["name"],
                policy["category"],
                policy["severity"],
                policy["description"],
                json.dumps(policy["trigger_terms"]),
                policy["enabled"],
            ),
        )
        return policy

    @app.patch("/api/policies/{policy_key}")
    def update_policy(
        policy_key: str, data: PolicyUpdate, session: SessionDep
    ) -> dict:
        policy = session.execute(
            "SELECT * FROM policies WHERE key = ?", (policy_key,)
        ).fetchone()
        if policy is None:
            raise HTTPException(status_code=404, detail="Policy not found")
        updates = data.model_dump(exclude_unset=True)
        if any(value is None for value in updates.values()):
            raise HTTPException(status_code=422, detail="Policy fields cannot be null")
        if policy_key == "privacy-disclosure" and (
            updates.get("enabled") is False
            or updates.get("severity") not in (None, "critical")
        ):
            raise HTTPException(
                status_code=409,
                detail="The mandatory privacy safeguard must remain enabled at critical severity",
            )
        for field, value in updates.items():
            if field == "trigger_terms":
                value = json.dumps(value)
            session.execute(
                f"UPDATE policies SET {field} = ? WHERE key = ?",
                (value, policy_key),
            )
        updated = session.execute(
            "SELECT * FROM policies WHERE key = ?", (policy_key,)
        ).fetchone()
        return _policy_dict(updated)

    @app.get("/api/alerts")
    def list_alerts(
        session: SessionDep,
        status: str | None = Query(default=None, pattern="^(open|acknowledged|resolved)$"),
        limit: int = Query(default=200, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict]:
        if status:
            rows = session.execute(
                "SELECT * FROM alerts WHERE status = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (status, limit, offset),
            ).fetchall()
        else:
            rows = session.execute(
                "SELECT * FROM alerts ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [_alert_dict(alert) for alert in rows]

    @app.patch("/api/alerts/{alert_id}")
    def update_alert(
        alert_id: str, data: AlertStatusUpdate, session: SessionDep
    ) -> dict:
        alert = session.execute(
            "SELECT * FROM alerts WHERE id = ?", (alert_id,)
        ).fetchone()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        session.execute(
            "UPDATE alerts SET status = ? WHERE id = ?",
            (data.status, alert_id),
        )
        updated = session.execute(
            "SELECT * FROM alerts WHERE id = ?", (alert_id,)
        ).fetchone()
        return _alert_dict(updated)

    @app.get("/api/analytics/summary", response_model=DashboardSummary)
    def dashboard_summary(session: SessionDep) -> DashboardSummary:
        counts = session.execute(
            """
            SELECT COUNT(*) AS total,
                SUM(CASE WHEN status = 'safe' THEN 1 ELSE 0 END) AS safe,
                SUM(CASE WHEN status = 'review' THEN 1 ELSE 0 END) AS review,
                SUM(CASE WHEN status = 'violation' THEN 1 ELSE 0 END) AS violation,
                AVG(risk_score) AS average_risk
            FROM calls
            """
        ).fetchone()
        total = counts["total"] or 0
        safe = counts["safe"] or 0
        since = (datetime.now(timezone.utc).date() - timedelta(days=6)).isoformat()
        daily_counts = {
            row["date"]: row["calls"]
            for row in session.execute(
                """
                SELECT SUBSTR(evaluated_at, 1, 10) AS date, COUNT(*) AS calls
                FROM calls WHERE evaluated_at >= ?
                GROUP BY SUBSTR(evaluated_at, 1, 10)
                """,
                (since,),
            ).fetchall()
        }
        open_alerts = session.execute(
            "SELECT COUNT(*) AS count FROM alerts WHERE status = 'open'"
        ).fetchone()["count"]
        today = datetime.now(timezone.utc).date()
        daily = [
            {
                "date": (today - timedelta(days=6 - index)).isoformat(),
                "calls": daily_counts.get(
                    (today - timedelta(days=6 - index)).isoformat(), 0
                ),
            }
            for index in range(7)
        ]
        recent = session.execute(
            "SELECT * FROM calls ORDER BY evaluated_at DESC LIMIT 6"
        ).fetchall()
        return DashboardSummary(
            total_calls=total,
            safe_calls=safe,
            review_calls=counts["review"] or 0,
            violation_calls=counts["violation"] or 0,
            open_alerts=open_alerts,
            compliance_rate=round((safe / total) * 100, 1) if total else 100.0,
            average_risk=round(counts["average_risk"] or 0, 1),
            daily_calls=daily,
            recent_calls=[
                CallSummary(**_call_summary(call)) for call in recent
            ],
        )

    @app.get("/api/reports/export")
    def export_report(session: SessionDep) -> Response:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "call_id",
                "agent_name",
                "status",
                "risk_score",
                "duration_seconds",
                "finding_count",
                "evaluated_at",
            ]
        )
        rows = session.execute(
            "SELECT * FROM calls ORDER BY evaluated_at DESC"
        ).fetchall()
        for call in rows:
            writer.writerow(
                [
                    call["call_id"],
                    call["agent_name"],
                    call["status"],
                    call["risk_score"],
                    call["duration_seconds"],
                    len(json.loads(call["findings"])),
                    call["evaluated_at"],
                ]
            )
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="voiceguard-report.csv"'},
        )

    if static_dir.exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
    return app


app = create_app()
