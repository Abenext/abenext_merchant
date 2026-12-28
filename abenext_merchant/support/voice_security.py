from abenext_merchant.support.voice_conference import call_from
"""Pure fail-closed checks shared by voice authorization and consent."""
from urllib.parse import urlsplit


def valid_base(value):
    if not isinstance(value,str) or any(c.isspace() or ord(c)<32 for c in value):
        return False
    try:
        p=urlsplit(value)
        return (p.scheme=="https" and bool(p.hostname) and not p.username
                and not p.password and not p.query and not p.fragment
                and p.path in ("","/") and "?" not in value and "#" not in value
                and "\\" not in value and p.port in (None,443))
    except ValueError:
        return False


def consent_evidence(prior,leg,granted):
    """Replayed callbacks cannot upgrade a refusal or change the consent leg."""
    return {"leg":leg,"granted":granted is True and (
        not prior or (prior.get("leg")==leg and prior.get("granted") is True))}


def owner_matches(current,expected):
    return bool(current and all(current.get(k)==expected.get(k) for k in
        ("agent","agent_call_sid","customer_call_sid","conference_sid","business_number","root_call_sid"))
        and current.get("status")=="active")


def agent_leg_matches(leg,account,call_sid,endpoint):
    return (leg.sid==call_sid and leg.account_sid==account
            and endpoint in (call_from(leg),leg.to) and leg.status=="in-progress")


def test_numbers(value):
    """One to three explicit test destinations, no wildcard or implicit live access."""
    import re
    if not isinstance(value,str):
        raise ValueError("Invalid test destinations")
    numbers=list(dict.fromkeys(n.strip() for n in re.split(r"[,\n]",value) if n.strip()))
    if not 1<=len(numbers)<=3 or any(not re.fullmatch(r"\+[1-9][0-9]{7,14}",n) for n in numbers):
        raise ValueError("Invalid test destinations")
    return numbers
