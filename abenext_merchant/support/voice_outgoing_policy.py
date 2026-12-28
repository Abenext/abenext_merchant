"""Pure verification for independently created outbound customer legs."""
from abenext_merchant.support.voice_conference import sid, call_from

TERMINAL = {"completed", "busy", "failed", "no-answer", "canceled"}


def customer_matches(call, account, leg, number, destination):
    return (call.sid == sid(leg, "CA") and call.account_sid == account
            and call_from(call) == number and call.to == destination
            and call.direction == "outbound-api")


def agent_matches(call, account, root, endpoint):
    return (call.sid == sid(root, "CA") and call.account_sid == account
            and call_from(call) == endpoint)


def conference_matches(conference, account, root):
    return (conference.account_sid == account
            and conference.friendly_name == "aripay-" + sid(root, "CA"))


def consent_decision(digits):
    return digits == "1"
