"""Short, explicitly recorded dashboard microphone input, via Fish Audio ASR."""

import asyncio

import httpx
from fastapi import HTTPException, Request

import alfred.voice.legacy_fish as fish_voice
ASR_URL = "https://api.fish.audio/v1/asr"
MAX_AUDIO = 1024 * 1024
FORMATS = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg"}


def valid_audio(kind, audio):
    if kind == "audio/webm":
        return audio.startswith(b"\x1a\x45\xdf\xa3")
    if kind == "audio/mp4":
        return len(audio) > 8 and audio[4:8] == b"ftyp"
    return kind == "audio/ogg" and audio.startswith(b"OggS")


async def transcribe(key, kind, audio, *, transport=None):
    if kind not in FORMATS or not valid_audio(kind, audio):
        raise HTTPException(415, "That recording format is not supported.")
    try:
        async with asyncio.timeout(32), httpx.AsyncClient(timeout=25, transport=transport, trust_env=False) as client:
            response = await client.post(ASR_URL,
                headers={"Authorization": "Bearer " + key, "model": "transcribe-1-pro"},
                data={"ignore_timestamps": "true", "tag_audio_events": "false", "diarize": "false"},
                files={"audio": ("recording." + FORMATS[kind], audio, kind)})
        if response.status_code == 429:
            raise HTTPException(429, "Fish Audio is rate-limiting microphone requests.")
        response.raise_for_status()
        text = response.json().get("text")
    except (httpx.HTTPError, TimeoutError, ValueError, AttributeError):
        raise HTTPException(502, "Fish Audio could not transcribe this recording.") from None
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(422, "No speech was detected. Try again.")
    return text.strip()[:8000]


def register_microphone(app, redact):
    @app.post("/api/microphone/transcribe")
    async def microphone_transcribe(request: Request):
        key = fish_voice.config()[0]
        if not key:
            raise HTTPException(409, "Fish Audio is not configured on the Pi.")
        kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if kind not in FORMATS:
            raise HTTPException(415, "That recording format is not supported.")
        audio = bytearray()
        async for chunk in request.stream():
            if len(audio) + len(chunk) > MAX_AUDIO:
                raise HTTPException(413, "Keep recordings under 25 seconds and try again.")
            audio.extend(chunk)
        transcript = redact(await transcribe(key, kind, bytes(audio)))
        return {"text": transcript}
