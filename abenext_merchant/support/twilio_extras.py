"""Private call notes, consent-gated recording control and inbound media access."""
import base64
import re
import time
from urllib.error import HTTPError
from urllib.request import Request,build_opener
from urllib.parse import urlencode
import json
from . import twilio_pilot as p
from .twilio_provider import NoRedirect

ME=re.compile(r"ME[0-9a-fA-F]{32}")
RE=re.compile(r"RE[0-9a-fA-F]{32}")
MIME={"image/jpeg":".jpg","image/png":".png","application/pdf":".pdf",
      "audio/ogg":".ogg","audio/mpeg":".mp3","video/mp4":".mp4"}
MAX_BYTES=10*1024*1024


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS call_notes (
      scope TEXT NOT NULL, call_sid TEXT NOT NULL, actor TEXT NOT NULL,
      note TEXT NOT NULL, modified INTEGER NOT NULL,
      PRIMARY KEY(scope,call_sid,actor));
    CREATE TABLE IF NOT EXISTS recording_control (
      scope TEXT NOT NULL, call_sid TEXT NOT NULL, actor TEXT NOT NULL,
      consent_at INTEGER NOT NULL, state TEXT NOT NULL, recording_sid TEXT,
      PRIMARY KEY(scope,call_sid));
    CREATE TABLE IF NOT EXISTS received_media (
      scope TEXT NOT NULL, message_sid TEXT NOT NULL, media_sid TEXT NOT NULL, mime TEXT NOT NULL,
      PRIMARY KEY(scope,message_sid,media_sid));
    """)


def call_row(db,c,merchant,actor,sid):
    if not p.CA.fullmatch(sid or ""):
        raise ValueError("Invalid call")
    row=db.execute("""SELECT state FROM calls WHERE scope=? AND sid=? AND merchant=?
        AND recipient=? AND actor=?""",(p.scope(c),sid,merchant,c["test_recipient"],actor)).fetchone()
    if not row:
        raise ValueError("Call unavailable")
    return row[0]


def save_note(db,c,merchant,actor,sid,note,now=None):
    initialize(db)
    call_row(db,c,merchant,actor,sid)
    if not isinstance(note,str) or len(note)>4000:
        raise ValueError("Invalid note")
    with db:
        db.execute("""INSERT INTO call_notes VALUES(?,?,?,?,?)
            ON CONFLICT(scope,call_sid,actor) DO UPDATE SET note=excluded.note,modified=excluded.modified""",
            (p.scope(c),sid,actor,note,int(time.time()) if now is None else now))


def augment_history(db,c,merchant,actor,result):
    initialize(db)
    args=(p.scope(c),merchant,c["test_recipient"],actor)
    calls=db.execute("""SELECT a.sid,a.direction,a.stamp,a.state,a.duration,
        COALESCE(n.note,''),COALESCE(r.state,'not_started')
        FROM calls a LEFT JOIN call_notes n ON n.scope=a.scope AND n.call_sid=a.sid AND n.actor=a.actor
        LEFT JOIN recording_control r ON r.scope=a.scope AND r.call_sid=a.sid
        WHERE a.scope=? AND a.merchant=? AND a.recipient=? AND a.actor=?
        ORDER BY a.stamp DESC LIMIT 30""",args).fetchall()
    result["calls"]=[dict(zip(("id","direction","timestamp","status","duration","note","recording"),row)) for row in calls]
    return result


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


def bind_media(db,c,sid,items):
    initialize(db)
    if not p.SM.fullmatch(sid) or not db.execute(
        "SELECT 1 FROM messages WHERE scope=? AND id=? AND direction='Received'",(p.scope(c),sid)).fetchone():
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


def verified_recording_call(c,sid,fetch):
    if not p.CA.fullmatch(sid or ""):
        return False
    try:
        r=fetch(c["account_sid"]+"/Calls/"+sid,c)
        if r.get("sid")!=sid or r.get("account_sid")!=c["account_sid"] or r.get("status")!="in-progress":
            return False
        return ((r.get("from")==c["test_recipient"] and r.get("to")==c["business_number"]) or
            r.get("from")=="client:"+p.identity(c["account_sid"],c["test_user"]))
    except Exception:
        return False


def claim_recording(db,c,merchant,actor,sid,consent,now=None):
    initialize(db)
    if consent is not True or call_row(db,c,merchant,actor,sid) in p.TERMINAL:
        raise ValueError("Active call and consent required")
    with db:
        return db.execute("""INSERT INTO recording_control VALUES(?,?,?,?, 'starting',NULL)
            ON CONFLICT(scope,call_sid) DO NOTHING""",
            (p.scope(c),sid,actor,int(time.time()) if now is None else now)).rowcount==1


def set_recording(db,c,sid,previous,state,recording=None):
    if state not in {"recording","stopping","stopped","uncertain","rejected"}:
        raise ValueError("Invalid recording state")
    if recording is not None and not RE.fullmatch(recording):
        raise ValueError("Invalid recording SID")
    with db:
        return db.execute("""UPDATE recording_control SET state=?,recording_sid=COALESCE(?,recording_sid)
            WHERE scope=? AND call_sid=? AND state=?""",
            (state,recording,p.scope(c),sid,previous)).rowcount==1


def recording_request(c,sid,recording=None):
    if not p.CA.fullmatch(sid or "") or (recording is not None and not RE.fullmatch(recording)):
        raise ValueError("Invalid recording resource")
    path=c["account_sid"]+"/Calls/"+sid+"/Recordings"
    payload={"RecordingChannels":"dual","RecordingTrack":"both"}
    if recording is not None:
        path+="/"+recording
        payload={"Status":"stopped"}
    req=Request("https://api.twilio.com/2010-04-01/Accounts/"+path+".json",
        data=urlencode(payload).encode(),
        headers={"Authorization":auth(c),"Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"})
    try:
        with build_opener(NoRedirect()).open(req,timeout=15) as result:
            raw=result.read(262145)
            if len(raw)>262144:
                return "uncertain",None
            r=json.loads(raw)
        rsid=r.get("sid","")
        if (not RE.fullmatch(rsid) or r.get("account_sid")!=c["account_sid"]
                or r.get("call_sid")!=sid or (recording is not None and rsid!=recording)):
            return "uncertain",None
        if recording is None and r.get("status") in {"in-progress","processing","paused"}:
            return "recording",rsid
        if recording is not None and r.get("status") in {"stopped","processing","completed"}:
            return "stopped",rsid
    except HTTPError as e:
        if e.code in (400,401,403,404,422):
            return "rejected",None
    except Exception:
        pass
    return "uncertain",None


def recording_resource(db,c,merchant,actor,sid,fetch):
    """Resolve only our consented recording for the authorized completed call."""
    initialize(db)
    if call_row(db,c,merchant,actor,sid) not in p.TERMINAL:
        raise ValueError("Call is not complete")
    row=db.execute("""SELECT recording_sid,state FROM recording_control
        WHERE scope=? AND call_sid=? AND actor=? AND consent_at>0""",
        (p.scope(c),sid,actor)).fetchone()
    if not row or not RE.fullmatch(row[0] or "") or row[1] not in {"recording","stopped"}:
        raise ValueError("Recording unavailable")
    rsid=row[0]
    path=c["account_sid"]+"/Recordings/"+rsid
    result=fetch(path,c)
    if (result.get("sid")!=rsid or result.get("account_sid")!=c["account_sid"]
            or result.get("call_sid")!=sid or result.get("status")!="completed"):
        raise ValueError("Recording not ready")
    return path


def recording_audio(c,path):
    # Keep recordings private. Do not follow CDN redirects or expose credentials.
    if not re.fullmatch(re.escape(c["account_sid"])+r"/Recordings/RE[0-9a-fA-F]{32}",path):
        raise ValueError("Invalid recording resource")
    from .media_api import scan
    req=Request("https://api.twilio.com/2010-04-01/Accounts/"+path+".mp3",
        headers={"Authorization":auth(c),"Accept":"audio/mpeg"})
    with build_opener(NoRedirect()).open(req,timeout=25) as response:
        mime=response.headers.get("Content-Type","").lower().split(";")[0].strip()
        data=response.read(MAX_BYTES+1)
    if mime not in {"audio/mpeg","audio/mp3"} or len(data)>MAX_BYTES or not (
        data.startswith(b"ID3") or (len(data)>2 and data[0]==255 and data[1]&224==224)):
        raise ValueError("Invalid recording audio")
    scan(data)
    return data
