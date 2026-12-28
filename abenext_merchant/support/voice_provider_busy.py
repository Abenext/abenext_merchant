"""Read-only Twilio call checks, independent of browser presence expiry.

Twilio call-list data can be eventually consistent. Keep local reservations and
durable queue claims as well. Never interpret a failed lookup as an idle agent.
"""
from abenext_merchant.support.voice_conference import sid, call_from


def provider_busy_reason(client, account_sid, endpoint, exclude_sid=None, include_pending=False):
    """None means idle; any other result fails closed."""
    try:
        if exclude_sid is not None:
            sid(exclude_sid, "CA")
        statuses = ("in-progress", "ringing", "queued") if include_pending else ("in-progress",)
        for status in statuses:
            for field in ("from_", "to"):
                calls = client.calls.list(status=status, limit=2, **{field: endpoint})
                for call in calls:
                    source = call_from(call) if field == "from_" else call.to
                    if call.account_sid != account_sid or source != endpoint:
                        return "provider_call_identity_mismatch"
                    sid(call.sid, "CA")
                    if call.sid != exclude_sid:
                        return "another_provider_call_active"
        return None
    except Exception as exc:
        # Do not log credentials, request bodies, or provider exception text.
        code = getattr(exc, "code", None)
        if type(code) is int and 0 < code < 1000000:
            return "provider_lookup_error_" + str(code)
        return "provider_lookup_failed"


def provider_busy(client, account_sid, endpoint, exclude_sid=None, include_pending=False):
    return provider_busy_reason(client, account_sid, endpoint, exclude_sid, include_pending) is not None


def make_client(provider):
    from twilio.rest import Client
    from twilio.http.http_client import TwilioHttpClient
    return Client(provider["account_sid"], provider["auth_token"],
                  http_client=TwilioHttpClient(timeout=3))


def check(provider, endpoint, exclude_sid=None, include_pending=False, client=None):
    try:
        client = client if client is not None else make_client(provider)
        return provider_busy(client, provider["account_sid"], endpoint, exclude_sid, include_pending)
    except Exception:
        return True


def check_reason(provider, endpoint, exclude_sid=None, include_pending=False, client=None):
    try:
        client = client if client is not None else make_client(provider)
        return provider_busy_reason(client, provider["account_sid"], endpoint, exclude_sid, include_pending)
    except Exception:
        return "provider_lookup_failed"
