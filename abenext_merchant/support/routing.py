"""Pure routing and notification planning; no database or network writes."""
import hashlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Merchant:
    name: str
    mid: str
    contact: str


def contact_key(channel, value):
    value = str(value or "").strip()
    if channel == "Email":
        value = value.lower()
        return value if re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value) else ""
    if channel == "WhatsApp":
        # Accept only international numbers. Never guess a country code.
        value = re.sub(r"[ ()-]", "", value)
        value = value.removeprefix("+")
        return value if re.fullmatch(r"[1-9][0-9]{7,14}", value) else ""
    raise ValueError("Unsupported channel")


def event_key(*parts):
    # Length prefixes prevent delimiter collisions.
    data = "".join(f"{len(str(p))}:{p}" for p in parts)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def plan_intake(channel, sender, source_id, merchants, *, authenticated=False,
                enabled=False, assignee=None, request_type="Issue", subject="", body=""):
    if channel not in {"Email", "WhatsApp"}:
        raise ValueError("Unsupported channel")
    if not enabled:
        return {"action": "disabled"}
    if not authenticated or not source_id:
        return {"action": "manual_review", "reason": "unverified_source"}
    key = contact_key(channel, sender)
    if not key:
        return {"action": "manual_review", "reason": "invalid_contact"}
    matches = [m for m in merchants if contact_key(channel, m.contact) == key]
    if len(matches) != 1 or not matches[0].name or not matches[0].mid:
        return {"action": "manual_review", "reason": "merchant_match"}
    if not assignee:
        return {"action": "manual_review", "reason": "missing_assignee"}
    if request_type not in {"Issue", "Talk to Support"}:
        return {"action": "manual_review", "reason": "invalid_request_type"}
    body = str(body or "").strip()
    if request_type == "Issue" and not body:
        return {"action": "collect_issue"}
    merchant = matches[0]
    return {"action": "create_task", "idempotency_key": event_key(channel, source_id),
            "task": {"task_name": (str(subject or "").strip() or
                                  ("Support callback" if request_type == "Talk to Support" else "Merchant support request"))[:140],
                     "description": body[:8000], "master_data": merchant.name,
                     "mid_number": merchant.mid, "assigned_to": assignee,
                     "status": "Open", "priority": "Medium", "progress": 0,
                     "support_channel": channel, "support_request_type": request_type,
                     "recurrence": "None"}}


def plan_update(channel, task_id, old_status, new_status, *, enabled=False,
                consented=False, contact_verified=False, source_verified=False):
    if channel not in {"Email", "WhatsApp"} or not task_id:
        return None
    if not all((enabled, consented, contact_verified, source_verified)):
        return None
    if old_status == new_status:
        return None
    event = { (None, "Open"): "request_received",
              ("Open", "In Progress"): "work_started",
              ("Open", "Completed"): "completed_rating",
              ("In Progress", "Completed"): "completed_rating" }.get((old_status, new_status))
    if not event:
        return None
    return {"event": event, "channel": channel, "task_id": task_id,
            "idempotency_key": event_key(channel, task_id, event)}


def plan_rating(value, *, completed=False, sender_verified=False,
                thread_verified=False, already_rated=False, enabled=False):
    if not all((completed, sender_verified, thread_verified, enabled)) or already_rated:
        return None
    value = str(value or "").strip()
    return int(value) if value in {"1", "2", "3", "4", "5"} else None
