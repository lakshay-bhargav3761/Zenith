# Zenith

**Your Intelligent CAT Preparation Workspace.** Think Smarter. Prepare Better. Reach Your Zenith.

Zenith is a full-stack workspace for CAT 2027 preparation. It covers QA, DILR and VARC only, and
every topic maps to a version-controlled CAT taxonomy. Its parts:

- a public homepage;
- account flows: sign-up, email verification, onboarding, password reset, session management;
- eleven workspace tabs:

| Group | Tabs |
|---|---|
| Overview | Dashboard, My Daily Plan |
| Learning | My Resources, AI Practice Generator, Question Bank |
| Performance | My Weak Areas, Revision Planner, Analytics & Reports, Activity History |
| Personal | Settings, Profile |

## What is real, and what needs setup

| Area | Out of the box | Needs |
|---|---|---|
| QA practice and DI tables | Template generators compute each answer and re-check it with SymPy | — |
| VARC practice | Zenith's own library: 27 original passages with 135 questions, and 90 verbal ability questions in 5 types, each at 3 levels | — ([add more](docs/VARC_LIBRARY.md)) |
| Logical Reasoning sets, LLM-written QA, extra VARC material | Disabled, with a clear message in the UI | An Anthropic, OpenAI or Gemini key (see below) |
| Question Bank (previous-year papers) | **Archive of CAT 2015–2026**: every slot, with 170 checked papers linked at their publishers (none stored: no redistribution licence). See the [coverage report](docs/PYQ_COVERAGE.md). Zenith never generates or reconstructs PYQs. | Papers you have permission to store, imported and reviewed with the [PYQ import tool](docs/PYQ_ARCHIVE.md) |
| Text in uploaded resources | PDF, DOCX and TXT text extraction, chunking, topic mapping, vector search | — |
| Scanned or handwritten pages | Flagged "Needs review" | Optional OCR dependencies (`INSTALL_ML=1`) |
| Embeddings | Deterministic hashing embedder (`hashing-v1-384`) | Sentence Transformers (`INSTALL_ML=1`) for better retrieval |
| Weak-area detection | Transparent statistical baseline; flags a topic only after at least 4 attempts and 2 mistakes | — |
| Trained weakness models | **None trained yet.** The pipeline exists and needs real usage data. | See [ml/README.md](ml/README.md) |

The CAT 2027 exam date is an estimate (`CAT_EXAM_DATE`, start time `CAT_EXAM_TIME` in `APP_TIMEZONE`) and is labelled "estimated" in the UI until you set
`CAT_EXAM_DATE_IS_OFFICIAL=true`.

## Run it locally (no Docker)

Requirements: Python 3.11, Node 20+.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. With no services configured, the backend uses:

- SQLite (`backend/zenith_dev.db`);
- an in-process job pool instead of Celery;
- embedded Qdrant (`backend/qdrant_data`);
- local file storage (`backend/storage`);
- **emails printed to the API log**: look for `[dev-mail]` to find verification and reset links. The verify page says so
  plainly. To send real email, set `RESEND_API_KEY` (or SMTP) and `EMAIL_FROM`; see [docs/EMAIL.md](docs/EMAIL.md).

To use real Postgres, Redis, Qdrant and MinIO locally, run `docker compose -f docker-compose.dev.yml up -d` and set the matching variables from [.env.example](.env.example).

### Enabling AI generation

Locally, sign in once with Anthropic's CLI and tell Zenith to use that sign-in:

```powershell
ant auth login
```

Then set `LLM_USE_CLI_PROFILE=true` in `.env` and restart the API. On a server, set `ANTHROPIC_API_KEY` instead.

To use another provider, set `OPENAI_API_KEY` and `OPENAI_MODEL`, or `GEMINI_API_KEY` and `GEMINI_MODEL`. `LLM_PROVIDER=auto` takes the first one that
has a key; name one to force it. Keys are read by the backend only. If a provider fails, VARC sets are filled from the library.

Generation details:

- **Model (Anthropic):** `claude-opus-5-5` (`LLM_MODEL`) at effort `medium` (`LLM_EFFORT`).
- **Output:** JSON-schema constrained.
- **Fallback (Anthropic):** server-side refusal fallback is on, so a classifier false positive on a harmless study question is retried on a fallback model instead of failing.
- **Validation:** every generated question is checked for structure, verified with SymPy where possible, and deduplicated before you see it.
- **Privacy:** users can opt out of sending their uploaded content to the LLM (Settings → Privacy). Operators can turn it off globally with `LLM_SEND_USER_CONTENT=false`.

## Tests

```powershell
cd backend; .venv\Scripts\python -m pytest -q
```

```powershell
cd frontend; npm test; npm run typecheck
```

CI (`.github/workflows/ci.yml`):

- applies the migrations to Postgres and runs `alembic check`;
- runs both test suites, the typecheck and the production build;
- builds both Docker images.

## Production

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). In short: fill in `.env`, point DNS for `ZENITH_DOMAIN` and
`files.ZENITH_DOMAIN` at the host, then run `docker compose up -d --build`. Caddy obtains HTTPS certificates
automatically. Back up with `scripts/backup.sh` and restore with `scripts/restore.sh`.

## Documentation

- [Architecture](docs/ARCHITECTURE.md): components, data flow, the learning models, and design decisions.
- [HTTP API](docs/API.md): every endpoint, generated from the app. Interactive docs are at `/api/docs`.
- [Deployment, backup and recovery](docs/DEPLOYMENT.md)
- [CAT paper archive and import tool](docs/PYQ_ARCHIVE.md) · [coverage report](docs/PYQ_COVERAGE.md)
- [Previous-year paper format (JSON import)](docs/PYQ_FORMAT.md)
- [Email delivery and verification](docs/EMAIL.md): providers, DNS records, testing real delivery
- [ML training and evaluation](ml/README.md)

## Repository layout

```
backend/    FastAPI app (app/), Alembic migrations, tests, Dockerfile
frontend/   React + TypeScript + Vite SPA, nginx Dockerfile
ml/         Weakness-model training and evaluation scripts
deploy/     Caddyfile (HTTPS reverse proxy)
scripts/    backup.sh, restore.sh
docs/       Architecture, API, deployment, PYQ format
```
