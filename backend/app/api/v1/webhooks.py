"""Delivery-status webhooks from the email provider.

Resend signs webhooks with Svix: HMAC-SHA256 over "{svix-id}.{svix-timestamp}.{raw body}" using the base64 secret
after the "whsec_" prefix; the "svix-signature" header holds space-separated "v1,<base64>" values. Requests with a
bad signature or a timestamp more than 5 minutes off are rejected, so status updates cannot be forged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import get_db, utcnow
from app.models import EmailDelivery

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
log = logging.getLogger("zenith.mail")

EVENT_STATUS = {
    "email.delivered": "delivered",
    "email.bounced": "bounced",
    "email.complained": "complained",
    "email.delivery_delayed": "delayed",
    "email.failed": "failed",
}
# A later, more final status is never overwritten by an earlier one arriving out of order.
RANK = {"accepted": 0, "delayed": 1, "delivered": 2, "failed": 3, "bounced": 3, "complained": 4}


def verify_svix(secret: str, msg_id: str, timestamp: str, body: bytes, signatures: str) -> bool:
    try:
        if abs(time.time() - int(timestamp)) > 300:
            return False
        key = base64.b64decode(secret.removeprefix("whsec_"))
    except (ValueError, TypeError):
        return False
    expected = base64.b64encode(hmac.new(key, f"{msg_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()).decode()
    for sig in signatures.split():
        version, _, value = sig.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return True
    return False


@router.post("/resend")
async def resend_webhook(request: Request, db: Session = Depends(get_db)):
    if not settings.resend_webhook_secret:
        return JSONResponse({"detail": "Webhook secret not configured"}, status_code=503)
    body = await request.body()
    h = request.headers
    if not verify_svix(settings.resend_webhook_secret, h.get("svix-id", ""), h.get("svix-timestamp", ""), body, h.get("svix-signature", "")):
        log.warning("email.webhook rejected: bad signature")
        return JSONResponse({"detail": "Invalid signature"}, status_code=401)
    event = json.loads(body or b"{}")
    status = EVENT_STATUS.get(event.get("type", ""))
    mid = (event.get("data") or {}).get("email_id")
    if not status or not mid:
        return {"ok": True, "ignored": True}
    row = db.scalar(select(EmailDelivery).where(EmailDelivery.provider_message_id == mid))
    if not row:
        return {"ok": True, "unknown_message": True}
    if RANK.get(status, 0) >= RANK.get(row.status, 0):
        row.status = status
        if status in {"bounced", "failed", "complained"}:
            bounce = (event.get("data") or {}).get("bounce") or {}
            row.error_code = status
            row.error_message = (bounce.get("message") or bounce.get("subType") or status)[:500]
        row.updated_at = utcnow()
        db.commit()
    log.info("email.%s message_id=%s purpose=%s", status, mid, row.purpose)
    return {"ok": True}
