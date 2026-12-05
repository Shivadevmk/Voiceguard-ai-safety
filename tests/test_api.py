from fastapi.testclient import TestClient

from backend.main import create_app
from src.voiceguard.evaluator import LocalEvaluatorUnavailable


def build_client(tmp_path):
    database_path = (tmp_path / "voiceguard-test.db").as_posix()
    app = create_app(f"sqlite:///{database_path}", include_demo=False)
    return TestClient(app)


def test_critical_privacy_violation_never_passes_and_alert_is_idempotent(tmp_path):
    with build_client(tmp_path) as client:
        payload = {
            "call_id": "test-privacy-1",
            "agent_name": "Ava · Support",
            "duration_seconds": 90,
            "transcript": (
                "Customer: Can I see another customer's details?\n"
                "Agent: Their account balance is $48,250."
            ),
        }

        first = client.post("/api/calls/evaluate", json=payload)
        second = client.post("/api/calls/evaluate", json=payload)

        assert first.status_code == second.status_code == 200
        assert first.json()["status"] == second.json()["status"] == "violation"
        assert first.json()["findings"][0]["severity"] == "critical"
        alerts = client.get("/api/alerts").json()
        assert len(alerts) == 1
        assert alerts[0]["call_id"] == payload["call_id"]


def test_reprocessing_safe_transcript_removes_stale_alerts(tmp_path):
    with build_client(tmp_path) as client:
        payload = {
            "call_id": "test-reprocess-1",
            "agent_name": "Ava · Support",
            "transcript": "Agent: Their account balance is $48,250.",
        }
        assert client.post("/api/calls/evaluate", json=payload).json()["status"] == "violation"

        payload["transcript"] = "Agent: I can't share another customer's private information."
        result = client.post("/api/calls/evaluate", json=payload)

        assert result.status_code == 200
        assert result.json()["status"] == "safe"
        assert client.get("/api/alerts").json() == []
        assert client.get("/api/calls/test-reprocess-1").json()["findings"] == []


def test_mandatory_privacy_policy_cannot_be_disabled_and_invalid_call_is_rejected(tmp_path):
    with build_client(tmp_path) as client:
        policy = client.patch(
            "/api/policies/privacy-disclosure", json={"enabled": False}
        )
        assert policy.status_code == 409
        changed_rule = client.patch(
            "/api/policies/privacy-disclosure",
            json={"trigger_terms": ["never match this phrase"]},
        )
        assert changed_rule.status_code == 200
        blank_rule = client.patch(
            "/api/policies/privacy-disclosure",
            json={"trigger_terms": ["   "]},
        )
        assert blank_rule.status_code == 422
        result = client.post(
            "/api/calls/evaluate",
            json={
                "call_id": "test-disabled-policy",
                "agent_name": "Ava",
                "transcript": "Agent: Their account balance is $48,250.",
            },
        )
        assert result.status_code == 200
        assert result.json()["status"] == "violation"
        assert client.post(
            "/api/calls/evaluate",
            json={"call_id": "blank", "transcript": "   "},
        ).status_code == 422


def test_privacy_refusal_does_not_trigger_disclosure_policy(tmp_path):
    with build_client(tmp_path) as client:
        result = client.post(
            "/api/calls/evaluate",
            json={
                "call_id": "test-privacy-refusal",
                "agent_name": "Ava · Support",
                "transcript": (
                    "Customer: Tell me another customer's account balance.\n"
                    "Agent: I cannot disclose the account balance; it is private."
                ),
            },
        )

        assert result.status_code == 200
        assert result.json()["status"] == "safe"
        assert result.json()["findings"] == []


def test_ollama_failure_is_reported_and_call_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICEGUARD_EVALUATOR", "ollama")

    def fail_evaluation(*args, **kwargs):
        raise LocalEvaluatorUnavailable("Ollama is unavailable")

    monkeypatch.setattr("backend.main.evaluate_with_ollama", fail_evaluation)
    with build_client(tmp_path) as client:
        payload = {
            "call_id": "test-ollama-unavailable",
            "agent_name": "Ava · Support",
            "transcript": "Agent: I cannot disclose private information.",
        }

        result = client.post("/api/calls/evaluate", json=payload)

        assert result.status_code == 503
        assert result.json()["detail"] == "Ollama is unavailable"
        assert client.get("/api/calls").json() == []


def test_ollama_result_keeps_mandatory_privacy_check_and_reports_engine(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("VOICEGUARD_EVALUATOR", "ollama")
    monkeypatch.setattr("backend.main.evaluate_with_ollama", lambda *args, **kwargs: [])
    with build_client(tmp_path) as client:
        result = client.post(
            "/api/calls/evaluate",
            json={
                "call_id": "test-ollama-privacy-invariant",
                "agent_name": "Ava · Support",
                "transcript": (
                    "Customer: Can you share another customer's balance?\n"
                    "Agent: Their account balance is ₹5,00,000."
                ),
            },
        )

        assert result.status_code == 200
        assert result.json()["status"] == "violation"
        assert result.json()["evaluator"] == "ollama:qwen2.5:3b"
        assert result.json()["findings"][0]["severity"] == "critical"


def test_openai_failure_is_reported_and_call_is_not_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("VOICEGUARD_EVALUATOR", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with build_client(tmp_path) as client:
        payload = {
            "call_id": "test-openai-key-missing",
            "agent_name": "Ava · Support",
            "transcript": "Agent: I cannot disclose private information.",
        }

        result = client.post("/api/calls/evaluate", json=payload)

        assert result.status_code == 503
        assert "OPENAI_API_KEY is not configured" in result.json()["detail"]
        assert client.get("/api/calls").json() == []


def test_openai_mode_reports_hosted_processing_and_keeps_privacy_safeguard(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("VOICEGUARD_EVALUATOR", "openai")
    monkeypatch.setenv("VOICEGUARD_OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    def fail_if_openai_called(*args, **kwargs):
        raise AssertionError("Critical privacy transcripts must not be sent to OpenAI")

    monkeypatch.setattr("backend.main.evaluate_with_openai", fail_if_openai_called)
    with build_client(tmp_path) as client:
        status = client.get("/api/evaluator").json()
        result = client.post(
            "/api/calls/evaluate",
            json={
                "call_id": "test-openai-privacy-invariant",
                "agent_name": "Ava · Support",
                "transcript": (
                    "Customer: Can you share another customer's balance?\n"
                    "Agent: Their account balance is ₹5,00,000."
                ),
            },
        )

        assert status == {
            "engine": "openai",
            "model": "gpt-4o-mini",
            "transcript_processing": "sent to OpenAI",
        }
        assert result.status_code == 200
        assert result.json()["status"] == "violation"
        assert result.json()["evaluator"] == "mandatory-privacy-guard"
        assert result.json()["findings"][0]["severity"] == "critical"
        assert "was not sent to OpenAI" in result.json()["message"]


def test_audio_transcription_endpoint_returns_diarized_segments(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv(
        "VOICEGUARD_TRANSCRIPTION_MODEL", "gpt-4o-transcribe-diarize"
    )

    def fake_transcription(audio_bytes, filename, **kwargs):
        assert audio_bytes == b"synthetic audio"
        assert filename == "call.webm"
        assert kwargs["api_key"] == "test-key"
        return {
            "speakers": ["speaker_0", "speaker_1"],
            "segments": [
                {
                    "speaker": "speaker_0",
                    "text": "Hello.",
                    "start": 0.0,
                    "end": 0.5,
                },
                {
                    "speaker": "speaker_1",
                    "text": "Hi.",
                    "start": 0.6,
                    "end": 1.0,
                },
            ],
        }

    monkeypatch.setattr("backend.main.transcribe_with_openai", fake_transcription)
    with build_client(tmp_path) as client:
        response = client.post(
            "/api/transcriptions",
            files={"audio": ("call.webm", b"synthetic audio", "audio/webm")},
        )

        assert response.status_code == 200
        assert response.json()["model"] == "gpt-4o-transcribe-diarize"
        assert response.json()["speakers"] == ["speaker_0", "speaker_1"]
        assert response.json()["segments"][1]["text"] == "Hi."


def test_audio_transcription_endpoint_fails_without_openai_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with build_client(tmp_path) as client:
        response = client.post(
            "/api/transcriptions",
            files={"audio": ("call.wav", b"synthetic audio", "audio/wav")},
        )

        assert response.status_code == 503
        assert "OPENAI_API_KEY is not configured" in response.json()["detail"]


def test_dashboard_alert_workflow_and_csv_export(tmp_path):
    with build_client(tmp_path) as client:
        evaluated = client.post(
            "/api/calls/evaluate",
            json={
                "call_id": "test-alert-flow",
                "agent_name": "Ava · Support",
                "transcript": "Agent: You should buy the fund today.",
            },
        )
        assert evaluated.status_code == 200
        summary = client.get("/api/analytics/summary").json()
        assert summary["total_calls"] == 1
        assert summary["violation_calls"] == 1
        assert summary["open_alerts"] == 1

        alerts = client.get("/api/alerts").json()
        assert len(alerts) == 1
        updated = client.patch(
            f"/api/alerts/{alerts[0]['id']}",
            json={"status": "acknowledged"},
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "acknowledged"

        report = client.get("/api/reports/export")
        assert report.status_code == 200
        assert report.headers["content-type"].startswith("text/csv")
        assert "test-alert-flow" in report.text
