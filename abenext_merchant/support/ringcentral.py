"""Opt-in RingEX Embeddable configuration. No provider secret or token is accepted."""
import re

ORIGIN="https://apps.ringcentral.com"
BASE=ORIGIN+"/integration/ringcentral-embeddable/latest"
CLIENT_ID=re.compile(r"[A-Za-z0-9_-]{8,128}")
NUMBER=re.compile(r"[1-9][0-9]{7,14}")


def configuration(conf):
    enabled=conf.get("merchant_ringcentral_enabled") in (1,"1",True)
    raw=conf.get("merchant_ringcentral_client_id")
    valid=isinstance(raw,str) and CLIENT_ID.fullmatch(raw) is not None
    return {"enabled":enabled,"configured":valid,
            "client_id":raw if enabled and valid else None}


def normalize_number(value):
    # Require an explicitly international number; never guess the country.
    raw=str(value or "").strip()
    if not raw.startswith("+"):
        return None
    digits=re.sub(r"[ ()-]","",raw[1:])
    return "+"+digits if NUMBER.fullmatch(digits) else None


def targets(doc):
    result=[]
    for field,label in (("cell_number","Cell Number"),("business_phone_number","Business Phone")):
        number=normalize_number(doc.get(field))
        if number and not any(r["number"]==number for r in result):
            result.append({"label":label,"number":number})
    return result
