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
      const summary=$("<div>").addClass("history-summary").appendTo(root);
      const filters=$("<div>").addClass("history-filters").appendTo(root);
      const field=(label,cls="")=>{
        const wrap=$("<label>").addClass("history-field "+cls).appendTo(filters);
        $("<span>").text(__(label)).appendTo(wrap);
        return wrap;
      };
      const search=$("<input>").attr({type:"search",placeholder:__("Number, merchant or agent"),"aria-label":__("Search call history")}).appendTo(field("Search","history-search"));
      const direction=$("<select>").attr("aria-label",__("Direction")).appendTo(field("Direction"));
      for(const v of ["All","Incoming","Outgoing"])$("<option>").val(v).text(__(v)).appendTo(direction);
      const dateInput=(label)=>$("<input>").attr({type:"date","aria-label":__(label)}).appendTo(field(label));
      const from=dateInput("From Date"), to=dateInput("To Date");
      const status=$("<select>").attr("aria-label",__("Call Status")).appendTo(field("Status"));
      for(const [v,l] of [["All","All Statuses"],["completed","Completed"],["missed","Missed / No Answer"],["busy","Busy"],["failed","Failed"],["canceled","Cancelled"],["other","Other"]])$("<option>").val(v).text(__(l)).appendTo(status);
      const reset=$("<button>").attr("type","button").addClass("history-reset").text(__("Reset")).appendTo(filters);
      const display=$("<div>").css("overflow","auto").appendTo(root);
      const pager=$("<div>").addClass("history-pager").appendTo(root);
      const prev=$("<button>").attr("type","button").addClass("btn").text(__("Previous")).appendTo(pager);
      const pageNote=$("<span>").appendTo(pager);
      const next=$("<button>").attr("type","button").addClass("btn").text(__("Next")).appendTo(pager);
      const note=$("<div>").addClass("history-note").attr("role","status").appendTo(root);
      let rows=[],busy=false,timer,page=1,generation=0,queued=false;
      const size=10;
      const group=r=>{
        const s=String(r.call_status||"").toLowerCase();
        if(["no-answer","no answer","missed"].includes(s))return "missed";
        if(["cancelled","canceled"].includes(s))return "canceled";
        return ["completed","busy","failed"].includes(s)?s:"other";
      };
      const draw=()=>{
        display.empty();
        const q=String(search.val()||"").toLowerCase();
        const base=rows.filter(r=>(direction.val()==="All"||r.direction===direction.val())&&[r.customer_number,r.merchant,r.agent,r.call_status].join(" ").toLowerCase().includes(q));
        summary.empty();
        for(const [v,l,c] of [["All","Total Calls","#475569"],["completed","Completed","#15803d"],["missed","Missed / No Answer","#b45309"],["busy","Busy","#b45309"],["failed","Failed","#b91c1c"],["canceled","Cancelled","#64748b"],["other","Other","#64748b"]]){
          const card=$("<button>").attr({type:"button","aria-pressed":String(status.val()===v)}).addClass("history-stat").appendTo(summary);
          const top=$("<span>").addClass("history-stat-label").appendTo(card);
          $("<i>").css("background",c).appendTo(top);
          $("<small>").text(__(l)).appendTo(top);
          $("<strong>").css("color",c).text(v==="All"?base.length:base.filter(r=>group(r)===v).length).appendTo(card);
          card.on("click",()=>{status.val(v);page=1;draw();});
        }
        const filtered=base.filter(r=>status.val()==="All"||group(r)===status.val());
        const pages=Math.max(1,Math.ceil(filtered.length/size));
        page=Math.min(page,pages);
        const start=(page-1)*size;
        pageNote.text((filtered.length?start+1:0)+"–"+Math.min(start+size,filtered.length)+" / "+filtered.length+" · "+__("Page")+" "+page+" / "+pages);
        prev.prop("disabled",page<=1);next.prop("disabled",page>=pages);
        if(!filtered.length){$("<p>").text(__("No matching calls")).appendTo(display);return;}
        const table=$("<table>").appendTo(display), tr=$("<tr>").appendTo($("<thead>").appendTo(table));
        for(const label of ["Date / Time","Direction","Customer","Agent","Duration","Status","Recording"])$("<th>").text(__(label)).appendTo(tr);
        const body=$("<tbody>").appendTo(table);
        for(const r of filtered.slice(start,start+size)){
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
        if(!host.isConnected)return;
        if(busy){queued=true;return;}
        clearTimeout(timer);
        if(document.hidden||!host.getClientRects().length){timer=setTimeout(poll,30000);return;}
        if(from.val()&&to.val()&&from.val()>to.val()){rows=[];draw();note.text(__("From date must precede To date"));return;}
        busy=true;
        const requestGeneration=generation;
        try{
          const data=(await frappe.call({method:"abenext_merchant.support.voice_history.workspace_history",args:{date_from:from.val()||null,date_to:to.val()||null},type:"POST",freeze:false})).message;
          if(!host.isConnected||requestGeneration!==generation)return;
          rows=data.rows||[];
          const s=data.recording||{};
          recording.text(__("Recording settings")+": "+(s.recording_enabled?__("Enabled"):__("Disabled"))+" · "+__("Incoming")+": "+(s.recording_enabled&&s.record_incoming?__("On"):__("Off"))+" · "+__("Outgoing")+": "+(s.recording_enabled&&s.record_outgoing?__("On"):__("Off"))+" · "+__("Consent required"));
          note.text((data.truncated?__("Showing latest 1,000 saved calls in date range. Narrow dates for full counts."):__("Saved calls in selected date range"))+" · "+new Date().toLocaleTimeString());
          if(!display.find("audio").length)draw();
        }catch(e){if(requestGeneration===generation){rows=[];draw();note.text(__("Call history unavailable"));}}
        finally{busy=false;if(host.isConnected){if(queued){queued=false;poll();}else timer=setTimeout(poll,30000);}}
      }
      search.on("input",()=>{page=1;draw();});direction.on("change",()=>{page=1;draw();});status.on("change",()=>{page=1;draw();});
      prev.on("click",()=>{if(page>1){page--;draw();}});next.on("click",()=>{page++;draw();});
      from.on("change",()=>{generation++;page=1;rows=[];draw();poll();});to.on("change",()=>{generation++;page=1;rows=[];draw();poll();});
      reset.on("click",()=>{search.val("");direction.val("All");status.val("All");from.val("");to.val("");generation++;page=1;rows=[];draw();poll();});
      refresh.on("click",()=>{display.empty();poll();});poll();
    })();
    """
    style="""
    .abenext-recent-history{box-sizing:border-box;width:100%;min-width:0;padding:18px;border:1px solid var(--border-color);border-radius:14px;color:var(--text-color)}
    .abenext-recent-history *{box-sizing:border-box}
    .abenext-recent-history .btn{border:1px solid var(--border-color);border-radius:8px;padding:7px 12px;margin-left:5px;background:var(--control-bg);color:inherit;cursor:pointer;font-size:12px}
    .abenext-recent-history .history-note{font-size:12px;color:var(--text-muted);margin:8px 0}
    .abenext-recent-history .history-summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,125px),1fr));gap:10px;margin:16px 0}
    .abenext-recent-history .history-stat{display:flex;flex-direction:column;gap:8px;min-width:0;min-height:80px;border:1px solid var(--border-color);border-radius:12px;padding:12px;text-align:left;background:var(--card-bg,var(--control-bg));color:var(--text-color);cursor:pointer}
    .abenext-recent-history .history-stat-label{display:flex;align-items:center;gap:6px;min-width:0}
    .abenext-recent-history .history-stat-label i{width:7px;height:7px;flex:none;border-radius:50%}
    .abenext-recent-history .history-stat small{font-size:12px;line-height:1.25;overflow-wrap:anywhere}
    .abenext-recent-history .history-stat strong{font-size:24px;line-height:1;font-weight:650}
    .abenext-recent-history .history-stat[aria-pressed="true"]{border-color:#246e55;box-shadow:inset 0 0 0 1px #246e55}
    .abenext-recent-history .history-filters{display:grid;grid-template-columns:minmax(180px,2fr) repeat(4,minmax(110px,1fr)) auto;gap:10px;align-items:end;margin:14px 0;padding:12px;border:1px solid var(--border-color);border-radius:12px;background:var(--subtle-fg,var(--control-bg))}
    .abenext-recent-history .history-field{display:flex;flex-direction:column;gap:6px;font-size:11px;font-weight:600;min-width:0;margin:0}
    .abenext-recent-history input,.abenext-recent-history select{font:inherit;font-size:12px;box-sizing:border-box;width:100%;min-width:0;height:36px;background:var(--card-bg,var(--control-bg));color:var(--text-color);border:1px solid var(--border-color);border-radius:8px;padding:7px 9px}
    .abenext-recent-history .history-reset{height:36px;border:1px solid var(--border-color);border-radius:8px;padding:0 12px;background:var(--card-bg,var(--control-bg));color:inherit;cursor:pointer;font-size:12px}
    .abenext-recent-history table{width:100%;border-collapse:collapse;font-size:12px}
    .abenext-recent-history th,.abenext-recent-history td{text-align:left;padding:10px;border-bottom:1px solid var(--border-color);white-space:nowrap}
    .abenext-recent-history .history-pill{font-weight:650}
    .abenext-recent-history .history-pager{display:flex;justify-content:flex-end;align-items:center;gap:8px;margin-top:12px;font-size:12px;flex-wrap:wrap}
    .abenext-recent-history .history-pager .btn:disabled{opacity:.45;cursor:default}
    .abenext-recent-history tbody tr:nth-child(even){background:var(--control-bg)}
    .abenext-recent-history thead th{background:var(--control-bg);font-weight:650}
    @media(max-width:1200px){.abenext-recent-history .history-filters{grid-template-columns:repeat(3,minmax(0,1fr))}}
    @media(max-width:600px){.abenext-recent-history{padding:10px}.abenext-recent-history .history-filters{grid-template-columns:repeat(2,minmax(0,1fr))}.abenext-recent-history .history-search{grid-column:1/-1}}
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
