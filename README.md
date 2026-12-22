# Codal SMS Hub

A single-container platform that monitors **Codal** (`codal.ir`) announcements for watched stock symbols, extracts verified key facts (assembly dates, dividends, capital increases, EPS), alerts executives immediately, queues shareholder SMS drafts for human approval, and optionally publishes updates to a Telegram channel.

- **Backend:** Python 3.11, FastAPI, SQLAlchemy, SQLite (or PostgreSQL), APScheduler
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS
- **Deployment:** Multi-stage Docker image serving `/api` and the built SPA on port `8000`

---

## Repository Layout

```text
codal-sms-hub/
├── backend/
│   ├── app/
│   │   ├── api/            # REST routers (auth, dashboard, codal, symbols, announcements, audiences, history, settings)
│   │   ├── services/       # Codal client, classifier, reader, extraction, dispatcher, jobs, scheduler, telegram, templates
│   │   │   └── sms/        # Gateways: farazsms, ippanel, kavenegar, smsir, melipayamak, sandbox
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py         # FastAPI app, security headers, CORS, static SPA serving
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── security.py
│   │   ├── seed.py
│   │   ├── serializers.py
│   │   └── settings_store.py
│   ├── tests/
│   │   └── fixtures/       # Local PDF fixtures referenced by tests (excluded from Docker image)
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── components/
│   │   ├── lib/
│   │   └── pages/
│   ├── index.html
│   ├── package.json
│   ├── postcss.config.js
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── liara.json
├── README.md
└── README-FA.md
```

---

## Architecture

1. **Collector & Extraction (`codal_client.py`, `pipeline.py`, `content_reader.py`, `extraction.py`)**
   - Fetches new letters per active symbol with throttling and retry/captcha handling.
   - Reads HTML tables/forms (`var datasource`), PDFs (dual-reading cross-check via `pdfplumber` + `pypdf`), and Excel attachments.
   - Never guesses figures: unverified or ambiguous values are blanked and flagged for manual review.
2. **Dispatch Queue & Workers (`dispatcher.py`, `jobs.py`)**
   - Two in-process background workers (`codal-sync` and `sms-send`) so syncing never blocks SMS delivery.
   - Per-recipient `MessageLog` rows committed around every gateway request with idempotency keys where supported.
   - Because workers and APScheduler run inside the FastAPI process, **run exactly 1 replica**.
3. **Single-Container Serving (`main.py`)**
   - Exposes `/api/*` (all protected by Bearer JWT except `/api/health` and `/api/auth/login`).
   - Serves the compiled React SPA from `FRONTEND_DIST` (`/app/frontend/dist`) with path-traversal protection and immutable caching under `/assets/*`.
   - Default **sandbox mode** is enabled until you explicitly configure a live SMS gateway in Settings.

---

## Environment Variables

Copy `.env.example` to `.env` for local usage, or configure them in **Liara Dashboard → Settings → Environment Variables**.

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `ADMIN_USERNAME` | Yes | `admin` | Admin login username |
| `ADMIN_PASSWORD` | Yes | *(random once)* | Strong password or bcrypt hash (`$2b$...`) |
| `JWT_SECRET_KEY` | Yes | *(generated)* | Random secret (`openssl rand -hex 32`) |
| `JWT_EXPIRE_HOURS` | No | `12` | JWT session lifetime in hours |
| `DATA_DIR` | No | `/app/data` | Persistent storage directory (mapped to Liara disk `data`) |
| `FRONTEND_DIST` | No | `/app/frontend/dist` | Path to built Vite static output |
| `DATABASE_URL` | No | `sqlite:////app/data/codal_sms.db` | SQLite path (computed from `DATA_DIR` if empty) or PostgreSQL URL |
| `SQLITE_JOURNAL_MODE` | No | `WAL` | Use `DELETE` only if your disk reports locking errors |
| `SMS_PROVIDER` | No | `farazsms` | `farazsms`, `ippanel`, `kavenegar`, `smsir`, `melipayamak` |
| `SMS_USERNAME` / `SMS_API_KEY` / `SMS_SENDER` | No | `""` | Seed SMS credentials on first boot only (UI overrides afterward) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | No | `""` | Optional Telegram channel settings |
| `TELEGRAM_API_BASE` / `TELEGRAM_PROXY` | No | `https://api.telegram.org` / `""` | Relay URL or HTTP/SOCKS proxy for Telegram |
| `CODAL_PROXY` / `CODAL_MIN_INTERVAL` | No | `""` / `1.5` | Optional proxy and request throttling for Codal |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | No | `""` | Optional OpenAI-compatible helper (disabled when empty) |
| `CORS_ORIGINS` | No | `""` | Comma-separated origins (no trailing slash) for split-origin setups |
| `VITE_API_BASE_URL` | No | `""` | Build-time API origin for standalone frontend builds |
| `ENABLE_DOCS` | No | `false` | Expose `/api/docs` when `true` |
| `LOG_LEVEL` | No | `INFO` | Python logging level |

---

## Run with Docker

```bash
cp .env.example .env
# Edit .env and set ADMIN_PASSWORD and JWT_SECRET_KEY

docker build -t codal-sms-hub .
docker run --rm --name codal-sms-hub \
  --env-file .env \
  -p 8000:8000 \
  -v "$(pwd)/data:/app/data" \
  codal-sms-hub
```

Open `http://localhost:8000`. Health endpoint: `http://localhost:8000/api/health`.

---

## Local Development (without Docker)

```bash
# Terminal 1: Backend
cd backend
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# Terminal 2: Frontend
cd frontend
npm install
npm run dev   # http://localhost:5173 (proxies /api -> 127.0.0.1:8000)
```

Run tests and checks:

```bash
cd backend && python -m pytest
cd frontend && npm run typecheck && npm run build
```

> Note: `backend/tests/test_clients.py` references binary PDF fixtures under `backend/tests/fixtures/decision_word.pdf` and `decision_browser.pdf`. Keep those files locally when running `pytest`. They are excluded from Docker builds via `.dockerignore`.

---

## Deploy on Liara (Docker)

### 1. Create the App & Persistent Disk
1. In the [Liara Console](https://console.liara.ir), create an app using the **Docker** platform in the **Iran** location (required for direct access to Codal and Iranian SMS panels).
2. Under **Disks**, create a disk named **`data`** (1 GB is sufficient). `liara.json` mounts it to `/app/data`.

### 2. Set Environment Variables
Under **Settings → Environment Variables**, add:
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `JWT_SECRET_KEY` (generated via `openssl rand -hex 32`)
- `DATA_DIR=/app/data` (matches `Dockerfile` and `liara.json`)
- `SQLITE_JOURNAL_MODE=WAL`

Do **not** store secrets inside `liara.json`.

### 3. Deploy via GitHub or Liara CLI

**Option A — Connect GitHub in Liara Dashboard**
1. Push this repository to GitHub (confirm `Dockerfile` and `liara.json` sit at the repository root).
2. In Liara Dashboard, open **GitHub** integration, authorize access to your repo, select the target branch (usually `main`), and click **Deploy**.

**Option B — GitHub Actions CI/CD**
Add `LIARA_API_TOKEN` in **GitHub Repo → Settings → Secrets and variables → Actions**, then create `.github/workflows/liara.yaml`:

```yaml
name: Deploy to Liara
on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "20"
      - env:
          LIARA_TOKEN: ${{ secrets.LIARA_API_TOKEN }}
        run: |
          npm install -g @liara/cli
          liara deploy --app YOUR_LIARA_APP_NAME --api-token="$LIARA_TOKEN" --no-app-logs
```

**Option C — Manual CLI Deploy**
```bash
npm install -g @liara/cli
liara login
liara deploy --app YOUR_LIARA_APP_NAME
```

`build.location` in `liara.json` defaults to `germany` for reliable `npm`/`pip` downloads during image builds while the app runs in Iran. If needed, change it to `"iran"`.

---

## Supported SMS Gateways

| Gateway | Required Credentials | Delivery Report |
| --- | --- | --- |
| Faraz SMS (`farazsms`) | API Key, Sender line | Yes |
| IPPanel (`ippanel`) | API Key, Sender line | Yes |
| Kavenegar (`kavenegar`) | API Key, Sender line | Yes |
| SMS.ir (`smsir`) | API Key, Sender line | Yes |
| MeliPayamak / Farapayamak (`melipayamak`) | Username, Password/API Key, Sender line | In panel |

For Persian documentation, see [`README-FA.md`](./README-FA.md).
