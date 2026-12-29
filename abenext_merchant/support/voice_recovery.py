"""Read-only provider confirmation for stale local call state."""
from abenext_merchant.support.voice_conference import sid, call_from

TERMINAL = frozenset(("completed", "busy", "failed", "no-answer", "canceled"))
ACTIVE = frozenset(("queued", "ringing", "in-progress"))


def leg_state(client, account, endpoint, call_sid):
    """Unknown is deliberately distinct from a verified terminal call."""
    try:
        call_sid = sid(call_sid, "CA")
        leg = client.calls(call_sid).fetch()
        if leg.sid != call_sid or leg.account_sid != account or endpoint not in (call_from(leg), leg.to):
            return "unknown"
        if leg.status in TERMINAL:
            return "ended"
        if leg.status in ACTIVE:
            return "active"
    except Exception:
        pass
    return "unknown"


def conference_ended(client, account, root, conference_sid):
    try:
        root = sid(root, "CA")
        conference_sid = sid(conference_sid, "CF")
        cf = client.conferences(conference_sid).fetch()
        return (cf.sid == conference_sid and cf.account_sid == account
                and cf.friendly_name == "aripay-" + root and cf.status == "completed")
    except Exception:
        return False
