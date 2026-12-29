"""Provider identity checks for transfer operations; no Frappe dependency."""
from abenext_merchant.support.voice_conference import sid

TERMINAL = {"completed", "failed", "busy", "no-answer", "canceled"}


def target_state(client, account, conference, target, endpoint):
    target = sid(target, "CA")
    conference = sid(conference, "CF")
    leg = client.calls(target).fetch()
    if leg.sid != target or leg.account_sid != account or leg.to != endpoint:
        raise ValueError("Transfer leg mismatch")
    if leg.status in TERMINAL:
        return "ended"
    if leg.status != "in-progress":
        return "pending"
    member = client.conferences(conference).participants(target).fetch()
    if member.call_sid != target or member.conference_sid != conference:
        raise ValueError("Transfer participant mismatch")
    return "joined" if member.status == "connected" else "pending"


def recording_blocks_transfer(recordings, account):
    # Unknown provider states must not expose a newly invited agent to recording.
    return any(rec.account_sid != account or rec.status not in
               {"completed", "absent", "failed", "stopped"} for rec in recordings)
