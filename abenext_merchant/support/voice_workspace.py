"""Install a permission-preserving native Frappe v15 workspace."""
import json
import frappe

NAME = "Abenext Call Center"
MODULE = "Abenext Merchant"

def workspace_definition():
    sections = [
        ("Calling", [
            ("Abenext Dialer", "URL", "/app?aripay_voice=1"),
            ("Install Calling App", "URL", "/aripay-call/"),
            ("Call History", "DocType", "Abenext Voice Call"),
            ("Agent Live Status", "URL", "/app/abenext-agent-live-status"),
            ("Call Queue", "DocType", "Abenext Voice Queue"),
        ]),
        ("Operations", [
            ("Voice Sessions", "DocType", "Abenext Voice Session"),
            ("Outgoing Conferences", "DocType", "Abenext Outgoing Conference"),
            ("Pending Merchant Identification", "DocType", "Abenext Pending Merchant Identification"),
            ("Merchant Follow Up Tasks", "DocType", "Merchant Follow Up Task"),
        ]),
        ("Configuration", [
            ("Call Center Settings", "DocType", "Abenext Call Center Settings"),
            ("Twilio Settings", "DocType", "Abenext Twilio Settings"),
        ]),
    ]
    blocks, shortcuts = [], []
    for i, (heading, items) in enumerate(sections):
        blocks.append({"id": "heading"+str(i), "type": "header",
            "data": {"text": "<span class=\"h4\"><b>"+heading+"</b></span>", "col": 12}})
        for j, (label, kind, target) in enumerate(items):
            shortcut = {"label": label, "type": kind, "color": "Grey"}
            if kind == "URL":
                shortcut["url"] = target
            else:
                shortcut["link_to"] = target
            shortcuts.append(shortcut)
            blocks.append({"id": "shortcut"+str(i)+str(j), "type": "shortcut",
                "data": {"shortcut_name": label, "col": 3}})
    return {"doctype": "Workspace", "label": NAME, "title": NAME,
        "module": MODULE, "public": 1, "is_hidden": 0, "icon": "call",
        "roles": [{"role": "System Manager"}],
        "content": json.dumps(blocks), "shortcuts": shortcuts}

def install_workspace():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    if frappe.db.exists("Workspace", NAME):
        existing = frappe.get_doc("Workspace", NAME)
        if existing.module != MODULE or not existing.public:
            frappe.throw("Existing workspace ownership conflict: " + NAME)
        # Add only the new shortcut; preserve all other site-specific blocks.
        label="Twilio Settings"
        matches=[row for row in existing.shortcuts if row.label==label]
        if matches and (len(matches)!=1 or matches[0].link_to!="Abenext Twilio Settings"):
            frappe.throw("Existing Twilio Settings shortcut conflict")
        blocks=json.loads(existing.content or "[]")
        changed=False
        if not matches:
            existing.append("shortcuts",dict(label=label,type="DocType",link_to="Abenext Twilio Settings",color="Grey"))
            changed=True
        if not any(b.get("type")=="shortcut" and b.get("data",{}).get("shortcut_name")==label for b in blocks):
            block_id="abenext_twilio_settings"
            while any(b.get("id")==block_id for b in blocks):
                block_id+="_"
            blocks.append(dict(id=block_id,type="shortcut",data=dict(shortcut_name=label,col=3)))
            existing.content=json.dumps(blocks)
            changed=True
        if changed:
            existing.save()
        return NAME
    definition = workspace_definition()
    for shortcut in definition["shortcuts"]:
        if shortcut["type"] == "DocType" and not frappe.db.exists("DocType", shortcut["link_to"]):
            frappe.throw("Missing workspace target: " + shortcut["link_to"])
    doc = frappe.get_doc(definition)
    doc.sequence_id = (frappe.db.get_value("Workspace", {"public": 1}, "max(sequence_id)") or 0) + 1
    doc.insert()
    return doc.name


def install_agent_live_status():
    """Install the desk page and append its shortcut without replacing the workspace."""
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    page_name = "abenext-agent-live-status"
    if not frappe.db.exists("Page", page_name):
        page = frappe.get_doc(dict(doctype="Page", page_name=page_name,
            title="Agent Live Status", module=MODULE, standard="No",
            roles=[dict(role="System Manager")]))
        page.insert(ignore_permissions=True)
    else:
        page = frappe.get_doc("Page", page_name)
        if page.module != MODULE:
            frappe.throw("Existing page ownership conflict")
    install_workspace()
    doc = frappe.get_doc("Workspace", NAME)
    label = "Agent Live Status"
    url = "/app/" + page_name
    rows = [row for row in doc.shortcuts if row.label == label]
    if rows and (len(rows) != 1 or rows[0].type != "URL" or rows[0].url != url):
        frappe.throw("Existing Agent Live Status shortcut conflict")
    changed = False
    if not rows:
        doc.append("shortcuts", dict(label=label, type="URL", url=url, color="Green"))
        changed = True
    blocks = json.loads(doc.content or "[]")
    if not any(b.get("type") == "shortcut" and b.get("data", {}).get("shortcut_name") == label for b in blocks):
        block_id = "abenext_agent_live_status"
        while any(b.get("id") == block_id for b in blocks):
            block_id += "_"
        blocks.append(dict(id=block_id, type="shortcut", data=dict(shortcut_name=label, col=3)))
        doc.content = json.dumps(blocks)
        changed = True
    if changed:
        doc.save()
    return {"workspace": NAME, "page": page_name, "url": url}
