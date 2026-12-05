import httpx
import pytest

from src.voiceguard.transcription import (
    AudioFileTooLarge,
    TranscriptionInvalidResponse,
    TranscriptionUnavailable,
    UnsupportedAudioFile,
    transcribe_with_openai,
)


class StubOpenAITranscriptionClient:
    response_payload = {}
    request_data = None

    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers, data, files):
        type(self).request_data = (url, headers, data, files)
        return httpx.Response(
            200,
            json=self.response_payload,
            request=httpx.Request("POST", url),
        )


def test_transcription_returns_speaker_segments_for_mixed_audio(monkeypatch):
    StubOpenAITranscriptionClient.response_payload = {
        "segments": [
            {"speaker": "speaker_0", "text": "Hello.", "start": 0.0, "end": 1.0},
            {"speaker": "speaker_1", "text": "Hi.", "start": 1.2, "end": 1.8},
        ]
    }
    monkeypatch.setattr(
        "src.voiceguard.transcription.httpx.Client",
        StubOpenAITranscriptionClient,
    )

    result = transcribe_with_openai(
        b"audio bytes",
        "call.webm",
        api_key="test-key",
        model="gpt-4o-transcribe-diarize",
    )

    assert result["speakers"] == ["speaker_0", "speaker_1"]
    assert result["segments"][1]["text"] == "Hi."
    url, headers, data, files = StubOpenAITranscriptionClient.request_data
    assert url == "https://api.openai.com/v1/audio/transcriptions"
    assert headers["Authorization"] == "Bearer test-key"
    assert data == {
        "model": "gpt-4o-transcribe-diarize",
        "response_format": "diarized_json",
        "chunking_strategy": "auto",
    }
    assert files["file"][0] == "call.webm"


def test_transcription_rejects_missing_credentials_bad_files_and_unlabelled_audio(
    monkeypatch,
):
    with pytest.raises(TranscriptionUnavailable, match="OPENAI_API_KEY"):
        transcribe_with_openai(
            b"audio",
            "call.wav",
            api_key="",
            model="gpt-4o-transcribe-diarize",
        )

    with pytest.raises(UnsupportedAudioFile):
        transcribe_with_openai(
            b"audio",
            "call.exe",
            api_key="test-key",
            model="gpt-4o-transcribe-diarize",
        )

    with pytest.raises(AudioFileTooLarge):
        transcribe_with_openai(
            b"x" * (25 * 1024 * 1024 + 1),
            "call.wav",
            api_key="test-key",
            model="gpt-4o-transcribe-diarize",
        )

    StubOpenAITranscriptionClient.response_payload = {"segments": []}

    class NoSpeakerClient(StubOpenAITranscriptionClient):
        pass

    monkeypatch.setattr("src.voiceguard.transcription.httpx.Client", NoSpeakerClient)
    with pytest.raises(TranscriptionInvalidResponse, match="at least two identified speakers"):
        transcribe_with_openai(
            b"audio",
            "call.wav",
            api_key="test-key",
            model="gpt-4o-transcribe-diarize",
        )
