"""Private, short-lived, one-use synthesis for opted-in dashboard replies."""
import asyncio
import hmac
import os
import re
import secrets
import time

import httpx
from fastapi import HTTPException

from alfred.agent.command_audit import sanitize

ENDPOINT = 'https://api.fish.audio/v1/tts'
TERMINAL = frozenset(('complete', 'partial', 'failed', 'cancelled', 'interrupted'))
MAX_TEXT = 2400
MAX_AUDIO = 3 * 1024 * 1024


def config():
    return (os.environ.get('FISH_AUDIO_API_KEY', '').strip(),
            os.environ.get('FISH_AUDIO_VOICE_ID', '').strip())


def configured():
    key, voice = config()
    return bool(key and re.fullmatch(r'[A-Za-z0-9_-]{1,100}', voice))


class Tickets:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.items = {}

    def issue(self, run_id):
        now = self.clock()
        self.items = {r: row for r, row in self.items.items() if row[1] > now}
        if len(self.items) >= 32:
            self.items.pop(next(iter(self.items)))
        ticket = secrets.token_urlsafe(32)
        self.items[run_id] = (ticket, now + 1800)
        return ticket

    def valid(self, run_id, ticket):
        row = self.items.get(run_id)
        return bool(row and row[1] > self.clock() and hmac.compare_digest(row[0], ticket))

    def take(self, run_id, ticket):
        if not self.valid(run_id, ticket):
            return False
        del self.items[run_id]
        return True


def spoken_text(answer, private_values):
    clean = re.sub(r'```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)', ' Code is on screen. ', sanitize(answer, private_values))
    clean = re.sub(r'\[([^\]]+)\]\(https?://[^\s)]+\)', r'\1', clean)
    clean = re.sub(r'https?://\S+', 'link on screen', clean)
    clean = re.sub(r'[*_`]', '', clean)
    clean = re.sub(r'[\[\]#>|]', ' ', clean)
    cleaned = ' '.join(clean.split())
    suffix = ' The rest of the answer is on screen.'
    if len(cleaned) > MAX_TEXT:
        cleaned = cleaned[:MAX_TEXT-len(suffix)].rstrip() + suffix
    return cleaned


async def synthesize(text, *, transport=None):
    key, voice = config()
    if not configured():
        raise HTTPException(503, 'Fish Audio is not configured.')
    try:
        async with asyncio.timeout(25):
            async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False, transport=transport) as client:
                async with client.stream(
                    'POST', ENDPOINT,
                    headers={'Authorization': f'Bearer {key}', 'model': 's2.1-pro-free'},
                    json={'text': text, 'reference_id': voice, 'format': 'mp3'},
                ) as response:
                    if response.status_code != 200:
                        raise HTTPException(502, 'Fish Audio could not read this reply.')
                    chunks = bytearray()
                    async for chunk in response.aiter_bytes():
                        chunks.extend(chunk)
                        if len(chunks) > MAX_AUDIO:
                            raise HTTPException(502, 'Fish Audio returned unexpected audio.')
                    if not (chunks.startswith(b'ID3') or (len(chunks) >= 2 and chunks[0] == 255 and chunks[1] & 224 == 224)):
                        raise HTTPException(502, 'Fish Audio returned unexpected audio.')
                    return bytes(chunks)
    except (httpx.HTTPError, TimeoutError):
        raise HTTPException(502, 'Fish Audio could not read this reply.') from None
