# AgencyDesk

Multi-tenant client and project management platform built with **FastAPI**, **PostgreSQL (pgvector)**, **SQLAlchemy 2.0**, **Alembic**, and **React (Vite)**.

## Quick Start (< 10 Minutes)

### 1. Start PostgreSQL (`pgvector/pgvector:pg16`)

```bash
cp .env.example .env
docker compose up -d
```

### 2. Backend Setup & Migrations

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload
```

- API Health: `http://127.0.0.1:8000/health`
- Swagger UI: `http://127.0.0.1:8000/docs`

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

- App URL: `http://localhost:5173`

## Seeded Demo Accounts

All seeded accounts use password: `password123`

| Email | Agency | Role | Notes |
| --- | --- | --- | --- |
| `admin@alpha.com` | Alpha Studio (`alpha`) | `agency_admin` | Full access within Alpha |
| `member@alpha.com` | Alpha Studio (`alpha`) | `agency_member` | Assigned only to Acme project |
| `client@acme.com` | Alpha Studio (`alpha`) | `client_user` | Sees only Acme `client_visible` items |
| `multi@agencydesk.dev` | Alpha & Beta | `client_user` / `agency_member` | Demonstrates `FS-EC-3` |
| `admin@beta.com` | Beta Labs (`beta`) | `agency_admin` | Isolated second tenant |

## Verification Tests (`FS-EC-1` to `FS-EC-5` & `AI-EC-1` to `AI-EC-8`)

Run offline against the live PostgreSQL instance using `StubLLMProvider` (truncates tables cleanly before each test):

```bash
cd backend
source .venv/bin/activate
pytest -v
```

> Re-run `python -m app.seed` after `pytest` to restore demo data and indexed chunks for the UI and evals.

## AI Evals (`AI-3`)

Run the 22-question offline eval suite against the seeded database (writes `backend/evals/results.json` and `backend/evals/RESULTS.md`):

```bash
cd backend
source .venv/bin/activate
python -m app.seed
python -m app.evals.run_evals
```

## LLM Provider Configuration

- **Offline / Default (`LLM_PROVIDER=stub`):** Zero API keys required; all `pytest` tests and `run_evals` run deterministically offline.
- **Live LLM (`LLM_PROVIDER=groq` or `openai`):** Set `LLM_PROVIDER=groq`, `LLM_API_KEY=...`, and `LLM_MODEL=openai/gpt-oss-120b` (or your enabled model) in `.env` to use a live LLM in the UI.
