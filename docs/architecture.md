# Alfred repository guide

| Area | Where to start |
| --- | --- |
| HTTP routes, settings, sessions and approval orchestration | [app.py](../app.py) |
| ADK model/tool bindings, history budget and task tracking | [alfred/agent](../alfred/agent/) |
| Command audit and redaction | [alfred/agent/command_audit.py](../alfred/agent/command_audit.py) |
| Gemini Live, Fish Audio and voice readback | [alfred/voice](../alfred/voice/) |
| Gmail provider and local OAuth setup | [alfred/integrations/gmail](../alfred/integrations/gmail/) |
| WhatsApp and its media handling | [alfred/integrations/whatsapp](../alfred/integrations/whatsapp/) |
| Dashboard assets | [static](../static/) |
| Pi service configuration | [deploy](../deploy/) |
| Separately deployed webhook receiver | [public_receiver](../public_receiver/) |

## Entrypoints and persistent data

- Run the dashboard from the repository root with `python -m uvicorn app:app`.
  The existing Pi service still starts `app:app`. The API and static asset URLs
  are unchanged.
- The Gmail setup command remains `python connect_gmail.py CLIENT_JSON OUTPUT`.
  Its implementation lives in the Gmail integration.
- Deploy the complete `alfred/` package alongside `app.py` and `static/`.
  A rollback must restore those together. Replacing only `app.py` on a version
  that predates the package layout will not work.
- Runtime data, sessions, settings, tokens, and the optional Fish `.env` stay
  outside the deployed source checkout on the Pi. No migration is needed for
  this source-only reorganization.
- The webhook receiver is separate from the Pi dashboard and is not deployed
  by a dashboard update.

Start with the [README](../README.md) for local setup, access, and configuration.
