# LanShare

A light, self-hosted file, note and link sharing server for your local network. Share from a phone,
tablet or another computer on the same Wi-Fi without sending anything to a third party.

## Features

- Drag-and-drop and paste-to-upload files, with thumbnails and previews
- Chunked, resumable uploads for large files
- Notes with code highlighting and server-rendered Markdown (sanitized with bleach)
- Public, private or recipient-selected sharing
- Guest share links with optional password and expiry
- Folders, tags, ZIP downloads and download counters
- Pins, reactions and comments on shared items
- Built-in chat, shared clipboard and "seen" badges
- Storage quotas, admin panel, activity log and user management
- Invite-code registration with admin approval
- QR code for the LAN address and optional mDNS (`http://lanshare.local:5000`)
- Lightweight UI: one DaisyUI theme, no CDN dependencies, no client-side Markdown parser

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Open the address printed in the terminal from another device on the same network. The first account
you register becomes the admin; later accounts need the invite code and admin approval.

Set `LANSHARE_INVITE_CODE` before the first run to choose the initial invite code:

```bash
LANSHARE_INVITE_CODE=my-code python run.py
```

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `PORT` | `5000` | HTTP port |
| `LAN_URL` | auto-detected | Public URL shown in the UI |
| `LANSHARE_INVITE_CODE` | random | Initial registration invite code |
| `DEFAULT_QUOTA_MB` | `0` | Default per-user quota in MB (`0` = unlimited) |
| `MAX_UPLOAD_MB` | `4096` | Maximum request size |
| `MAX_ZIP_BYTES` | `524288000` | Maximum size of a generated ZIP |
| `CHUNK_SIZE` | `5242880` | Resumable upload chunk size in bytes |
| `MDNS` | `1` | Set to `0` to disable mDNS discovery |
| `SESSION_COOKIE_SECURE` | `0` | Set to `1` when serving over HTTPS |
| `DB` | `lanshare.db` | SQLite database path |
| `UPLOADS` | `uploads/` | Uploaded files directory |
| `SECRET_KEY` | auto-generated | Flask secret key |
| `KEY_FILE` | `.secret_key` | Where an auto-generated key is stored |

## Project structure

```text
lanshare/
  __init__.py          app factory, schema compatibility, CLI
  config.py            defaults and environment overrides
  extensions.py        SQLAlchemy and SocketIO instances
  models.py            database models
  permissions.py       visibility, quotas and activity helpers
  security.py          CSRF, login throttling and auth decorators
  blueprints/
    auth.py            login, registration and approval flow
    pages.py           server-rendered pages and downloads
    api.py             JSON API used by the dashboard
    admin.py           admin-only user and settings endpoints
    shares.py          public guest share links
    sockets.py         SocketIO chat and live updates
  services/
    storage.py         uploads, thumbnails, ZIPs and cleanup
    expiry.py          expiry sweeper
    link_preview.py    SSRF-safe Open Graph metadata
    markdown.py        server-side Markdown rendering
    realtime.py        broadcast helpers
    discovery.py       optional mDNS registration
  templates/           Jinja templates
  static/              CSS, JS and vendored assets
tests/                 pytest suite
run.py                 development server
wsgi.py                WSGI entry point
```

## Development

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
node --check lanshare/static/app.js
```

Rebuild the CSS after changing templates or Tailwind classes:

```bash
npm install
npm run build:css
```

## Production

Use a single process with threads because SocketIO runs in threading mode:

```bash
gunicorn -w 1 --threads 100 -b 0.0.0.0:5000 wsgi:app
```

For HTTPS, terminate TLS at a reverse proxy and set `SESSION_COOKIE_SECURE=1`. The PWA/service
worker is intentionally not enabled yet because it requires HTTPS on the LAN.

## Notes

- Files live in `uploads/`, the SQLite database in `lanshare.db` (both git-ignored).
- The app creates and upgrades its schema on startup, including the legacy database layout.
- This is designed for trusted home and office networks. Do not expose it directly to the internet.
