"""Reserve distinct agents atomically for an explicitly authorized WhatsApp pilot."""
from . import twilio_whatsapp_store as p

LIMIT = 3

def reserve(db,c,merchant,recipient,root,stamp,candidates):
    if not p.CA.fullmatch(root or ""):
        raise ValueError("Invalid call")
    with db:
        db.execute("BEGIN IMMEDIATE")
        scope=p.scope(c)
        if db.execute("SELECT 1 FROM calls WHERE scope=? AND sid=?",(scope,root)).fetchone():
            return None
        active=db.execute("""SELECT actor FROM calls WHERE scope=?
            AND state NOT IN ('completed','busy','failed','no-answer','canceled')""",(scope,)).fetchall()
        occupied={row[0] for row in active}
        agent=next((u for u in candidates if u and u not in occupied),None) if len(active)<LIMIT else None
        db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,NULL)",
            (scope,root,merchant,recipient,"Incoming",agent or "",stamp,"initiated" if agent else "busy"))
        return agent

def owner(db,c,root):
    return db.execute("SELECT actor,merchant,recipient,state FROM calls WHERE scope=? AND sid=?",
        (p.scope(c),root)).fetchone()
