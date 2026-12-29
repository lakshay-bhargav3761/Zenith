# Deployment, backup and recovery

## 1. Host

You need a Linux host with Docker Engine 24 or later and the Compose plugin, plus ports 80 and 443 open.

Create two DNS A/AAAA records pointing at the host:

- `ZENITH_DOMAIN` (e.g. `zenith.example.com`): the app;
- `files.ZENITH_DOMAIN`: presigned file downloads served by MinIO.

## 2. Configure

```sh
cp .env.example .env
```

Fill in at least:

| Variable | Notes |
|---|---|
| `ZENITH_DOMAIN` | Public hostname |
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"`. The API refuses to start in production without it. |
| `POSTGRES_PASSWORD` | |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | |
| `MINIO_KMS_SECRET_KEY` | `zenith:$(openssl rand -base64 32)`. Encrypts stored files. **Back it up separately: without it, stored files cannot be decrypted.** |
| `RESEND_API_KEY` or `SMTP_*`, and `EMAIL_FROM` | Required for verification and password-reset emails. See [EMAIL.md](EMAIL.md) for the provider and DNS setup. |
| `ANTHROPIC_API_KEY` | Optional. Enables LR generation, LLM-written QA and extra VARC questions. VARC works without it. |
| `OPENAI_API_KEY` + `OPENAI_MODEL`, `GEMINI_API_KEY` + `GEMINI_MODEL` | Optional alternatives. `LLM_PROVIDER` (`auto`, `anthropic`, `openai`, `gemini`, `none`) picks one. |
| `CAT_EXAM_DATE`, `CAT_EXAM_DATE_IS_OFFICIAL` | Update when the CAT 2027 notification is published |

Set `INSTALL_ML=1` to build the worker with PaddleOCR, TrOCR and Sentence Transformers. The image is several GB; without them, scanned pages are flagged for review and a hashing embedder is used.

## 3. Start

```sh
docker compose up -d --build
docker compose ps
curl https://$ZENITH_DOMAIN/api/health/ready
```

What happens on start:

- The `api` container runs `alembic upgrade head` before it serves traffic.
- `minio-init` creates the private bucket.
- Caddy obtains and renews certificates automatically.

`/api/health/ready` returns 503 with per-service details if Postgres, Qdrant or Redis is unreachable.

## 4. Import previous-year papers (optional)

Only import papers you have the right to redistribute. The format is in [PYQ_FORMAT.md](PYQ_FORMAT.md).

```sh
docker compose cp cat2024.json api:/tmp/cat2024.json
docker compose exec api python -m app.services.pyq_import /tmp/cat2024.json
```

## 5. Upgrades

```sh
git pull
docker compose up -d --build   # migrations run automatically on api start
```

Back up first (below). Migrations are forward-only. To roll back, restore the backup taken before the upgrade.

## Backups

`scripts/backup.sh [dir]` writes a timestamped folder containing:

- `postgres.dump`: `pg_dump -Fc` of the whole database (accounts, attempts, plans, sessions, audit log);
- `objects/`: a mirror of the MinIO bucket (uploaded resources and avatars);
- `qdrant-snapshot.txt`: the name of a Qdrant snapshot taken inside the Qdrant volume.

Vectors can always be rebuilt from the stored files, so the database and objects are what matter.

It keeps `KEEP_DAYS` days of backups (default 14). Schedule it nightly and copy the folder off the host:

```cron
30 21 * * * cd /opt/zenith && scripts/backup.sh /var/backups/zenith && rclone sync /var/backups/zenith remote:zenith-backups
```

Test a restore at least once on a spare host. A backup that has never been restored is not yet a backup.

## Recovery

```sh
scripts/restore.sh /var/backups/zenith/20270101T213000Z
```

The script:

1. asks you to type `RESTORE`;
2. stops `api`, `worker` and `beat`;
3. restores Postgres with `pg_restore --clean`;
4. mirrors the objects back;
5. restarts the services.

If the Qdrant volume was lost, open each affected resource and choose **Reprocess** to re-index it. Practice from resources keeps working without vectors, but loses retrieval grounding until then.

| Scenario | Action |
|---|---|
| API or worker crash | Restarted by Docker (`restart: unless-stopped`). A processing job interrupted mid-way is retried by Celery (acks-late, exponential backoff, 3 retries) and then marked failed with a log entry. The user can press Reprocess. |
| Redis lost | No user data is lost. Queued jobs are lost, so use Reprocess on resources stuck in a processing state. Rate-limit counters reset. |
| Host lost | Provision a new host, restore `.env` (including `MINIO_KMS_SECRET_KEY`), run `docker compose up -d`, then `scripts/restore.sh` the latest off-host backup. |

## Operations

- **Logs:** `docker compose logs -f api worker`. Each request is logged with method, path and status. Processing stages are logged per resource and also shown in the UI under *Processing log*.
- **Scheduled jobs (beat, UTC):**
  - analytics snapshots at 20:30;
  - weakness refresh at 21:00;
  - revision reminders hourly.
- **Scaling:** raise `WEB_CONCURRENCY` (uvicorn workers) and `WORKER_CONCURRENCY`. The `api` and `worker` containers share the `appdata` volume, which buffers upload parts, so add replicas only on a shared volume.
