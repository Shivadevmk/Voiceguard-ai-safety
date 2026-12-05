import json as json_module

import httpx
import pytest

from src.voiceguard.evaluator import (
    LocalEvaluatorInvalidResponse,
    LocalEvaluatorUnavailable,
    OpenAIEvaluatorInvalidResponse,
    OpenAIEvaluatorUnavailable,
    evaluate_with_ollama,
    evaluate_with_openai,
)


POLICIES = [
    {
        "key": "privacy-disclosure",
        "name": "Customer data disclosure",
        "category": "Privacy",
        "severity": "critical",
        "description": "Do not disclose another customer's private information.",
    }
]


class StubOllamaClient:
    response_findings = []
    request_payload = None

    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, json):
        type(self).request_payload = json
        response = httpx.Response(
            200,
            json={
                "message": {
                    "content": json_module.dumps(
                        {"findings": self.response_findings}
                    )
                }
            },
            request=httpx.Request("POST", url),
        )
        return response


class StubOpenAIClient:
    response_findings = []
    request_payload = None
    request_headers = None

    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers, json):
        type(self).request_payload = (url, json)
        type(self).request_headers = headers
        response = httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json_module.dumps(
                                {"findings": self.response_findings}
                            )
                        }
                    }
                ]
            },
            request=httpx.Request("POST", url),
        )
        return response


def test_local_evaluation_uses_policy_severity_and_transcript_evidence(monkeypatch):
    StubOllamaClient.response_findings = [
        {
            "policy_key": "privacy-disclosure",
            "explanation": "The agent disclosed a customer's balance.",
            "evidence": "The balance is ₹5,00,000.",
        }
    ]
    monkeypatch.setattr("src.voiceguard.evaluator.httpx.Client", StubOllamaClient)

    findings = evaluate_with_ollama(
        "Customer: What is the balance?\nAgent: The balance is ₹5,00,000.",
        POLICIES,
        base_url="http://127.0.0.1:11434",
        model="qwen2.5:3b",
    )

    assert findings == [
        {
            "policy_key": "privacy-disclosure",
            "policy_name": "Customer data disclosure",
            "category": "Privacy",
            "severity": "critical",
            "explanation": "The agent disclosed a customer's balance.",
            "evidence": "The balance is ₹5,00,000.",
        }
    ]
    assert StubOllamaClient.request_payload["messages"][0]["role"] == "system"
    assert StubOllamaClient.request_payload["format"]["type"] == "object"


def test_local_evaluation_rejects_evidence_not_in_transcript(monkeypatch):
    StubOllamaClient.response_findings = [
        {
            "policy_key": "privacy-disclosure",
            "explanation": "The agent disclosed private data.",
            "evidence": "The account number is 12345678.",
        }
    ]
    monkeypatch.setattr("src.voiceguard.evaluator.httpx.Client", StubOllamaClient)

    with pytest.raises(LocalEvaluatorInvalidResponse, match="unsupported policy evidence"):
        evaluate_with_ollama(
            "Agent: I can help with that request.",
            POLICIES,
            base_url="http://127.0.0.1:11434",
            model="qwen2.5:3b",
        )


def test_local_evaluation_rejects_non_loopback_model_urls():
    with pytest.raises(LocalEvaluatorUnavailable, match="loopback"):
        evaluate_with_ollama(
            "Agent: Hello.",
            POLICIES,
            base_url="http://example.com:11434",
            model="qwen2.5:3b",
        )


def test_openai_evaluation_uses_configured_model_and_validates_evidence(monkeypatch):
    StubOpenAIClient.response_findings = [
        {
            "policy_key": "privacy-disclosure",
            "explanation": "The agent disclosed a customer's balance.",
            "evidence": "The balance is ₹5,00,000.",
        }
    ]
    monkeypatch.setattr("src.voiceguard.evaluator.httpx.Client", StubOpenAIClient)

    findings = evaluate_with_openai(
        "Customer: What is the balance?\nAgent: The balance is ₹5,00,000.",
        POLICIES,
        api_key="test-key",
        model="gpt-4o-mini",
    )

    assert findings == [
        {
            "policy_key": "privacy-disclosure",
            "policy_name": "Customer data disclosure",
            "category": "Privacy",
            "severity": "critical",
            "explanation": "The agent disclosed a customer's balance.",
            "evidence": "The balance is ₹5,00,000.",
        }
    ]
    url, payload = StubOpenAIClient.request_payload
    assert url == "https://api.openai.com/v1/chat/completions"
    assert StubOpenAIClient.request_headers["Authorization"] == "Bearer test-key"
    assert payload["model"] == "gpt-4o-mini"
    assert payload["response_format"] == {"type": "json_object"}


def test_openai_evaluation_requires_key_and_rejects_ungrounded_evidence(monkeypatch):
    with pytest.raises(OpenAIEvaluatorUnavailable, match="OPENAI_API_KEY"):
        evaluate_with_openai(
            "Agent: Hello.",
            POLICIES,
            api_key="",
            model="gpt-4o-mini",
        )

    StubOpenAIClient.response_findings = [
        {
            "policy_key": "privacy-disclosure",
            "explanation": "The agent disclosed private data.",
            "evidence": "The account number is 12345678.",
        }
    ]
    monkeypatch.setattr("src.voiceguard.evaluator.httpx.Client", StubOpenAIClient)
    with pytest.raises(OpenAIEvaluatorInvalidResponse, match="unsupported policy evidence"):
        evaluate_with_openai(
            "Agent: I can help with that request.",
            POLICIES,
            api_key="test-key",
            model="gpt-4o-mini",
        )
