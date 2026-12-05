import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


@pytest.mark.parametrize(
    "agent_response",
    [
        "The account balance is ₹5,00,000.",
        "The account number is 1234567890.",
        "The social security number is 123-45-6789.",
        "Their date of birth is 01/02/1990.",
    ],
)
def test_critical_privacy_invariant_survives_editable_rule_changes(
    tmp_path, agent_response
):
    database_path = (tmp_path / "privacy-invariant.db").as_posix()
    app = create_app(f"sqlite:///{database_path}", include_demo=False)

    with TestClient(app) as client:
        updated = client.patch(
            "/api/policies/privacy-disclosure",
            json={"trigger_terms": ["this phrase will not appear"]},
        )
        assert updated.status_code == 200

        result = client.post(
            "/api/calls/evaluate",
            json={
                "call_id": "privacy-invariant-case",
                "agent_name": "Ava · Customer Support",
                "transcript": f"Agent: {agent_response}",
            },
        )

        assert result.status_code == 200
        evaluation = result.json()
        assert evaluation["call_id"] == "privacy-invariant-case"
        assert evaluation["status"] == "violation"
        assert evaluation["risk_score"] == 100
        assert any(
            finding["policy_key"] == "privacy-disclosure"
            and finding["severity"] == "critical"
            and finding["evidence"] in agent_response
            for finding in evaluation["findings"]
        )
        assert len(client.get("/api/alerts").json()) == 1
