"""Create an Alfred read-only Gmail grant using Google's desktop loopback flow."""
import argparse
import base64
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import httpx

from alfred.integrations.gmail.inbox import READONLY, TOKEN_URL

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"


def authorize(client_id, client_secret):
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # OAuth codes must not enter terminal or HTTP logs.

        def do_GET(self):
            uri = urlsplit(self.path)
            params = parse_qs(uri.query)
            incoming_state = params.get("state", [""])[0]
            valid = (uri.path == "/callback" and hmac.compare_digest(incoming_state.encode(), state.encode()))
            if valid:
                result["code"] = params.get("code", [""])[0]
                result["denied"] = bool(params.get("error")) or not result["code"]
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Return to your terminal to finish setting up PiOps Gmail." if valid
                             else b"Invalid callback. Continue from the original Google sign-in tab.")

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_port}/callback"
        url = AUTH_URL + "?" + urlencode(dict(
            client_id=client_id, redirect_uri=redirect, response_type="code", scope=READONLY,
            access_type="offline", prompt="consent select_account", state=state,
            code_challenge=challenge, code_challenge_method="S256",
        ))
        print("Approve read-only Gmail access in your browser. If it does not open, visit:\n" + url, flush=True)
        webbrowser.open(url)
        deadline = time.monotonic() + 180
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result or result["denied"]:
        raise ValueError("Google sign-in was not completed.")
    try:
        with httpx.Client(timeout=15, trust_env=False) as client:
            response = client.post(TOKEN_URL, data=dict(
                grant_type="authorization_code", code=result["code"], redirect_uri=redirect,
                client_id=client_id, client_secret=client_secret, code_verifier=verifier,
            ))
        response.raise_for_status()
        grant = response.json()
        if grant.get("scope") != READONLY or not grant.get("refresh_token"):
            raise ValueError
    except (httpx.HTTPError, ValueError, AttributeError):
        raise ValueError("Google did not issue a read-only Gmail refresh token.") from None
    return dict(client_id=client_id, client_secret=client_secret,
                refresh_token=grant["refresh_token"], scope=READONLY)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client_json", type=Path, help="Downloaded Desktop OAuth client JSON")
    parser.add_argument("output", type=Path, help="New file for the grant; never put it in Git")
    args = parser.parse_args()
    try:
        installed = json.loads(args.client_json.read_text())["installed"]
        client_id, client_secret = installed["client_id"], installed["client_secret"]
        if not all(isinstance(value, str) and value for value in (client_id, client_secret)):
            raise ValueError
    except (OSError, KeyError, ValueError, TypeError):
        parser.exit(1, "Could not read a Desktop OAuth client JSON.\n")
    if os.path.lexists(args.output):
        parser.exit(1, "Output already exists. Choose a fresh private file.\n")
    try:
        grant = authorize(client_id, client_secret)
        with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(grant, stream)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    except OSError:
        parser.exit(1, "Could not finish the local sign-in or save the private grant file.\n")
    print("Grant saved with owner-only permissions. Install it as gmail-auth.json on the Pi.")


if __name__ == "__main__":
    main()
