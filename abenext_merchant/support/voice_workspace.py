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
        # Preserve site-specific edits on subsequent installations.
        return NAME
    definition = workspace_definition()
    for shortcut in definition["shortcuts"]:
        if shortcut["type"] == "DocType" and not frappe.db.exists("DocType", shortcut["link_to"]):
            frappe.throw("Missing workspace target: " + shortcut["link_to"])
    doc = frappe.get_doc(definition)
    doc.sequence_id = (frappe.db.get_value("Workspace", {"public": 1}, "max(sequence_id)") or 0) + 1
    doc.insert()
    return doc.name
