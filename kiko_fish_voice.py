"""Bounded Fish Audio requests for Kiko's opt-in voice mode.

Only the configured, fixed Fish endpoint receives audio or spoken text. No
provider responses, credentials, or media are logged or written to disk here.
"""
import asyncio
import json
import re

import httpx

FISH_AUDIO_LIMIT = 2 * 1024 * 1024
FISH_TEXT_LIMIT = 2400
_ASR_RESPONSE_LIMIT = 64 * 1024
_BASE_URL = "https://api.fish.audio"
_TIMEOUT = 28
_AUDIO_EXTENSIONS = {
    "audio/aac": "aac",
    "audio/flac": "flac",
    "audio/mp4": "m4a",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/webm": "webm",
    "video/mp4": "mp4",
    "video/webm": "webm",
}


class FishVoiceError(Exception):
    """A user-safe failure; never include an upstream body or request in it."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def _raise_status(status: int, *, asr: bool) -> None:
    if 200 <= status < 300:
        return
    if status in (401, 403):
        raise FishVoiceError(503, "Fish Audio rejected the configured key or its permissions.")
    if status == 402:
        raise FishVoiceError(503, "Fish Audio has insufficient credits.")
    if status == 429:
        raise FishVoiceError(429, "Fish Audio is busy. Try again shortly.")
    if status in (400, 413, 415, 422) and asr:
        raise FishVoiceError(422, "Fish Audio could not read this recording. Try a short, clear recording.")
    if status in (400, 404, 422) and not asr:
        raise FishVoiceError(502, "Fish Audio could not use the configured voice.")
    raise FishVoiceError(502, "Fish Audio did not complete the request.")


async def _request(path: str, api_key: str, model: str, limit: int, **data) -> bytes:
    if not isinstance(api_key, str) or not re.fullmatch(r"[!-~]{1,512}", api_key.strip()):
        raise FishVoiceError(503, "Configure a Fish Audio API key before using Fish voice.")

    async def transfer():
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5), follow_redirects=False) as client:
            async with client.stream(
                "POST",
                _BASE_URL + path,
                headers={"Authorization": "Bearer " + api_key.strip(), "model": model},
                **data,
            ) as response:
                _raise_status(response.status_code, asr=path == "/v1/asr")
                result = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=32768):
                    if len(result) + len(chunk) > limit:
                        raise FishVoiceError(502, "Fish Audio returned a response that was too large.")
                    result.extend(chunk)
                return bytes(result)

    try:
        return await asyncio.wait_for(transfer(), _TIMEOUT)
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise FishVoiceError(504, "Fish Audio took too long to respond.") from None
    except httpx.HTTPError:
        raise FishVoiceError(502, "Kiko could not connect to Fish Audio.") from None


async def fish_transcribe(audio: bytes, mime: str, api_key: str) -> str:
    """Transcribe a short browser recording from memory using Fish Audio ASR."""
    format_ = mime.split(";", 1)[0].strip().lower()
    extension = _AUDIO_EXTENSIONS.get(format_)
    if not extension:
        raise FishVoiceError(415, "Unsupported recording format.")
    if not audio:
        raise FishVoiceError(400, "The recording was empty.")
    if len(audio) > FISH_AUDIO_LIMIT:
        raise FishVoiceError(413, "The recording was too large. Try a shorter turn.")
    body = await _request(
        "/v1/asr", api_key, "transcribe-1-pro", _ASR_RESPONSE_LIMIT,
        files={"audio": (f"turn.{extension}", audio, format_)},
        data={"ignore_timestamps": "true", "diarize": "false", "tag_audio_events": "false"},
    )
    try:
        result = json.loads(body)
    except (ValueError, UnicodeError):
        raise FishVoiceError(502, "Fish Audio did not return a valid transcript.") from None
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise FishVoiceError(502, "Fish Audio did not return a valid transcript.")
    return " ".join(result["text"].split())[:4000]


async def fish_speak(text: str, api_key: str, voice_id: str) -> bytes:
    """Synthesize a short spoken reply with the explicitly selected Fish voice."""
    if not isinstance(voice_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", voice_id.strip()):
        raise FishVoiceError(503, "Configure a Fish Audio voice ID before using Fish voice.")
    # Hand the provider only literal speech, not multi-speaker routing tags.
    text = re.sub(r"<\|[^<>]{1,100}\|>", "", text).strip()[:FISH_TEXT_LIMIT]
    if not text:
        raise FishVoiceError(400, "There was no text to speak.")
    sound = await _request(
        "/v1/tts", api_key, "s2.1-pro-free", FISH_AUDIO_LIMIT,
        json={"text": text, "reference_id": voice_id.strip(), "format": "mp3", "latency": "balanced"},
    )
    if sound[:3] != b"ID3" and not (len(sound) > 3 and sound[0] == 0xff and sound[1] & 0xe0 == 0xe0):
        raise FishVoiceError(502, "Fish Audio did not return playable MP3 audio.")
    return sound
