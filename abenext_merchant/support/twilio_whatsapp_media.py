"""Scoped inbound WhatsApp attachments; no public URLs or provider credentials."""
import base64
import re
from urllib.request import Request,build_opener
from . import twilio_whatsapp_store as p
from .twilio_provider import NoRedirect

ME=re.compile(r"ME[0-9a-fA-F]{32}")
MIME={"image/jpeg":".jpg","image/png":".png","application/pdf":".pdf",
      "audio/ogg":".ogg","audio/mpeg":".mp3","video/mp4":".mp4"}
MAX_BYTES=10*1024*1024

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS received_media (
      scope TEXT NOT NULL, message_sid TEXT NOT NULL, media_sid TEXT NOT NULL, mime TEXT NOT NULL,
      PRIMARY KEY(scope,message_sid,media_sid))""")
    db.commit()

def media_from_form(c,data):
    """Accept only exact Twilio account/message/Media resource identities."""
    sid=data.get("MessageSid","")
    if not p.SM.fullmatch(sid):
        return []
    count=str(data.get("NumMedia","0"))
    if not re.fullmatch(r"[0-9]{1,2}",count):
        return []
    prefix="https://api.twilio.com/2010-04-01/Accounts/"+c["account_sid"]+"/Messages/"+sid+"/Media/"
    result=[]
    for i in range(min(int(count),10)):
        url=data.get("MediaUrl"+str(i),"")
        mime=data.get("MediaContentType"+str(i),"").lower().split(";")[0].strip()
        if url.startswith(prefix) and ME.fullmatch(url[len(prefix):]) and mime in MIME:
            result.append((url[len(prefix):],mime))
    return result


def bind_media(db,c,sid,items,merchant):
    initialize(db)
    if not p.SM.fullmatch(sid) or not db.execute(
        "SELECT 1 FROM messages WHERE scope=? AND id=? AND merchant=? AND recipient=? AND channel='whatsapp' AND direction='Received'",(p.scope(c),sid,merchant,c["test_recipient"])).fetchone():
        return
    with db:
        for media,mime in items:
            if ME.fullmatch(media) and mime in MIME:
                db.execute("INSERT OR IGNORE INTO received_media VALUES(?,?,?,?)",(p.scope(c),sid,media,mime))


def attachments(db,c,merchant,channel):
    initialize(db)
    rows=db.execute("""SELECT a.message_sid,a.media_sid,a.mime FROM received_media a
      JOIN messages m ON m.scope=a.scope AND m.id=a.message_sid
      WHERE m.scope=? AND m.merchant=? AND m.recipient=? AND m.channel=? AND m.direction='Received'
      ORDER BY m.stamp DESC LIMIT 50""",(p.scope(c),merchant,c["test_recipient"],channel)).fetchall()
    return [dict(zip(("message_id","media_id","mime"),row)) for row in rows]


def media_path(db,c,merchant,channel,sid,media):
    initialize(db)
    if not p.SM.fullmatch(sid or "") or not ME.fullmatch(media or ""):
        raise ValueError("Invalid attachment")
    row=db.execute("""SELECT a.mime FROM received_media a JOIN messages m ON m.scope=a.scope AND m.id=a.message_sid
      WHERE m.scope=? AND m.merchant=? AND m.recipient=? AND m.channel=? AND m.direction='Received'
        AND a.message_sid=? AND a.media_sid=?""",
        (p.scope(c),merchant,c["test_recipient"],channel,sid,media)).fetchone()
    if not row or row[0] not in MIME:
        raise ValueError("Attachment unavailable")
    return c["account_sid"]+"/Messages/"+sid+"/Media/"+media,row[0]


def auth(c):
    return "Basic "+base64.b64encode((c["account_sid"]+":"+c["auth_token"]).encode()).decode()


def download(c,path,mime):
    # Only canonical API resource paths built from validated SIDs. Never forward
    # account credentials across redirects. Redirected media is deliberately unavailable.
    from .media_api import valid_content,scan
    req=Request("https://api.twilio.com/2010-04-01/Accounts/"+path,
        headers={"Authorization":auth(c),"Accept":mime})
    with build_opener(NoRedirect()).open(req,timeout=25) as response:
        actual=response.headers.get("Content-Type","").lower().split(";")[0].strip()
        data=response.read(MAX_BYTES+1)
    if actual!=mime or not valid_content(data,mime):
        raise ValueError("Attachment format mismatch")
    scan(data)
    return data


