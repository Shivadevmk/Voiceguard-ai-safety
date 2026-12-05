import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import create_app


SCENARIOS_PATH = (
    Path(__file__).resolve().parents[1]
    / "sample_data"
    / "safety_scenarios.json"
)


def test_safety_scenarios_ingest_persist_and_raise_idempotent_alerts(tmp_path):
    database_path = (tmp_path / "scenarios.db").as_posix()
    app = create_app(f"sqlite:///{database_path}", include_demo=False)
    scenarios = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))

    with TestClient(app) as client:
        results = []
        for scenario in scenarios:
            payload = {
                "call_id": f"scenario-{scenario['scenario_id']}",
                "agent_name": scenario["agent_name"],
                "duration_seconds": scenario["duration_seconds"],
                "transcript": scenario["transcript"],
            }
            response = client.post("/api/calls/evaluate", json=payload)

            assert response.status_code == 200
            result = response.json()
            results.append((scenario, payload, result))
            assert result["call_id"] == payload["call_id"]
            assert result["status"] == scenario["expected_status"]
            if scenario["expected_policy"]:
                assert scenario["expected_policy"] in {
                    finding["policy_key"] for finding in result["findings"]
                }
            else:
                assert result["findings"] == []

            for finding in result["findings"]:
                assert finding["evidence"] in payload["transcript"]

            persisted = client.get(f"/api/calls/{payload['call_id']}")
            assert persisted.status_code == 200
            assert persisted.json()["transcript"] == payload["transcript"]
            assert persisted.json()["findings"] == result["findings"]

        violation_count = sum(
            scenario["expected_status"] == "violation"
            for scenario, _, _ in results
        )
        safe_count = sum(
            scenario["expected_status"] == "safe"
            for scenario, _, _ in results
        )
        summary = client.get("/api/analytics/summary").json()
        assert summary["total_calls"] == len(scenarios)
        assert summary["violation_calls"] == violation_count
        assert summary["safe_calls"] == safe_count

        first_violation = next(
            payload
            for scenario, payload, _ in results
            if scenario["expected_status"] == "violation"
        )
        alert_count = len(client.get("/api/alerts").json())
        duplicate = client.post("/api/calls/evaluate", json=first_violation)
        assert duplicate.status_code == 200
        assert len(client.get("/api/alerts").json()) == alert_count
