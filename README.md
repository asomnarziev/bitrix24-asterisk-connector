# bitrix24-asterisk-connector

Bitrix24 telephony app for **FreePBX** and **Issabel** (both Asterisk-based).

```
Bitrix24 portal <-REST/OAuth-> cloud service (FastAPI) <-WebSocket (outbound)-> agent (on the PBX) <-AMI-> Asterisk
```

The PBX usually sits in the customer's private network, so AMI (port 5038) is never exposed.
The agent runs next to the PBX and dials **out** to the cloud service.

## Features

| Flow | How |
|---|---|
| Inbound call | AMI `DialBegin` -> `telephony.externalcall.register` (+ `show` for every ringing extension) |
| Outbound click-to-call | Bitrix24 `ONEXTERNALCALLSTART` -> agent -> AMI `Originate` |
| Call end | AMI `Hangup` -> `telephony.externalcall.finish` (duration, status code) |
| Recording | file from `/var/spool/asterisk/monitor` -> `telephony.externalcall.attachRecord` |
| Extension <-> user mapping | `POST /api/extensions` (admin only) |

## Layout

- `src/connector/common/protocol.py` agent <-> cloud messages
- `src/connector/agent/` AMI event tracker, recordings, WebSocket client
- `src/connector/cloud/` FastAPI app, Bitrix24 REST client, call service, SQLite store
- `deploy/` Dockerfile and compose for the cloud service

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[cloud,agent,dev]"
ruff check . && pytest
```

## Configuration

Cloud service (`CLOUD_*`, see `.env.example`): `PUBLIC_URL`, `BITRIX_CLIENT_ID`,
`BITRIX_CLIENT_SECRET`, `SECRET_KEY`, `DATABASE_PATH`.

Agent (`AGENT_*`): `AMI_USER`, `AMI_SECRET`, `CLOUD_WS_URL`, `MEMBER_ID`, `TOKEN`; optional
`ORIGINATE_CHANNEL` (`PJSIP/{ext}` on FreePBX 13+, `SIP/{ext}` on older FreePBX/Issabel),
`ORIGINATE_CONTEXT`, `RECORDINGS_DIR`.

AMI user: FreePBX in `/etc/asterisk/manager_custom.conf`, Issabel in `/etc/asterisk/manager.conf`;
`read = call,cdr,system` and `write = originate` is enough. Bind it to `127.0.0.1`.

## Status

Scaffold. Unit-tested: AMI event tracking, status mapping, register/finish flow, signed event URL.
**Not yet verified against a live Bitrix24 portal or PBX**; check these first:

- [ ] Install handler parameters and `event.bind` handler URL on a real portal
- [ ] Whether `ONEXTERNALCALLSTART` already carries a `CALL_ID` that must be reused in `register`
- [ ] Hide the call card of other ringing users after one answers (`telephony.externalcall.hide`)
- [ ] Originate channel/context on real FreePBX and Issabel installs
- [ ] PostgreSQL instead of SQLite for multi-instance deployment
- [ ] Marketplace submission: listing text, icons, EN/RU translations, privacy policy, support contact
