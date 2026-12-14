"""Safe metadata extraction. Media download, scanning and playback not enabled."""
import re

KINDS={"image","video","audio","document","sticker"}


def metadata(message):
    kind=message.get("type")
    if kind not in KINDS:
        return None
    item=message.get(kind)
    if not isinstance(item,dict):
        return None
    identifier=item.get("id")
    if not isinstance(identifier,str) or not re.fullmatch(r"[0-9]{1,40}",identifier):
        return None
    return {"kind":kind,"id":identifier,"voice":kind=="audio" and item.get("voice") is True,
            "mime_type":str(item.get("mime_type") or "")[:120],
            "caption":str(item.get("caption") or "")[:1024]}


def label(kind,voice=False):
    return "Voice note" if kind=="audio" and voice else {
        "image":"Image","video":"Video","audio":"Audio","document":"Document","sticker":"Sticker"
    }.get(kind,"Unsupported message")
