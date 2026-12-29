"""Celery application and task dispatch.

With REDIS_URL set, tasks go to Celery workers (retries with exponential backoff).
Without it (local development), tasks run on a small in-process thread pool so the API
stays responsive. Tests call the task functions synchronously.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

log = logging.getLogger("zenith.worker")

celery_app = Celery("zenith", broker=settings.redis_url or "memory://", backend=settings.redis_url or None)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    beat_schedule={
        "nightly-analytics-snapshots": {"task": "zenith.snapshots", "schedule": crontab(hour=20, minute=30)},
        "nightly-weakness-refresh": {"task": "zenith.weakness_refresh", "schedule": crontab(hour=21, minute=0)},
        "daily-revision-reminders": {"task": "zenith.revision_reminders", "schedule": crontab(minute=0)},
    },
)

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="zenith-job")


# Permanent file problems are recorded and not raised, so only temporary errors (database, storage, network)
# reach autoretry. The time limits stop a stuck OCR model from holding a worker indefinitely.
@celery_app.task(name="zenith.process_resource", bind=True, max_retries=3, autoretry_for=(Exception,),
                 retry_backoff=30, retry_jitter=True, soft_time_limit=1800, time_limit=1900)
def process_resource_task(self, resource_id: str, version: int):
    from app.services.processing import process_resource

    process_resource(resource_id, version)


@celery_app.task(name="zenith.snapshots")
def snapshots_task():
    from app.services.analytics import snapshot_all

    snapshot_all()


@celery_app.task(name="zenith.weakness_refresh")
def weakness_refresh_task():
    from app.services.weakness import refresh_all

    refresh_all()


@celery_app.task(name="zenith.revision_reminders")
def revision_reminders_task():
    from app.services.revision import send_due_reminders

    send_due_reminders()


def enqueue_processing(resource_id: str, version: int) -> None:
    if settings.environment == "test":
        return  # tests invoke process_resource directly
    if settings.redis_url:
        process_resource_task.delay(resource_id, version)
    else:
        from app.services.processing import process_resource

        def run():
            import time

            for attempt in range(2):  # one retry for temporary errors, mirroring the Celery policy
                try:
                    process_resource(resource_id, version)
                    return
                except Exception:
                    log.exception("background processing failed (attempt %s)", attempt + 1)
                    if attempt == 0:
                        time.sleep(15)
                        from app.db import SessionLocal
                        from app.models import Resource

                        with SessionLocal() as db:  # requeue only if nothing newer was requested meanwhile
                            r = db.get(Resource, resource_id)
                            if not r or r.processing_version != version or r.status != "failed":
                                return
                            r.processing_version += 1
                            r.status, r.error, r.status_detail = "queued", None, None
                            db.commit()
                            version_next = r.processing_version
                        process_resource(resource_id, version_next)
                        return

        _pool.submit(run)


@celery_app.task(name="zenith.pyq_import", bind=True, max_retries=2, autoretry_for=(ConnectionError,), retry_backoff=60)
def pyq_import_task(self, job_id: str):
    from app.db import SessionLocal
    from app.services.pyq_archive import run_import

    with SessionLocal() as db:
        run_import(db, job_id)


def enqueue_pyq_import(job_id: str) -> None:
    if settings.environment == "test":
        return  # tests call run_import directly
    if settings.redis_url:
        pyq_import_task.delay(job_id)
        return

    def run():
        from app.db import SessionLocal
        from app.services.pyq_archive import run_import

        try:
            with SessionLocal() as db:
                run_import(db, job_id)
        except Exception:
            log.exception("PYQ import failed")

    _pool.submit(run)
