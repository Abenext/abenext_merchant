"""Permission-filtered recent Meta WhatsApp conversations and per-user read receipts.
Twilio WhatsApp is deliberately not routed through the existing Meta transport.
"""
import re
import frappe
from .chat_api import _context, _enabled
from .chat_store import registered_number, history, matching_merchants, window_open, opted_out
from .inbox import open_store

def allowed():
    return frappe.session.user!="Guest" and (frappe.session.user=="Administrator" or bool(set(frappe.get_roles()) & {"Ariipay","System Manager"})) and frappe.has_permission("Master Data","read")

def require_access():
    if not allowed():
        frappe.throw("WhatsApp access denied",frappe.PermissionError)

def provider_id():
    value=str(frappe.conf.get("merchant_whatsapp_phone_number_id") or "")
    return value if re.fullmatch(r"[0-9]{1,32}",value) else ""

def setup_reads(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS desk_chat_reads (
            actor TEXT NOT NULL, merchant TEXT NOT NULL, phone_id TEXT NOT NULL,
            recipient TEXT NOT NULL, last_row INTEGER NOT NULL,
            PRIMARY KEY(actor,merchant,phone_id,recipient))""")

@frappe.whitelist(methods=["POST"])
def recent():
    if not allowed():
        return {"allowed":False,"enabled":False,"conversations":[]}
    phone=provider_id()
    if not phone or not _enabled("merchant_whatsapp_chat_enabled"):
        return {"allowed":True,"enabled":False,"conversations":[],"provider":"Meta"}
    db=open_store(frappe.get_site_path("private"))
    try:
        setup_reads(db)
        rows=db.execute("""SELECT json_extract(e.payload,'$.merchant'),json_extract(e.payload,'$.sender'),
          MAX(e.rowid),COUNT(CASE WHEN e.rowid>COALESCE(r.last_row,0) THEN 1 END)
          FROM events e LEFT JOIN desk_chat_reads r ON r.actor=? AND r.phone_id=?
            AND r.merchant=json_extract(e.payload,'$.merchant') AND r.recipient=json_extract(e.payload,'$.sender')
          WHERE e.event_type='message' AND json_extract(e.payload,'$.phone_id')=?
            AND json_extract(e.payload,'$.merchant') IS NOT NULL
          GROUP BY json_extract(e.payload,'$.merchant'),json_extract(e.payload,'$.sender')
          ORDER BY MAX(e.rowid) DESC LIMIT 100""",(frappe.session.user,phone,phone)).fetchall()
        if not rows:
            return {"allowed":True,"enabled":True,"conversations":[],"unread":0,"provider":"Meta"}
        names=list({row[0] for row in rows if isinstance(row[0],str)})
        visible=frappe.get_list("Master Data",filters={"name":["in",names]},
            fields=["name","cell_number","business_phone_number"],limit_page_length=100)
        visible={row.name:row for row in visible}
        # Check global uniqueness as in chat_api, without exposing other merchant records.
        all_merchants=frappe.get_all("Master Data",fields=["name","cell_number","business_phone_number"])
        result=[]
        for merchant,recipient,last,count in rows:
            doc=visible.get(merchant)
            if not doc or recipient not in {registered_number(doc.cell_number),registered_number(doc.business_phone_number)}:
                continue
            if matching_merchants(all_merchants,recipient)!={merchant}:
                continue
            result.append({"merchant":merchant,"recipient":recipient,"unread":count})
        return {"allowed":True,"enabled":True,"provider":"Meta","conversations":result,"unread":sum(x["unread"] for x in result)}
    finally:
        db.close()

@frappe.whitelist(methods=["POST"])
def open_chat(merchant,recipient):
    require_access()
    if not _enabled("merchant_whatsapp_chat_enabled"):
        frappe.throw("WhatsApp chat disabled")
    merchant,recipient,phone=_context(merchant,recipient)
    db=open_store(frappe.get_site_path("private"))
    try:
        setup_reads(db)
        # Snapshot before reading; a later incoming message must not be marked read.
        last=db.execute("""SELECT COALESCE(MAX(rowid),0) FROM events WHERE event_type='message'
          AND json_extract(payload,'$.merchant')=? AND json_extract(payload,'$.phone_id')=?
          AND json_extract(payload,'$.sender')=?""",(merchant,phone,recipient)).fetchone()[0]
        messages=history(db,merchant,phone,recipient,50)
        with db:
            db.execute("""INSERT INTO desk_chat_reads(actor,merchant,phone_id,recipient,last_row) VALUES(?,?,?,?,?)
              ON CONFLICT(actor,merchant,phone_id,recipient) DO UPDATE SET last_row=MAX(last_row,excluded.last_row)""",
                (frappe.session.user,merchant,phone,recipient,last))
        can_send=(_enabled("merchant_whatsapp_send_enabled") and frappe.has_permission("Master Data","write",doc=merchant)
            and window_open(db,merchant,phone,recipient) and not opted_out(db,merchant,phone,recipient))
        return {"messages":messages,"can_send":can_send}
    finally:
        db.close()
