"""Read-only Gmail adapter. No credentials or mailbox content enter chat history."""
import base64
import binascii
import json
import os
import re
import stat
from pathlib import Path

import httpx

READONLY = "https://www.googleapis.com/auth/gmail.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_NAME = "gmail-auth.json"
MESSAGE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
MAX_TEXT = 6000


class GmailError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


def load_grant(path: Path) -> dict:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            props = os.fstat(stream.fileno())
            if (not stat.S_ISREG(props.st_mode) or props.st_uid != os.getuid()
                    or stat.S_IMODE(props.st_mode) != 0o600 or props.st_size > 16384):
                raise ValueError
            grant = json.loads(stream.read(16385))
        fields = ("client_id", "client_secret", "refresh_token")
        if (grant.get("scope") != READONLY or any(
                not isinstance(grant.get(k), str) or not 0 < len(grant[k]) < 4096 for k in fields)):
            raise ValueError
        return {k: grant[k] for k in fields}
    except FileNotFoundError:
        raise GmailError(409, "Gmail is not connected. Run the one-time setup first.") from None
    except (OSError, ValueError, AttributeError, UnicodeError):
        raise GmailError(409, "Gmail setup file is invalid. Repeat setup and make sure it is owned by the app user with mode 600.") from None


def clean(value, length):
    return value[:length].replace("\x00", "") if isinstance(value, str) else ""


def headers(payload):
    return {str(h.get("name")).lower(): h.get("value")
            for h in payload.get("headers", []) if isinstance(h, dict)}


def text_part(payload):
    """Use inline, non-attachment text/plain only. Never load HTML or attachments."""
    if not isinstance(payload, dict) or payload.get("filename"):
        return ""
    if str(headers(payload).get("content-disposition", "")).lower().split(";", 1)[0].strip() == "attachment":
        return ""
    if payload.get("mimeType") == "text/plain":
        data = (payload.get("body") or {}).get("data")
        if not isinstance(data, str):
            return ""
        data = data[:MAX_TEXT * 8]
        try:
            return clean(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace"), MAX_TEXT)
        except (ValueError, binascii.Error):
            return ""
    if str(payload.get("mimeType", "")).startswith("multipart/"):
        for part in payload.get("parts", [])[:30]:
            text = text_part(part)
            if text.strip():
                return text
    return ""


def message_record(message, detail=False):
    payload = message.get("payload") or {}
    h = headers(payload)
    snippet = clean(message.get("snippet"), 600)
    result = dict(
        id=message["id"], subject=clean(h.get("subject"), 300) or "(No subject)",
        sender=clean(h.get("from"), 300), date=clean(h.get("date"), 100), snippet=snippet,
    )
    if detail:
        body = text_part(payload)
        result.update(text=body or snippet, snippet_only=not bool(body))
    return result


class GmailInbox:
    def __init__(self, grant_path, transport=None):
        self.path, self.transport = grant_path, transport

    def client(self):
        return httpx.AsyncClient(timeout=12, transport=self.transport, trust_env=False)

    async def request(self, client, method, url, *, token=None, **kwargs):
        try:
            response = await client.request(
                method, url, headers={"Authorization": "Bearer " + token} if token else None, **kwargs)
            if url == TOKEN_URL and response.status_code in (400, 401, 403):
                raise GmailError(409, "Google rejected the Gmail connection. Repeat the one-time setup.")
            if response.status_code in (401, 403):
                raise GmailError(409, "Gmail access is unavailable. Check the Gmail API and repeat setup if needed.")
            if response.status_code == 404:
                raise GmailError(404, "That email is no longer available.")
            if response.status_code == 429:
                raise GmailError(429, "Gmail is rate-limiting requests. Try again shortly.")
            if response.status_code == 400:
                raise GmailError(400, "Gmail did not accept that search.")
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (httpx.HTTPError, ValueError):
            raise GmailError(502, "Could not reach Gmail. Try again shortly.") from None

    async def token(self, client):
        grant = load_grant(self.path)
        response = await self.request(client, "POST", TOKEN_URL, data={**grant, "grant_type": "refresh_token"})
        token = response.get("access_token")
        if (response.get("scope", READONLY) != READONLY or not isinstance(token, str)
                or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,8192}", token)):
            raise GmailError(409, "Google did not return a read-only Gmail token. Repeat setup.")
        return token

    async def profile(self):
        async with self.client() as client:
            token = await self.token(client)
            response = await self.request(client, "GET", API + "/profile", token=token)
        return clean(response.get("emailAddress"), 320)

    async def search(self, query):
        async with self.client() as client:
            token = await self.token(client)
            data = await self.request(client, "GET", API + "/messages", token=token,
                params={"q": query, "maxResults": 10, "includeSpamTrash": "false"})
            results = []
            # Sequential by design: avoid bursts on small self-hosted systems.
            for item in data.get("messages", [])[:10]:
                msg_id = item.get("id", "")
                try:
                    results.append(message_record(await self._message(client, token, msg_id, "metadata")))
                except GmailError as exc:
                    if exc.status != 404:
                        raise
        return results

    async def message(self, msg_id):
        self.check_id(msg_id)
        async with self.client() as client:
            token = await self.token(client)
            return message_record(await self._message(client, token, msg_id, "full"), detail=True)

    @staticmethod
    def check_id(msg_id):
        if not MESSAGE_ID.fullmatch(msg_id):
            raise GmailError(404, "That email is no longer available.")

    async def _message(self, client, token, msg_id, fmt):
        self.check_id(msg_id)
        params = [("format", fmt)]
        if fmt == "metadata":
            params += [("metadataHeaders", name) for name in ("From", "Subject", "Date")]
        return await self.request(client, "GET", API + "/messages/" + msg_id, token=token, params=params)
