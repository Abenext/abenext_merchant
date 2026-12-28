"""Device-scoped browser presence and server-serialized call reservations."""
import re
import time
import frappe
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_access import agent_access, identity
from abenext_merchant.support.voice_session import DOCTYPE
from abenext_merchant.support import voice_device_state as state_ops
from abenext_merchant.support.voice_provider_busy import check as provider_busy, check_reason


def key(user):
    return "aripay_voice_presence_v2:" + identity(user)


def lock(user):
    return frappe.cache().lock(key(user) + ":lock", timeout=60, blocking_timeout=3)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9-]{36}", value):
        frappe.throw("Invalid voice device or reservation")
    return value


def load(user, now):
    return state_ops.prune(frappe.cache().get_value(key(user), expires=True), now)


def save(user, state, now):
    deadlines = list(state["devices"].values())
    if state["owner"]:
        deadlines.append(state["owner"]["expires"])
    if deadlines:
        frappe.cache().set_value(key(user), state, expires_in_sec=max(1, int(max(deadlines)-now)+1))
    else:
        frappe.cache().delete_value(key(user))


def durable_counts(user):
    active = frappe.db.count(DOCTYPE, {"agent": user, "status": "active"}) if frappe.db.exists("DocType", DOCTYPE) else 0
    from abenext_merchant.support.voice_queue_state import DOCTYPE as QUEUE_DOCTYPE
    inviting = frappe.db.count(QUEUE_DOCTYPE, {"assigned_agent": user, "status": "Inviting"}) if frappe.db.exists("DocType", QUEUE_DOCTYPE) else 0
    return active, inviting


@frappe.whitelist(methods=["POST"])
def heartbeat(device_id, available="true", reservation=None):
    agent_access()
    device_id = identifier(device_id)
    if reservation:
        reservation = identifier(reservation)
    if available not in ("true", "false"):
        frappe.throw("Invalid presence")
    user = frappe.session.user
    opts = operational_settings()
    ttl = opts["presence_expiry_seconds"]
    with lock(user):
        now = time.time()
        state = state_ops.touch(load(user, now), device_id, available == "true",
                                reservation, now, ttl, max(90, ttl))
        save(user, state, now)
    owner = state["owner"]
    return {"expires_in": ttl, "heartbeat_seconds": opts["heartbeat_seconds"],
            "busy_elsewhere": bool(owner and owner["device"] != device_id),
            "reservation_valid": bool(owner and owner["device"] == device_id and owner["token"] == reservation)}


@frappe.whitelist(methods=["POST"])
def claim(device_id, reservation, direction):
    provider, _, agent, _ = agent_access()
    device_id, reservation = identifier(device_id), identifier(reservation)
    if direction not in ("incoming", "outgoing") or agent.get(direction) is not True:
        frappe.throw("Calling direction not authorized", frappe.PermissionError)
    user = frappe.session.user
    ttl = max(90, operational_settings()["presence_expiry_seconds"])
    with lock(user):
        now = time.time()
        state = load(user, now)
        active, inviting = durable_counts(user)
        # An incoming queue invitation must be answerable by its assigned agent.
        if not state["owner"]:
            reason = ("active_session" if active else
                      "queue_invitation" if inviting and direction == "outgoing" else
                      "device_not_registered" if device_id not in state["devices"] else None)
            # Ringing is expected for an incoming answer; active calls are not.
            if not reason:
                reason = check_reason(provider, "client:" + identity(user),
                                      include_pending=direction == "outgoing")
            if reason:
                frappe.logger("abenext_voice", allow_site=True).warning(
                    "Call reservation denied: %s; agent=%s; direction=%s",
                    reason, identity(user), direction)
                return {"granted": False, "reason": reason}
            now = time.time()
            state = load(user, now)
        state, granted = state_ops.reserve(state, device_id, reservation, direction, now, ttl)
        save(user, state, now)
    return {"granted": granted, "reason": None if granted else "another_device_reservation"}


@frappe.whitelist(methods=["POST"])
def release(device_id, reservation):
    agent_access()
    device_id, reservation = identifier(device_id), identifier(reservation)
    user = frappe.session.user
    with lock(user):
        now = time.time()
        save(user, state_ops.release(load(user, now), device_id, reservation, now), now)
    return {"released": True}


def outgoing_denial(provider, user, device_id, reservation, root):
    # Signed webhook authentication and agent authorization must precede this.
    from abenext_merchant.support.voice_conference import sid
    from abenext_merchant.support.voice_provider_busy import check_reason
    try:
        root = sid(root, "CA")
    except ValueError:
        return "invalid_call_sid"
    if not all(isinstance(v, str) and re.fullmatch(r"[a-f0-9-]{36}", v) for v in (device_id, reservation)):
        return "invalid_reservation_parameters"
    with lock(user):
        now = time.time()
        state, allowed = state_ops.bind_outgoing(load(user, now), device_id, reservation, root, now)
        if not allowed:
            return "reservation_missing_expired_or_mismatched"
        # Bind before checking provider state: a retry must use the same root.
        save(user, state, now)
        active, inviting = durable_counts(user)
        if active or inviting:
            return "active_session_or_queue_invitation"
        return check_reason(provider, "client:" + identity(user), exclude_sid=root, include_pending=True)


def authorize_outgoing(provider, user, device_id, reservation, root):
    return outgoing_denial(provider, user, device_id, reservation, root) is None


def snapshot(candidates, provider):
    online, counts = [], {}
    now = time.time()
    for user in candidates:
        state = load(user, now)
        if not state["devices"]:
            continue
        online.append(user)
        active, inviting = durable_counts(user)
        count = max(active, int(bool(state["owner"]))) + inviting
        if not count and provider_busy(provider, "client:" + identity(user), include_pending=True):
            count = 1
        counts[user] = count
    return online, counts


@frappe.whitelist(methods=["POST"])
def recover(device_id, reservation, agent_call_sid):
    """Only the reservation owner may reconcile their verified provider leg."""
    from abenext_merchant.support.voice_provider_busy import make_client
    from abenext_merchant.support.voice_recovery import leg_state
    from abenext_merchant.support.voice_conference import sid
    provider, _, _, _ = agent_access()
    device_id, reservation = identifier(device_id), identifier(reservation)
    try:
        leg = sid(agent_call_sid, "CA")
    except ValueError:
        return {"state": "unknown"}
    user = frappe.session.user
    with lock(user):
        now = time.time()
        state = load(user, now)
        owner = state["owner"]
        if owner and (owner["device"], owner["token"]) != (device_id, reservation):
            return {"state": "busy_elsewhere"}
        if owner and owner["direction"] == "outgoing" and owner["root"] != leg:
            return {"state": "unknown"}
        if not owner:
            # Expired lease: provider status is advisory only; never recreate it
            # from an arbitrary browser-supplied SID.
            return {"state": leg_state(make_client(provider), provider["account_sid"], "client:" + identity(user), leg)}
        result = leg_state(make_client(provider), provider["account_sid"], "client:" + identity(user), leg)
        if result == "ended" and owner["direction"] == "outgoing":
            now = time.time()
            save(user, state_ops.release(load(user, now), device_id, reservation, now), now)
        # Incoming SID is browser supplied, so do not release its lease here.
        return {"state": result}
