# Alfred — DevFest ADK demo

Alfred (formerly Kiko) is an isolated, Piko-inspired local assistant, migrated from the FastAPI/SQLite app in `pi-command-center`. Its coordinator and two restricted research workers run through **Google ADK Python 2.13.0** (`LlmAgent`, `Runner`, `InMemorySessionService`, native function-call events). The Google Gemini connector is used; this project does not provide an OpenAI/LiteLLM connector.

## Repository layout

```text
app.py                         FastAPI entry point (unchanged)
alfred/
  agent/                       ADK runtime, task state, context, command audit
  voice/                       Gemini Live, Fish Audio, readback, Pi voice checks
  integrations/
    gmail/                     Read-only Gmail and OAuth setup
    whatsapp/                  WhatsApp adapter, media, task summaries
static/                        Dashboard, scripts, styles, fonts and icons
deploy/                        Pi service definitions and configuration examples
public_receiver/               Standalone webhook receiver
docs/                          Architecture and deployment notes
connect_gmail.py               Backward-compatible Gmail setup command
```

See [the application layout](docs/architecture.md) for ownership and deployment notes.

## Run locally

Requires Python 3.11+. Use a fresh environment; do not reuse Piko's environment or settings.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8766
```

Open http://localhost:8766. On first startup Alfred creates its own `data/login-token`; read that local file to sign in. Add a **Google Gemini API key** in Settings. Keys are local runtime configuration and must never enter Git. Model availability and billing depend on your Google account; the default task model is `gemini-3.5-flash-lite`. Legacy Gemini 2.5 models are retained in the picker for existing setups. Gemini Live and the Gemini speech readback use separate model settings.

This is a loopback-only personal demo. Cookies are HttpOnly and SameSite=Strict, with Secure enabled for HTTPS and disabled for local HTTP. Host and Origin checks admit localhost/127.0.0.1 (plus the test client host) and the exact explicitly configured HTTPS origin, and mutations require `X-Kiko-Agent: 1`. Do not expose this HTTP server publicly. The Pi deployment uses a loopback listener behind private Tailscale HTTPS. The SSH tunnel remains available; no public Funnel is enabled.

## Execution and safeguards

- Ordinary shell commands require approval by default. A configured ordinary-command automatic policy does not bypass fresh sudo approval. Approvals are one-shot, expire, and are bound to active tasks.
- Shell operations are serialized, time/output bounded, and audited in SQLite before process launch. Stop cancels pending approval, workers, and the running process group. Earlier changes are not undone.
- Workers have only the fixed read-only health tool and an explicit unavailable-web-search response. They cannot execute arbitrary shell commands or delegate again. The coordinator remains responsible for changes.
- ADK tool arguments exclude application context and reject unknown fields. Multiple model tool calls use a per-invocation lock. Worker invocations remain independently concurrent.
- SQLite retains chats, command audits, and worker/task outcomes. Restart interrupts unfinished work without replay. Each invocation gets a fresh in-memory ADK session seeded from sanitized persisted history; ADK function calls/responses retain their native shape.
- Existing history evidence validation and fail-closed compaction remain. Requests over 12,000 history bytes are summarized with Gemini, with a 64,000-byte source ceiling and 6,000-byte validated summary ceiling. Every ADK model turn has a conservative 196,608-byte assembled request cap and 8,192 output-token cap; these are application budgets, not exact provider token measurements. Coordinator/worker model-call limits are 20/10.
- The default working directory is this project's `workspace/`. The fixed system overview uses `uname`, `uptime`, and `df`. The separate service-status tool reads only the two known Pi service states and reports missing units without attempting recovery. Arbitrary approved shell commands run with the current user's permissions, not in an OS sandbox.

## Isolation

`KIKO_AGENT_DATA` optionally overrides this project's `data/`; all other environment options use the `KIKO_` namespace. WhatsApp credential lookup uses `KIKO_CREDENTIALS_DIRECTORY` and Kiko-specific credential names. Alfred ignores Piko's `PI_*` and `CREDENTIALS_DIRECTORY` configuration. Its session cookie is `kiko_session`. Google clients receive their API key explicitly; no global Google key is set. Telemetry export is disabled in the app process.

The repository excludes virtual environments, runtime data, settings, login tokens, credentials, logs and tests. The original Piko checkout remains unchanged. Tests and verification artifacts were preserved in a separate recovery archive before removal from the deliverable.

## Voice

- **Gemini Live** uses `gemini-3.8-live` with Puck for spoken English conversation. Tap **Start voice** to activate the microphone. Fixed local voice checks cover uptime, disk space and USB devices.
- **Read typed replies aloud** is optional and uses an installed English browser voice, or Fish Audio with separate opt-in.
- **Fish Audio** is an optional turn-based mode. It sends captured turns to Fish for transcription and speaks replies in the configured Fish voice. Configure it locally before enabling it.
- Say **“Alfred, start a task”** followed by a request to submit a task hands-free after the microphone is enabled. Alfred speaks the result while the voice session remains open. Voice-started shell commands require an on-screen decision; speech is never an approval.
- The old single-turn demo voice endpoints remain unsupported. The browser uses the newer Live and Fish routes instead.

## Connect Gmail (read-only)

Alfred can search and read your mailbox from Settings → Connect or browse Gmail.
If you explicitly click **Summarize** or **Draft reply**, it sends only the selected
email's bounded plain-text excerpt and headers to your configured Google Gemini
model. Avoid using a free Gemini project for sensitive email because Google
may use free-tier content to improve its products. The output stays in the Gmail
panel so you can review and copy it. Alfred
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
   service). It must be owned by the account running Alfred and have mode `600`.
   Replace the previous file atomically when reconnecting. Never commit or
   share the OAuth client JSON or grant file. Keep the app account and its
   dashboard private: anybody with access to the authenticated dashboard can
   browse the connected mailbox.
4. Open **Settings → Connect or browse Gmail → Check connection**, confirm the
   account, then search e.g. `is:unread subject:credits`. Without Gemini configured,
   search and reading still work.
5. **Disconnect here** removes the stored grant from Alfred. To revoke it at
   Google as well, remove the dedicated OAuth app from
   [Google Account connections](https://myaccount.google.com/connections).
   External OAuth apps in Testing receive refresh tokens that expire after seven
   days; repeat the one-time setup and replace the expired grant when needed.

## Deliberate gaps

- **Public web search is unsupported**: the tool returns an explicit unavailable response. It does not claim fresh research or contact a provider.
- **Token streaming is not implemented**: ADK runs non-streaming model calls. The dashboard polls persisted activity and renders the final answer. This is not a live token stream.
- **WhatsApp/FlareSend is disabled by default**. Adapter, media ledger, origin-bound approval and status logic are retained and tested offline. Provider contracts, credentials, webhook routing and actual sends are unverified. No receiver deployment is included.
- Gemini Live tooling and readback were tested with synthetic audio on the Pi. Physical microphone playback, the Fish provider connection, and actual WhatsApp sends need setup-specific verification. Memory/uptime metrics show unavailable values on systems without Linux `/proc`.
- The `openai` package remains only for backward-compatible error classification in inherited history diagnostics/tests; no OpenAI client or Agents SDK executes Alfred tasks. Google API errors are also classified without exposing provider messages.

## Pi deployment

The supplied `deploy/kiko.service` runs as `blackie` from `/home/blackie/kiko-adk`, listens only on **127.0.0.1:8780**, and keeps private data in `/home/blackie/kiko-data`. WhatsApp is disabled. Existing Piko services and Tailscale routes are untouched.

Primary private URL: **https://blackiepie.tail3daf79.ts.net:9444**. Your device must be connected to the tailnet and permitted by its existing access rules. Alfred still requires its separate login token.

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

### Fish Audio via a private .env

On the Pi, edit `~/kiko-data/.env` (or `$KIKO_AGENT_DATA/.env` on a different installation).
Set `FISH_AUDIO_API_KEY` and `FISH_AUDIO_VOICE_ID` from your Fish Audio account and run
`chmod 600 ~/kiko-data/.env`. Do not commit or share this file. The app reads
only these two values from it; a complete valid pair takes precedence over
the browser's Fish configuration. Changes apply to the next Fish request; no service
restart is needed when editing credentials. The Fish TTS voice ID is the
provider's `reference_id`.

### Read-only approval for one dashboard chat

On a text task's command approval card, **Approve & allow read-only checks** approves that specific command and grants one hour of pre-approval for fixed Pi diagnostics in the current signed-in chat. This covers exact uptime, CPU/OS identity, memory, disk, USB, and PiOps/Piko service activity checks. It does not cover arbitrary flags, user-supplied paths, chained commands, sudo, service changes, voice-started tasks, or WhatsApp. Turn it off with **Turn off read-only approval**. The grant is not saved across service restarts or sign-out.
