# PiOps — DevFest ADK demo

PiOps is an isolated, Piko-inspired local assistant, migrated from the FastAPI/SQLite app in `pi-command-center`. Its coordinator and two restricted research workers run through **Google ADK Python 2.13.0** (`LlmAgent`, `Runner`, `InMemorySessionService`, native function-call events). The Google Gemini connector is used; this project does not provide an OpenAI/LiteLLM connector.

## Run locally

Requires Python 3.11+. Use a fresh environment; do not reuse Piko's environment or settings.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8766
```

Open http://localhost:8766. On first startup PiOps creates its own `data/login-token`; read that local file to sign in. Add a **Google Gemini API key** in Settings. Keys are local runtime configuration and must never enter Git. Model availability and billing depend on your Google account; the menu offers `gemini-2.5-flash` and `gemini-2.5-pro`. The local Gemini setup has been live-tested; this does not verify every model or integration.

This is a loopback-only personal demo. Cookies are HttpOnly and SameSite=Strict, with Secure enabled for HTTPS and disabled for local HTTP. Host and Origin checks admit localhost/127.0.0.1 (plus the test client host) and the exact explicitly configured HTTPS origin, and mutations require `X-PiOps-Agent: 1`. Do not expose this HTTP server publicly. The Pi deployment uses a loopback listener behind private Tailscale HTTPS. The SSH tunnel remains available; no public Funnel is enabled.

## Execution and safeguards

- Ordinary shell commands require approval by default. A configured ordinary-command automatic policy does not bypass fresh sudo approval. Approvals are one-shot, expire, and are bound to active tasks.
- Shell operations are serialized, time/output bounded, and audited in SQLite before process launch. Stop cancels pending approval, workers, and the running process group. Earlier changes are not undone.
- Workers have only the fixed read-only health tool and an explicit unavailable-web-search response. They cannot execute arbitrary shell commands or delegate again. The coordinator remains responsible for changes.
- ADK tool arguments exclude application context and reject unknown fields. Multiple model tool calls use a per-invocation lock. Worker invocations remain independently concurrent.
- SQLite retains chats, command audits, and worker/task outcomes. Restart interrupts unfinished work without replay. Each invocation gets a fresh in-memory ADK session seeded from sanitized persisted history; ADK function calls/responses retain their native shape.
- Existing history evidence validation and fail-closed compaction remain. Requests over 12,000 history bytes are summarized with Gemini, with a 64,000-byte source ceiling and 6,000-byte validated summary ceiling. Every ADK model turn has a conservative 196,608-byte assembled request cap and 8,192 output-token cap; these are application budgets, not exact provider token measurements. Coordinator/worker model-call limits are 20/10.
- The default working directory is this project's `workspace/`. The fixed health command is portable (`uname`, `uptime`, `df`); no Pi services are assumed. Arbitrary approved shell commands run with the current user's permissions, not in an OS sandbox.

## Isolation

`KIKO_AGENT_DATA` optionally overrides this project's `data/`; all other environment options use the `KIKO_` namespace. WhatsApp credential lookup uses `KIKO_CREDENTIALS_DIRECTORY` and Kiko-specific credential names. PiOps ignores Piko's `PI_*` and `CREDENTIALS_DIRECTORY` configuration. Its session cookie is `kiko_session`. Google clients receive their API key explicitly; no global Google key is set. Telemetry export is disabled in the app process.

The repository excludes virtual environments, runtime data, settings, login tokens, credentials, logs and tests. The original Piko checkout remains unchanged. Tests and verification artifacts were preserved in a separate recovery archive before removal from the deliverable.

## Deliberate gaps

- **Voice is unsupported**: live WebRTC, transcription, TTS and approval readback return HTTP 501. The UI disables microphone startup and automatic speech. No audio is captured or sent. Text approval remains available.
- **Public web search is unsupported**: the tool returns an explicit unavailable response. It does not claim fresh research or contact a provider.
- **Token streaming is not implemented**: ADK runs non-streaming model calls. The dashboard polls persisted activity and renders the final answer. This is not a live token stream.
- **WhatsApp/FlareSend is disabled by default**. Adapter, media ledger, origin-bound approval and status logic are retained and tested offline. Provider contracts, credentials, webhook routing and actual sends are unverified. No receiver deployment is included.
- Live voice, WhatsApp sends and Tailscale device integration remain unverified. Memory/uptime metrics show unavailable values on systems without Linux `/proc`.
- The `openai` package remains only for backward-compatible error classification in inherited history diagnostics/tests; no OpenAI client or Agents SDK executes PiOps tasks. Google API errors are also classified without exposing provider messages.

## Pi deployment

The supplied `deploy/kiko.service` runs as `blackie` from `/home/blackie/kiko-adk`, listens only on **127.0.0.1:8780**, and keeps private data in `/home/blackie/kiko-data`. WhatsApp is disabled. Existing Piko services and Tailscale routes are untouched.

Primary private URL: **https://blackiepie.tail3daf79.ts.net:9444**. Your device must be connected to the tailnet and permitted by its existing access rules. PiOps still requires its separate login token.

The approved Tailscale Serve route proxies only port 9444 to 127.0.0.1:8780. `deploy/10-tailnet.conf` sets `KIKO_HTTPS_ORIGIN` to that exact origin; install it as `/etc/systemd/system/kiko.service.d/10-tailnet.conf`. HTTPS cookies are Secure, and the tailnet hostname is rejected over plain HTTP. Existing 443 and 9443 routes remain unchanged; no ACL or Funnel changes are needed.

Optional SSH access: from your computer, keep this tunnel running:

```sh
ssh -N -L 127.0.0.1:8767:127.0.0.1:8780 blackiepie
```

Then open **http://localhost:8767**. The separate login token is `/home/blackie/kiko-data/login-token` on the Pi; retrieve it privately over SSH. Configure Gemini in Settings if the Pi has no key. The service uses `KIKO_BROWSER_PORT=8767`, which restricts accepted browser origins to localhost/127.0.0.1 on that tunnel port. This is separate from local development on 8766.

Service operations (Pi):

```sh
sudo systemctl status kiko
sudo systemctl restart kiko
sudo journalctl -u kiko
```

Dependencies stay in the deployment's own `.venv`. Do not reuse Piko's environment or configuration. The optional webhook receiver is not deployed. No firewall, SSH configuration, ACL, Funnel or Piko credential changes are made. Only the approved additional Tailscale Serve route is configured.

## Verification history and recovery

Before release, the real ADK 2.13.0 runtime passed 215 Python tests, 7 offline browser check groups, 17 voice-control state-machine checks, and 2 fail-closed webhook checks. Those tests are intentionally absent from this repository at the owner's request. They and their evidence remain recoverable in the sibling `kiko-recovery-2026-11-15` folder on the development computer. They must be restored separately to rerun the full regression suite.

`requirements.lock` pins the exact dependencies. Python 3.13 is tested; an initial Python 3.15 attempt could not build a local watchdog dependency. The ADK package requires Python >=3.11. This is a personal administration tool, not an OS sandbox.

## Connect Gmail (read-only)

PiOps can search and read your mailbox from Settings → Connect or browse Gmail.
If you explicitly click **Summarize** or **Draft reply**, it sends only the selected
email's bounded plain-text excerpt and headers to your configured Google Gemini
model. Avoid using a free Gemini project for sensitive email because Google
may use free-tier content to improve its products. The output stays in the Gmail
panel so you can review and copy it. PiOps
does not send, create Gmail drafts, modify mailbox state, download attachments,
or give the chat agent, WhatsApp, or voice workflow access to the inbox.

1. Use a dedicated Google Cloud project. Enable Gmail API and configure the
   OAuth consent screen. For an External app in Testing, add your account as a
   test user. Create a **Desktop app** OAuth client and download the client JSON.
   See [Google's Python quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python).
2. On your laptop, from this checkout, install the locked dependencies and run
   the one-time sign-in. The callback listens only on the laptop's loopback
   interface; do not expose it to the network.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.lock
   .venv/bin/python connect_gmail.py /path/to/client_secret.json "$HOME/gmail-auth.json"
   ```

3. Sign in to the intended Gmail account and grant read-only access. Transfer the
   resulting file to the Pi using a private channel such as SCP, then place it
   at `$KIKO_AGENT_DATA/gmail-auth.json` (by default `data/gmail-auth.json` for a
   local checkout, or `/home/blackie/kiko-data/gmail-auth.json` with the supplied
   service). It must be owned by the account running PiOps and have mode `600`.
   Replace the previous file atomically when reconnecting. Never commit or
   share the OAuth client JSON or grant file. Keep the app account and its
   dashboard private: anybody with access to the authenticated dashboard can
   browse the connected mailbox.
4. Open **Settings → Connect or browse Gmail → Check connection**, confirm the
   account, then search e.g. `is:unread subject:credits`. Without Gemini configured,
   search and reading still work.
5. **Disconnect here** removes the stored grant from PiOps. To revoke it at
   Google as well, remove the dedicated OAuth app from
   [Google Account connections](https://myaccount.google.com/connections).
   External OAuth apps in Testing receive refresh tokens that expire after seven
   days; repeat the one-time setup and replace the expired grant when needed.

## Voice: speak to PiOps and hear new answers

- **Read new replies aloud** reads each new dashboard reply automatically, never
  old messages. It starts on when an appropriate local browser voice is
  available. Uncheck it to mute. Your browser may require a tap on the page or
  permission to play sound.
- On the Pi set **FISH_AUDIO_API_KEY** in the service's private environment,
  never in Git or the browser. Set **FISH_AUDIO_VOICE_ID** to a Fish Audio voice
  you have permission to use (for example, an original bright cartoon-style
  voice). With both configured, turn on **Use Fish Audio** once. Subsequent
  dashboard replies are sent to Fish Audio automatically for playback.
- With a Fish Audio key configured, open PiOps over HTTPS or localhost and use
  **Ask by voice**, then **Stop & send**. This sends the recording to Fish Audio
  for transcription and the resulting text automatically to normal PiOps chat.
  The recording is not stored by PiOps; the transcript is kept just like typed
  chat. **Cancel** discards the current recording. The microphone turns off
  after each turn, when the tab is hidden, or after 25 seconds. There is no
  always-listening mode. Command approval settings apply as they do to typed chat.

[Fish Audio speech to text](https://docs.fish.audio/api-reference/endpoint/openapi-v1/speech-to-text)
· [Fish Audio text to speech](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech).
