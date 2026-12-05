"""Audio validation and speaker-labelled transcription client."""

from __future__ import annotations

from pathlib import Path

import httpx

MAX_AUDIO_BYTES = 25 * 1024 * 1024
SUPPORTED_AUDIO_EXTENSIONS = {
    ".flac",
    ".m4a",
    ".mp3",
    ".mp4",
    ".mpeg",
    ".mpga",
    ".ogg",
    ".wav",
    ".webm",
}
AUDIO_CONTENT_TYPES = {
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".mp4": "audio/mp4",
    ".mpeg": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
}


class AudioInputError(ValueError):
    """The uploaded audio cannot be transcribed."""


class AudioFileTooLarge(AudioInputError):
    """The uploaded audio exceeds the service limit."""


class UnsupportedAudioFile(AudioInputError):
    """The uploaded audio uses an unsupported format."""


class TranscriptionUnavailable(RuntimeError):
    """The configured transcription service could not complete a request."""


class TranscriptionInvalidResponse(RuntimeError):
    """The transcription service returned an unusable transcript."""


def transcribe_with_openai(
    audio_bytes: bytes,
    filename: str,
    *,
    api_key: str,
    model: str,
) -> dict:
    if not audio_bytes:
        raise AudioInputError("The uploaded audio file is empty.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise AudioFileTooLarge("Audio files must be 25 MB or smaller.")
    safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    extension = Path(safe_filename).suffix.casefold()
    if extension not in SUPPORTED_AUDIO_EXTENSIONS:
        raise UnsupportedAudioFile(
            "Use an audio file in WAV, MP3, M4A, MP4, MPEG, MPGA, OGG, FLAC, or WebM format."
        )
    if not api_key.strip():
        raise TranscriptionUnavailable(
            "OPENAI_API_KEY is not configured. No transcript was created."
        )
    if not model.strip():
        raise TranscriptionUnavailable(
            "VOICEGUARD_TRANSCRIPTION_MODEL cannot be blank."
        )

    try:
        with httpx.Client(timeout=180.0) as client:
            response = client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key.strip()}"},
                data={
                    "model": model,
                    "response_format": "diarized_json",
                    "chunking_strategy": "auto",
                },
                files={
                    "file": (
                        safe_filename,
                        audio_bytes,
                        AUDIO_CONTENT_TYPES[extension],
                    )
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.TimeoutException as exc:
        raise TranscriptionUnavailable(
            "OpenAI audio transcription timed out. No transcript was created."
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise TranscriptionUnavailable(
            f"OpenAI transcription returned HTTP {exc.response.status_code}. "
            "Check the API key, model access, billing, and network."
        ) from exc
    except httpx.HTTPError as exc:
        raise TranscriptionUnavailable(
            "Could not reach the OpenAI transcription API. Check the network connection."
        ) from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise TranscriptionInvalidResponse(
            "OpenAI returned an invalid transcription response."
        ) from exc

    raw_segments = payload.get("segments") if isinstance(payload, dict) else None
    if not isinstance(raw_segments, list):
        raise TranscriptionInvalidResponse(
            "OpenAI did not return speaker-labelled transcript segments."
        )

    segments = []
    speakers = []
    for item in raw_segments:
        if not isinstance(item, dict):
            raise TranscriptionInvalidResponse(
                "OpenAI returned a malformed transcript segment."
            )
        speaker = item.get("speaker")
        text = item.get("text")
        start = item.get("start")
        end = item.get("end")
        if (
            not isinstance(speaker, str)
            or not speaker.strip()
            or not isinstance(text, str)
            or not text.strip()
            or not isinstance(start, (int, float))
            or isinstance(start, bool)
            or not isinstance(end, (int, float))
            or isinstance(end, bool)
            or start < 0
            or end < start
        ):
            raise TranscriptionInvalidResponse(
                "OpenAI returned an incomplete speaker-labelled transcript segment."
            )
        speaker = speaker.strip()
        segments.append(
            {
                "speaker": speaker,
                "text": text.strip(),
                "start": float(start),
                "end": float(end),
            }
        )
        if speaker not in speakers:
            speakers.append(speaker)

    if not segments or len(speakers) < 2:
        raise TranscriptionInvalidResponse(
            "VoiceGuard needs at least two identified speakers to label customer and agent turns."
        )
    return {"segments": segments, "speakers": speakers}
