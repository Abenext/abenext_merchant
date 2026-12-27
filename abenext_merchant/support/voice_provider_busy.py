"""Read-only Twilio call checks, independent of browser presence expiry.

Twilio call-list data can be eventually consistent. Keep local reservations and
durable queue claims as well. Never interpret a failed lookup as an idle agent.
"""
from abenext_merchant.support.voice_conference import sid


def provider_busy(client, account_sid, endpoint, exclude_sid=None, include_pending=False):
    """Return True if another active leg exists or the provider state is unknown."""
    try:
        if exclude_sid is not None:
            sid(exclude_sid, "CA")
        statuses = ("in-progress", "ringing", "queued") if include_pending else ("in-progress",)
        for status in statuses:
            for field in ("from_", "to"):
                # One ignored leg and one competing leg are sufficient.
                calls = client.calls.list(status=status, limit=2, **{field: endpoint})
                for call in calls:
                    if call.account_sid != account_sid or getattr(call, field) != endpoint:
                        return True
                    sid(call.sid, "CA")
                    if call.sid != exclude_sid:
                        return True
        return False
    except Exception:
        # Network errors, malformed results and SDK failures must not permit a call.
        return True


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
