# Architecture

## Components

```
Browser ──HTTPS──► Caddy ─┬─ /api/*  ──► FastAPI (api)  ──┬── PostgreSQL   users, content, attempts, plans, audit log
                          │                               ├── Redis        Celery broker, rate-limit counters
                          │                               ├── Qdrant       resource chunk vectors (per-user filtered)
                          │                               ├── MinIO / S3   uploaded files (SSE), presigned downloads
                          │                               └── Anthropic, OpenAI or Gemini    optional LLM generation
                          ├─ /*      ──► nginx (web)      React SPA
                          └─ files.* ──► MinIO            presigned download links
                Celery worker  ── resource processing (extract → OCR → structure → embed → index)
                Celery beat    ── nightly analytics snapshots, weakness refresh, hourly revision reminders
```

Local development needs none of these services. The backend swaps in:

| Service | Local replacement |
|---|---|
| PostgreSQL | SQLite |
| Celery | an in-process thread pool |
| Qdrant server | embedded Qdrant |
| S3 / MinIO | local files with HMAC-signed URLs |
| SMTP | emails printed to the log |

Each replacement is chosen by configuration (`app/core/config.py`), never by code edits.

## Backend layout (`backend/app`)

| Path | Role |
|---|---|
| `api/v1/` | Routers: `auth`, `account`, `resources`, `practice`, `pyq`, `planning`, `insights`. Thin layers that validate input and call services. |
| `services/` | All domain logic. The main modules are `processing` (resource pipeline), `generation`, `templates`, `validation`, `performance` (attempts and BKT), `weakness`, `revision`, `planning`, `analytics`, `activity`, `storage`, `vectors`, `embeddings`, `ocr`, `llm`, `varc_text` (format and checks), `varc_bank` (storage and import), `varc_engine` (set building), `taxonomy`, `pyq_import`. |
| `models/` | SQLAlchemy 2.0 models. The schema is managed by Alembic (`backend/migrations`). |
| `data/taxonomy/cat_taxonomy_v1.json` | The CAT syllabus, version `2027.1`. The IIMs publish section structure only, so chapters and subtopics are an inferred classification, labelled as such. |
| `worker.py` | Celery app and task dispatch, with the in-process fallback. |
| `ml_features.py` | Feature code shared by inference and `ml/train_weakness.py`. |

## Key flows

### Resource upload and processing
1. **Upload:** `POST /resources/uploads` reserves quota and returns an upload id and chunk size. The client sends parts with `PUT …/parts/{n}`; each part is retried up to 3 times. The client keeps a file signature → upload id map in `localStorage`, so re-selecting the same file resumes where it stopped.
2. **Complete:** `POST …/complete` assembles the parts (an S3 multipart upload in production) and queues `zenith.process_resource`.
3. **Process:** the worker runs these stages, logging each one: `extracting` → `ocr_processing` (only for pages without a text layer, and only when OCR is installed) → `structuring` (headings, chapters, topic mapping) → `embedding` → `indexing`.
4. **Out-of-scope content:** sections with no syllabus match are stored as `outside scope` and are never used for practice.
5. **Reprocessing:** `reprocess` bumps a version number, so a stale job can never overwrite newer results.

### Practice generation
1. **Request:** `POST /practice/generate` takes a subject, chapter, topics, difficulty, count, mode (custom, adaptive or revision) and resources.
2. **Adaptive mode:** weights topics by weakness and BKT mastery.
3. **Grounding:** when resources are selected, the most relevant chunks are retrieved from Qdrant (filtered to the user) and passed to the LLM.
4. **Generation:** template generators handle QA and DI tables. VARC sets are built by `varc_engine` from a database of checked passages and questions ([VARC_LIBRARY.md](VARC_LIBRARY.md)). The LLM handles LR and grounded QA, and can add VARC questions; its output is constrained by a JSON schema.
5. **Validation:** every candidate goes through `validation.py`:
   - structure checks: option count, answer key in the options, TITA answers numeric;
   - SymPy re-checks of numeric answers where an expression is given;
   - near-duplicate detection against the user's recent questions.
   Questions that fail are dropped, never shown.
6. **Storage and replay:** each session stores its questions, generator name (`template:qa-v1`, `llm:claude-opus-5-5`) and validation report. Activity History reopens that exact stored session and never regenerates it.

### Learning models
- **Knowledge tracing:** Bayesian Knowledge Tracing per topic, with fixed priors (`P(L0)=0.2`, `P(T)=0.12`, `P(slip)=0.12`, `P(guess)=0.22`). The priors are not fitted to data.
- **Weak areas:** Beta-smoothed accuracy, combined with time taken, recent trend and repeated mistakes. A topic is flagged only with enough evidence: at least 4 attempts and at least 2 mistakes. Otherwise it shows "Not enough data". A single mistake never flags a topic.
- **Revision:** spaced repetition on a 1, 2, 4, 7, 15-day ladder, then growing.
  - A self-rating from 1 to 4 moves the topic down, keeps it, or moves it 1 or 2 rungs up the ladder.
  - Objective accuracy overrides an optimistic self-rating.
  - Topics with practice mistakes are added to the plan automatically.
- **Readiness:** a weighted composite:

  | Component | Weight |
  |---|---|
  | Syllabus coverage | 25% |
  | Mastery | 25% |
  | Accuracy | 20% |
  | Revision consistency | 15% |
  | Activity | 15% |

  The weights and components are shown to the user. It is explicitly **not** a percentile or score prediction.
- **Trained models:** logistic regression, random forest and XGBoost can be trained on real attempt data (`ml/`). They are activated only if they beat the baseline on held-out data. None has been trained yet.

### Days and time zones
Timestamps are stored as naive UTC. Calendar days use `APP_TIMEZONE` (default `Asia/Kolkata`) through `local_today()`, `local_date()` and `local_day_start_utc()` in `app/db.py`. This covers "today", streaks, daily plans, revision due dates and analytics buckets.

## Security
- **Sessions:**
  - The session cookie is opaque, HTTP-only and `SameSite=Lax`, and also `Secure` in production.
  - Sessions are stored hashed and can be revoked individually or all at once.
- **Passwords:** hashed with bcrypt. Password changes and resets revoke other sessions.
- **CSRF:** state-changing requests require the custom `X-Zenith-Client: web` header.
- **Rate limiting:** per IP, with a stricter limit on auth endpoints. Login, password and email changes and account deletion are audit-logged.
- **Files:**
  - Uploads are checked against the declared type and size and the per-user quota.
  - Storage keys are namespaced per user.
  - Downloads go only through short-lived signed URLs.
  - Objects are encrypted at rest (SSE-S3).
- **Framing:** the API sends `X-Frame-Options: DENY`, so previews open in a new tab instead of an iframe.
- **Ownership:** all queries are scoped by `user_id`. Another user's object IDs return 404.

## Frontend (`frontend/src`)
- **Stack:** React 18, TypeScript, Vite, Tailwind v4 (theme tokens as CSS variables in `index.css`), Radix primitives, TanStack Query, React Hook Form with Zod, Framer Motion, Recharts and KaTeX.
- **Routing:** `App.tsx` defines public routes plus the guarded workspace. `RequireApp` sends signed-out users to `/login?next=…` and routes unverified or un-onboarded users to the right step.
- **Theming:** dark (the default), light and system modes are stored in user preferences and applied as a class on `<html>`. Chart colours are read from CSS variables, so charts follow the theme.
- **Reduced motion:** respected both from the OS setting and from a user preference.
