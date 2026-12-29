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
    """Move the existing live status into a full-width native workspace block."""
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    from pathlib import Path
    name = "Abenext Agent Live Status"
    label = "Agent Live Status"
    install_workspace()
    doc = frappe.get_doc("Workspace", NAME)
    if doc.module != MODULE or not doc.public:
        frappe.throw("Workspace ownership conflict")
    source = Path(__file__).resolve().parent.parent / "public/js/voice_agent_status.js"
    script = source.read_text()
    start = script.index('  frappe.pages["abenext-agent-live-status"]')
    script = script[:start]
    script = script.replace('document.contains(area[0])&&frappe.get_route()[0]==="abenext-agent-live-status"', 'area[0].isConnected&&host.isConnected')
    script = script.replace('!area.is(":visible")', '!host.getClientRects().length')
    script += """
    const host = root_element.querySelector(".abenext-live-status");
    if (host && !host.dataset.mounted) {
        host.dataset.mounted = "1";
        teamStatus($(host));
    }
    })();
    """
    style = """
    .abenext-live-status {font-family:inherit;color:var(--text-color);}
    .abenext-live-status * {box-sizing:border-box}
    .abenext-live-status .border {border:1px solid var(--border-color,#dce6e2)}
    .abenext-live-status .rounded {border-radius:12px}
    .abenext-live-status .p-3 {padding:14px}
    .abenext-live-status .mb-3 {margin-bottom:12px}
    .abenext-live-status .mb-2 {margin-bottom:8px}
    .abenext-live-status .mt-2 {margin-top:8px}
    .abenext-live-status .mt-1 {margin-top:4px}
    .abenext-live-status .mr-2 {margin-right:8px}
    .abenext-live-status .d-flex {display:flex;gap:6px}
    .abenext-live-status .flex-wrap {flex-wrap:wrap}
    .abenext-live-status .align-items-center {align-items:center}
    .abenext-live-status .justify-content-between {justify-content:space-between}
    .abenext-live-status .text-center {text-align:center}
    .abenext-live-status .text-muted {color:var(--text-muted,#64748b)}
    .abenext-live-status .small {font-size:12px}
    .abenext-live-status .font-weight-bold {font-weight:650}
    .abenext-live-status h4 {font-size:18px;margin:0}
    .abenext-live-status .btn {font:inherit;font-size:12px;border:0;border-radius:8px;padding:8px 12px;cursor:pointer;background:var(--control-bg,#eef3f0);color:inherit}
    .abenext-live-status .btn-primary {background:#246e55;color:white}
    .abenext-live-status .form-control {width:100%;border:1px solid var(--border-color,#dce6e2);background:var(--control-bg,#eef3f0);color:inherit;border-radius:8px;padding:9px 12px}
    .abenext-live-status .table-responsive {overflow:auto}
    .abenext-live-status table {border-collapse:collapse;width:100%;font-size:12px}
    .abenext-live-status td,.abenext-live-status th {border-bottom:1px solid var(--border-color,#dce6e2);padding:8px;text-align:left}
    """
    values = dict(html='<div class="abenext-live-status"></div>', script=script, style=style, private=0)
    if frappe.db.exists("Custom HTML Block", name):
        block = frappe.get_doc("Custom HTML Block", name)
        if block.owner != "Administrator":
            frappe.throw("Custom block ownership conflict")
        block.update(values)
        block.set("roles", [dict(role="System Manager")])
        block.save()
    else:
        frappe.get_doc(dict(doctype="Custom HTML Block", name=name, roles=[dict(role="System Manager")], **values)).insert()
    for row in list(doc.shortcuts):
        if row.label == label and row.type == "URL" and row.url == "/app/abenext-agent-live-status":
            doc.remove(row)
    blocks = json.loads(doc.content or "[]")
    blocks = [b for b in blocks if not (b.get("type") == "shortcut" and b.get("data", {}).get("shortcut_name") == label) and not (b.get("type") == "custom_block" and b.get("data", {}).get("custom_block_name") == name)]
    if not any(row.custom_block_name == name for row in doc.custom_blocks):
        doc.append("custom_blocks", dict(label=name, custom_block_name=name))
    block_id = "abenext_live_status_top"
    while any(b.get("id") == block_id for b in blocks):
        block_id += "_"
    blocks.insert(0, dict(id=block_id, type="custom_block", data=dict(custom_block_name=name, col=12)))
    doc.content = json.dumps(blocks)
    doc.save()
    return {"workspace": NAME, "custom_block": name, "position": "top", "width": 12}


def install_call_history_block():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    install_workspace()
    doc=frappe.get_doc("Workspace", NAME)
    name="Abenext Recent Call History"
    script=r"""
    (() => {
      const host=root_element.querySelector(".abenext-recent-history");
      if(!host||host.dataset.mounted)return;
      host.dataset.mounted="1";
      const root=$(host);
      const head=$("<div>").css({display:"flex",alignItems:"center",justifyContent:"space-between",flexWrap:"wrap",gap:"8px"}).appendTo(root);
      $("<h4>").text(__("Recent Call History")).css({margin:0,fontSize:"18px"}).appendTo(head);
      const tools=$("<div>").appendTo(head);
      const refresh=$("<button>").attr("type","button").addClass("btn").text(__("Refresh")).appendTo(tools);
      $("<button>").attr("type","button").addClass("btn").text(__("View All")).appendTo(tools).on("click",()=>frappe.set_route("List","Abenext Voice Call"));
      const recording=$("<div>").addClass("history-note").appendTo(root);
      const filters=$("<div>").addClass("history-filters").appendTo(root);
      const search=$("<input>").attr({type:"search",placeholder:__("Search number, merchant or agent"),"aria-label":__("Search call history")}).appendTo(filters);
      const direction=$("<select>").attr("aria-label",__("Direction")).appendTo(filters);
      for(const v of ["All","Incoming","Outgoing"])$("<option>").val(v).text(__(v)).appendTo(direction);
      const display=$("<div>").css("overflow","auto").appendTo(root);
      const note=$("<div>").addClass("history-note").attr("role","status").appendTo(root);
      let rows=[],busy=false,timer;
      const draw=()=>{
        display.empty();
        const q=String(search.val()||"").toLowerCase();
        const filtered=rows.filter(r=>(direction.val()==="All"||r.direction===direction.val())&&[r.customer_number,r.merchant,r.agent,r.call_status].join(" ").toLowerCase().includes(q));
        if(!filtered.length){$("<p>").text(__("No matching calls")).appendTo(display);return;}
        const table=$("<table>").appendTo(display), tr=$("<tr>").appendTo($("<thead>").appendTo(table));
        for(const label of ["Date / Time","Direction","Customer","Agent","Duration","Status","Recording"])$("<th>").text(__(label)).appendTo(tr);
        const body=$("<tbody>").appendTo(table);
        for(const r of filtered){
          const row=$("<tr>").appendTo(body);
          $("<td>").text(r.started_at?frappe.datetime.str_to_user(r.started_at):"—").appendTo(row);
          $("<td>").append($("<span>").addClass("history-pill").css("color",r.direction==="Incoming"?"#15803d":"#2563eb").text((r.direction==="Incoming"?"↙ ":"↗ ")+r.direction)).appendTo(row);
          const customer=$("<td>").appendTo(row);
          $("<strong>").text(r.customer_number||"—").appendTo(customer);
          $("<div>").addClass("history-note").text(r.merchant||__("Unknown merchant")).appendTo(customer);
          $("<td>").text(r.agent||"—").appendTo(row);
          const sec=Math.max(0,Number(r.duration_seconds)||0);
          $("<td>").text(Math.floor(sec/60)+":"+String(sec%60).padStart(2,"0")).appendTo(row);
          $("<td>").append($("<span>").addClass("history-pill").css("color",r.call_status==="completed"?"#15803d":"#b45309").text(r.call_status||"—")).appendTo(row);
          const audio=$("<td>").appendTo(row);
          if(r.can_play){
            $("<button>").attr("type","button").addClass("btn").text(__("Play")).appendTo(audio).on("click",function(){
              if(audio.find("audio").length)return;
              $("<audio>").attr({controls:true,preload:"none",src:"/api/method/abenext_merchant.support.voice_history.audio?call_sid="+encodeURIComponent(r.name)}).css("max-width","180px").appendTo(audio);
              $(this).remove();
            });
          }else audio.text(r.recording_status==="completed"?__("Restricted"):r.recording_status||"—");
        }
      };
      async function poll(){
        if(!host.isConnected||busy)return;
        clearTimeout(timer);
        if(document.hidden||!host.getClientRects().length){timer=setTimeout(poll,30000);return;}
        busy=true;
        try{
          const data=(await frappe.call({method:"abenext_merchant.support.voice_history.workspace_history",type:"POST",freeze:false})).message;
          if(!host.isConnected)return;
          rows=data.rows||[];
          const s=data.recording||{};
          recording.text(__("Recording settings")+": "+(s.recording_enabled?__("Enabled"):__("Disabled"))+" · "+__("Incoming")+": "+(s.recording_enabled&&s.record_incoming?__("On"):__("Off"))+" · "+__("Outgoing")+": "+(s.recording_enabled&&s.record_outgoing?__("On"):__("Off"))+" · "+__("Consent required"));
          note.text(__("Latest 50 saved calls")+" · "+new Date().toLocaleTimeString());
          if(!display.find("audio").length)draw();
        }catch(e){rows=[];display.empty();note.text(__("Call history unavailable"));}
        finally{busy=false;if(host.isConnected)timer=setTimeout(poll,30000);}
      }
      search.on("input",draw);direction.on("change",draw);refresh.on("click",()=>{display.empty();poll();});poll();
    })();
    """
    style="""
    .abenext-recent-history{padding:14px;border:1px solid var(--border-color);border-radius:12px;color:var(--text-color)}
    .abenext-recent-history .btn{border:0;border-radius:8px;padding:7px 12px;margin-left:5px;background:var(--control-bg);color:inherit;cursor:pointer;font-size:12px}
    .abenext-recent-history .history-note{font-size:12px;color:var(--text-muted);margin:6px 0}
    .abenext-recent-history .history-filters{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
    .abenext-recent-history input,.abenext-recent-history select{background:var(--control-bg);color:inherit;border:1px solid var(--border-color);border-radius:8px;padding:8px}
    .abenext-recent-history input{flex:1;min-width:180px}
    .abenext-recent-history table{width:100%;border-collapse:collapse;font-size:12px}
    .abenext-recent-history th,.abenext-recent-history td{text-align:left;padding:10px;border-bottom:1px solid var(--border-color);white-space:nowrap}
    .abenext-recent-history .history-pill{font-weight:650}
    """
    values=dict(html='<div class="abenext-recent-history"></div>',script=script,style=style,private=0)
    if frappe.db.exists("Custom HTML Block",name):
        block=frappe.get_doc("Custom HTML Block",name)
        if block.owner!="Administrator":
            frappe.throw("Custom block ownership conflict")
        block.update(values)
        block.set("roles",[dict(role="System Manager")])
        block.save()
    else:
        frappe.get_doc(dict(doctype="Custom HTML Block",name=name,roles=[dict(role="System Manager")],**values)).insert()
    if not any(row.custom_block_name==name for row in doc.custom_blocks):
        doc.append("custom_blocks",dict(label=name,custom_block_name=name))
    blocks=json.loads(doc.content or "[]")
    blocks=[b for b in blocks if not (b.get("type")=="custom_block" and b.get("data",{}).get("custom_block_name")==name)]
    idx=next((i+1 for i,b in enumerate(blocks) if b.get("type")=="custom_block" and b.get("data",{}).get("custom_block_name")=="Abenext Agent Live Status"),0)
    bid="abenext_recent_history"
    while any(b.get("id")==bid for b in blocks):
        bid+="_"
    blocks.insert(idx,dict(id=bid,type="custom_block",data=dict(custom_block_name=name,col=12)))
    doc.content=json.dumps(blocks)
    doc.save()
    return {"workspace":NAME,"custom_block":name}
