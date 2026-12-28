(() => {
  "use strict";
  const prefix="abenext_merchant.support.twilio_settings.";
  const rpc=(method,args={})=>frappe.call({method:prefix+method,args,type:"POST",freeze:true}).then(r=>r.message||{});
  const field=(fieldname,label,fieldtype="Data",extra={})=>({fieldname,label:__(label),fieldtype,...extra});
  function editor(title,fields,method,done){
    const d=new frappe.ui.Dialog({title:__(title),fields,primary_action_label:__("Verify & Save"),primary_action:async values=>{
      try{
        await rpc(method,values);
        for(const f of fields)if(f.fieldtype==="Password")d.set_value(f.fieldname,"");
        d.hide();frappe.show_alert({message:__("Configuration saved"),indicator:"green"});done();
      }catch(e){frappe.msgprint(__("Configuration not saved. Check the details and permissions."));}
    }});
    d.$wrapper.on("hidden.bs.modal",()=>{for(const f of fields)if(f.fieldtype==="Password")d.set_value(f.fieldname,"");});
    d.show();
  }

  let teamTimer, teamGeneration=0, teamView="cards";
  function teamStatus(root, agents){
    clearTimeout(teamTimer);
    const generation=++teamGeneration;
    const area=$("<section>").addClass("border rounded p-3 mb-3").appendTo(root);
    const header=$("<div>").addClass("d-flex flex-wrap align-items-center justify-content-between mb-3").appendTo(area);
    $("<h4>").text(__("Agent Live Status")).appendTo(header);
    const tools=$("<div>").addClass("d-flex flex-wrap").appendTo(header);
    const controls={};
    const summary=$("<div>").addClass("d-flex flex-wrap mb-2").css("gap","8px").appendTo(area);
    const note=$("<div>").addClass("text-muted small mb-2").attr("role","status").appendTo(area);
    const search=$("<input>").attr({type:"search",placeholder:__("Search agent or number"),"aria-label":__("Search agent or number")}).addClass("form-control mb-3").appendTo(area);
    const display=$("<div>").appendTo(area);
    const styles={ready:["Available","#15803d","#dcfce7"],on_call:["On Call / Reserved","#b91c1c","#fee2e2"],ringing:["Queue Invitation","#92400e","#fef3c7"],offline:["Not Registered","#475569","#e2e8f0"],disabled:["Disabled","#475569","#e2e8f0"],unknown:["Unknown","#475569","#e2e8f0"]};
    let snapshots=new Map(), pending=false;
    function badge(parent,status){
      const [label,color,bg]=styles[status]||styles.unknown;
      $("<span>").css({display:"inline-flex",alignItems:"center",gap:"6px",background:bg,color,borderRadius:"999px",padding:"4px 10px",fontWeight:"600",fontSize:"12px"}).append($("<span>").css({width:"9px",height:"9px",background:color,borderRadius:"50%"}),document.createTextNode(__(label))).appendTo(parent);
    }
    function draw(){
      display.empty();summary.empty();
      const rows=agents.map(a=>({...a,...(snapshots.get(a.user)||{status:"unknown",active_calls:null,devices:null})}));
      for(const status of Object.keys(styles)){
        const count=rows.filter(a=>a.status===status).length;
        if(count||status==="ready"||status==="on_call")$("<div>").appendTo(summary).each(function(){badge($(this),status);$("<strong>").text(" "+count).appendTo(this);});
      }
      const q=String(search.val()||"").toLowerCase().trim();
      const filtered=rows.filter(a=>[a.name,a.user,...a.numbers].join(" ").toLowerCase().includes(q));
      for(const [mode,button] of Object.entries(controls))button.toggleClass("btn-primary",teamView===mode).toggleClass("btn-default",teamView!==mode).attr("aria-pressed",String(teamView===mode));
      if(!filtered.length){$("<p>").addClass("text-muted").text(__("No matching agents.")).appendTo(display);return;}
      const number=a=>a.numbers.join(", ")||"—";
      const perms=a=>__("Incoming")+": "+(a.incoming?__("Yes"):__("No"))+" · "+__("Outgoing")+": "+(a.outgoing?__("Yes"):__("No"));
      if(teamView==="table"){
        const table=$("<table>").addClass("table table-bordered table-hover").appendTo($("<div>").addClass("table-responsive").appendTo(display));
        const head=$("<tr>").appendTo($("<thead>").appendTo(table));
        ["Agent","Assigned Numbers","Live Status","Active / Reserved","Devices","Permissions"].forEach(t=>$("<th>").text(__(t)).appendTo(head));
        const body=$("<tbody>").appendTo(table);
        for(const a of filtered){
          const row=$("<tr>").appendTo(body);
          const name=$("<td>").appendTo(row);
          $("<strong>").text(a.name||a.user).appendTo(name);
          $("<div>").addClass("small text-muted").text(a.user).appendTo(name);
          $("<td>").text(number(a)).appendTo(row);
          badge($("<td>").appendTo(row),a.status);
          [a.active_calls??"—",a.devices??"—",perms(a)].forEach(v=>$("<td>").text(v).appendTo(row));
        }
      }else{
        const grid=$("<div>").css({display:"grid",gridTemplateColumns:"repeat(auto-fill,minmax(min(100%,220px),1fr))",gap:"12px"}).appendTo(display);
        for(const a of filtered){
          const color=(styles[a.status]||styles.unknown)[1];
          const card=$("<article>").addClass("border rounded text-center p-3").css({borderTop:"3px solid "+color,overflowWrap:"anywhere"}).appendTo(grid);
          const avatar=$("<div>").css({position:"relative",margin:"0 auto 10px",width:"54px",height:"54px",borderRadius:"50%",background:"#64748b",color:"white",display:"grid",placeItems:"center",fontSize:"18px"}).text((a.name||a.user).split(/[ @.]+/).filter(Boolean).slice(0,2).map(v=>v[0].toUpperCase()).join("")).appendTo(card);
          $("<span>").css({position:"absolute",bottom:0,right:0,width:"15px",height:"15px",border:"2px solid white",borderRadius:"50%",background:color}).appendTo(avatar);
          $("<strong>").text(a.name||a.user).appendTo(card);
          $("<div>").addClass("text-muted small mb-2").text(a.user).appendTo(card);
          badge(card,a.status);
          $("<div>").addClass("mt-2 font-weight-bold").text(number(a)).appendTo(card);
          $("<div>").addClass("small text-muted mt-1").text(__("Active / Reserved")+": "+(a.active_calls??"—")+" · "+__("Devices")+": "+(a.devices??"—")).appendTo(card);
          $("<div>").addClass("small mt-1").text(perms(a)).appendTo(card);
        }
      }
    }
    for(const [mode,label] of [["cards","Cards"],["table","Table"]])controls[mode]=$("<button>").attr("type","button").addClass("btn btn-sm mr-2").text(__(label)).appendTo(tools).on("click",()=>{teamView=mode;draw();});
    search.on("input",draw);
    const alive=()=>generation===teamGeneration&&document.contains(area[0])&&frappe.get_route()[1]==="Abenext Twilio Settings";
    async function poll(){
      if(!alive()||pending)return;
      clearTimeout(teamTimer);
      if(!area.is(":visible")||document.hidden){teamTimer=setTimeout(poll,15000);return;}
      pending=true;
      try{
        const response=await frappe.call({method:prefix+"agent_live_status",type:"POST",freeze:false});
        if(!alive())return;
        snapshots=new Map((response.message?.agents||[]).map(a=>[a.user,a]));
        note.text(__("Local dialer presence; provider availability is not verified.")+" · "+new Date().toLocaleTimeString());
      }catch(e){
        if(!alive())return;
        snapshots.clear();note.text(__("Status unavailable. Retry or refresh."));
      }finally{
        pending=false;
        if(alive()){draw();teamTimer=setTimeout(poll,15000);}
      }
    }
    $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Refresh")).appendTo(tools).on("click",poll);
    note.text(__("Loading local dialer presence…"));draw();poll();
  }

  async function assignmentPanel(kind,host){
    const data=await rpc("assignments");
    const isAgent=kind==="agents";
    const root=host.empty();
    $("<p>").addClass("text-muted").text(data.voice_enabled?__("Calling is enabled. Finish active calls and disable calling before editing."):__("Configure credentials once, then manage assignments here.")).appendTo(root);
    const refresh=()=>assignmentPanel(kind,host).catch(()=>frappe.msgprint(__("Unable to reload assignments.")));
    const edit=(item)=>{
      if(isAgent){
        if(!data.numbers.length)return frappe.msgprint(__("Configure a calling number first."));
        const fields=[field("user","ERP User","Link",{options:"User",reqd:1,default:item?.user||"",read_only:!!item}),
          field("enabled","Enabled","Check",{default:item?Number(item.enabled):1}),
          field("incoming","Incoming Calls","Check",{default:item?Number(item.incoming):1}),
          field("outgoing","Outgoing Calls","Check",{default:item?Number(item.outgoing):1}),
          field("numbers_label","Assigned Calling Numbers","Section Break")];
        data.numbers.forEach((n,i)=>fields.push(field("number_"+i,n.number,"Check",{default:item?Number(item.numbers.includes(n.number)):Number(n.primary)})));
        const a=new frappe.ui.Dialog({title:__(item?"Edit Agent":"Add Agent"),fields,primary_action_label:__("Save Assignment"),primary_action:async v=>{
          const numbers=data.numbers.filter((n,i)=>v["number_"+i]).map(n=>n.number);
          try{await rpc("save_agent",{user:v.user,enabled:v.enabled,incoming:v.incoming,outgoing:v.outgoing,numbers:JSON.stringify(numbers)});a.hide();refresh();}catch(e){}
        }});a.show();
      }else{
        editor(item?"Edit Calling Number":"Add Calling Number",[
          field("number","Calling Number","Data",{reqd:1,default:item?.number||"",read_only:!!item}),
          field("phone_sid","Phone Number SID (PN...)","Data",{reqd:1,default:item?.phone_sid||""})
        ],"save_number",refresh);
      }
    };
    if(isAgent)teamStatus(root,data.agents);
    if(isAgent)$("<h5>").addClass("mt-3").text(__("Assignment Management")).appendTo(root);
    const table=$("<table>").addClass("table table-bordered table-hover").appendTo($("<div>").addClass("table-responsive").appendTo(root));
    const head=$("<tr>").appendTo($("<thead>").appendTo(table));
    for(const title of (isAgent?["ERP User","Assigned Numbers","Incoming","Outgoing","Enabled","Actions"]:["Calling Number","Phone Number SID","Type","Actions"]))$("<th>").text(__(title)).appendTo(head);
    const body=$("<tbody>").appendTo(table);
    const rows=isAgent?data.agents:data.numbers;
    const yes=x=>x?__("Yes"):__("No");
    for(const item of rows){
      const row=$("<tr>").appendTo(body);
      const values=isAgent?[item.user,item.numbers.join(", "),yes(item.incoming),yes(item.outgoing),yes(item.enabled)]:[item.number,item.phone_sid,item.primary?__("Primary"):__("Additional")];
      values.forEach(v=>$("<td>").text(v).appendTo(row));
      const actions=$("<td>").appendTo(row);
      if(!data.voice_enabled&&(isAgent||!item.primary)){
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs mr-2").text(__("Edit")).appendTo(actions).on("click",()=>edit(item));
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs").text(__("Remove")).appendTo(actions).on("click",()=>frappe.confirm(__("Remove this assignment?"),async()=>{
          try{await rpc(isAgent?"remove_agent":"remove_number",isAgent?{user:item.user}:{number:item.number});refresh();}catch(e){}
        }));
      }
    }
    if(!rows.length)$("<p>").addClass("text-muted").text(__("No records yet.")).appendTo(root);
    if(!data.voice_enabled&&data.voice_configured)$("<button>").attr("type","button").addClass("btn btn-primary btn-sm mt-2").text(__(isAgent?"Add Agent":"Add Calling Number")).appendTo(root).on("click",()=>edit());
  }
  const manager=()=>frappe.session.user==="Administrator"||(frappe.user_roles||frappe.boot?.user?.roles||[]).includes("System Manager");
  const panel=(frm,key)=>frm.fields_dict[key+"_panel"].$wrapper;
  function section(root,title,description,fields,method,done,disabled=false){
    root.empty();
    $("<h4>").text(__(title)).appendTo(root);
    $("<p>").addClass("text-muted").text(__(description)).appendTo(root);
    const controls=[];
    const body=$("<div>").css({maxWidth:"720px"}).appendTo(root);
    for(const df of fields){
      const control=frappe.ui.form.make_control({parent:body,df,render_input:true});
      control.refresh();
      if(df.default!==undefined)control.set_value(df.default);
      controls.push(control);
    }
    const button=$("<button>").attr("type","button").addClass("btn btn-primary mt-2").text(__("Verify & Save")).prop("disabled",disabled).appendTo(body);
    button.on("click",async()=>{
      const values={};
      for(const c of controls){
        const value=c.get_value();
        if(c.df.reqd&&!value)return frappe.msgprint(__("Required field: ")+c.df.label);
        values[c.df.fieldname]=value||"";
      }
      button.prop("disabled",true);
      try{
        await rpc(method,values);
        frappe.show_alert({message:__("Configuration saved"),indicator:"green"});
        await done();
      }catch(e){frappe.msgprint(__("Configuration could not be saved. Check the details and permissions."));}
      finally{
        for(const c of controls)if(c.df.fieldtype==="Password")c.set_value("");
        button.prop("disabled",disabled);
      }
    });
  }
  function whatsappFeatures(root){
    const box=$("<section>").addClass("border rounded p-3 mt-3").appendTo(root);
    $("<h5>").text(__("WhatsApp Feature Settings")).appendTo(box);
    $("<p>").addClass("text-muted small").text(__("Save requested test features here. Actual activation requires separate server review and deployment. No unrestricted live traffic is enabled by this panel.")).appendTo(box);
    const rows=$("<div>").appendTo(box);
    const details=$("<div>").addClass("small text-muted mt-2").appendTo(box);
    const note=$("<div>").addClass("small mt-2").attr("role","status").appendTo(box);
    const save=$("<button>").attr("type","button").addClass("btn btn-primary btn-sm mr-2 mt-2").text(__("Save Test Preferences")).prop("disabled",true).appendTo(box);
    const reload=$("<button>").attr("type","button").addClass("btn btn-default btn-sm mt-2").text(__("Refresh Activation Status")).appendTo(box);
    const items=[["chat","WhatsApp Chat"],["voice","WhatsApp Voice Calling"],["media","Receive Multimedia"],["outgoing_media","Send Multimedia"],["recording","Voice Notes"]];
    const controls={},effective={};
    let busy=false,loaded=false;
    for(const [key,label] of items){
      const row=$("<div>").addClass("d-flex align-items-center border-bottom py-2").css("gap","12px").appendTo(rows);
      const check=$("<input>").attr({type:"checkbox",id:"wa-test-pref-"+key}).prop("disabled",true).appendTo(row);
      const copy=$("<div>").css("flex",1).appendTo(row);
      $("<label>").attr("for","wa-test-pref-"+key).addClass("font-weight-bold mb-0").text(__(label)).appendTo(copy);
      $("<div>").addClass("small text-muted").text(__("Requested test preference")).appendTo(copy);
      effective[key]=$("<span>").addClass("small").text(__("Not checked")).appendTo(row);
      controls[key]=check;
    }
    function values(){return Object.fromEntries(items.map(([key])=>[key,!!controls[key].prop("checked")]));}
    function validate(){
      const v=values(),valid=(!v.media||v.chat)&&(!v.outgoing_media||v.media)&&(!v.recording||v.outgoing_media);
      save.prop("disabled",busy||!loaded||!valid);
      return valid;
    }
    function setBusy(value){
      busy=value;reload.prop("disabled",value);
      Object.values(controls).forEach(c=>c.prop("disabled",value||!loaded));validate();
    }
    for(const [key] of items)controls[key].on("change",()=>{
      const v=values();
      // Keep prerequisites explicit and dependent selections consistent.
      if(key==="recording"&&v.recording){controls.outgoing_media.prop("checked",true);controls.media.prop("checked",true);controls.chat.prop("checked",true);}
      if(key==="outgoing_media"&&v.outgoing_media){controls.media.prop("checked",true);controls.chat.prop("checked",true);}
      if(key==="media"&&v.media)controls.chat.prop("checked",true);
      if(key==="chat"&&!v.chat){for(const k of ["media","outgoing_media","recording"])controls[k].prop("checked",false);}
      if(key==="media"&&!v.media){controls.outgoing_media.prop("checked",false);controls.recording.prop("checked",false);}
      if(key==="outgoing_media"&&!v.outgoing_media)controls.recording.prop("checked",false);
      validate();note.text(__("Unsaved preferences. Effective activation is unchanged."));
    });
    function draw(data){
      const desired=data.requested||{},flags=data.flags||data.effective||{};
      for(const [key] of items){
        controls[key].prop("checked",Object.prototype.hasOwnProperty.call(desired,key)?desired[key]===true:flags[key]===true);
        effective[key].text(flags[key]===true?__("Effective: ON"):__("Effective: OFF")).css("color",flags[key]===true?"#15803d":"#64748b");
      }
      details.empty();
      $("<div>").text(__("Mode: Authorized test only")).appendTo(details);
      $("<div>").text(__("Routing: First available agent")).appendTo(details);
      if(data.chat_webhook)$("<div>").css("overflow-wrap","anywhere").text(__("Chat webhook (POST)")+": "+data.chat_webhook).appendTo(details);
      if(data.voice_webhook)$("<div>").css("overflow-wrap","anywhere").text(__("Voice webhook (POST)")+": "+data.voice_webhook).appendTo(details);
      loaded=true;
    }
    async function refresh(){
      if(busy)return;setBusy(true);
      try{draw(await rpc("whatsapp_activation_preferences"));note.text(__("Status loaded. Requested preferences and effective site flags are separate."));}
      catch(e){loaded=false;note.text(__("Activation status unavailable."));}
      finally{setBusy(false);}
    }
    reload.on("click",refresh);
    save.on("click",()=>{
      if(busy||!loaded||!validate())return;
      const flags=values();
      frappe.confirm(__("Save these test preferences? This does not enable live traffic or change the site flags."),async()=>{
        if(busy)return;setBusy(true);
        try{
          const result=await rpc("save_whatsapp_activation",{flags:JSON.stringify(flags),confirm:"SAVE TEST PREFERENCES"});
          for(const [key] of items){
            controls[key].prop("checked",result.requested?.[key]===true);
            effective[key].text(result.effective?.[key]===true?__("Effective: ON"):__("Effective: OFF")).css("color",result.effective?.[key]===true?"#15803d":"#64748b");
          }
          note.text(__("Preferences saved. Server deployment review is still required."));
        }catch(e){note.text(__("Preferences not saved. Verify sender status and voice application."));}
        finally{setBusy(false);}
      });
    });
    refresh();
  }
  function whatsappAgents(root){
    const box=$("<section>").addClass("border rounded p-3 mt-3").appendTo(root);
    $("<h5>").text(__("WhatsApp Voice — Agent Assignments")).appendTo(box);
    $("<p>").addClass("text-muted small").text(__("Select existing incoming agents and authorized test callers. Only first-available routing is supported; local presence is not provider verification.")).appendTo(box);
    const summary=$("<div>").addClass("font-weight-bold mb-2").attr("role","status").appendTo(box);
    const rows=$("<div>").addClass("mb-3").appendTo(box);
    $("<label>").text(__("Authorized test caller numbers — one per line")).appendTo(box);
    const numbers=$("<textarea>").attr({rows:4,placeholder:"+15550101234","aria-label":__("Authorized test caller numbers")}).addClass("form-control mb-2").appendTo(box);
    const save=$("<button>").attr("type","button").addClass("btn btn-primary btn-sm mr-2").text(__("Save WhatsApp Assignments")).prop("disabled",true).appendTo(box);
    const reload=$("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Refresh Status")).appendTo(box);
    const note=$("<div>").addClass("small text-muted mt-2").appendTo(box);
    let pending=false,editable=false;
    function draw(data){
      editable=!!data.sender_configured&&!data.voice_pilot_enabled&&!data.active_slots;
      summary.empty();
      $("<strong>").text(__("Reserved call slots")+": "+data.active_slots+" / "+data.limit).css("color",data.active_slots>=data.limit?"#b91c1c":"#15803d").appendTo(summary);
      $("<div>").addClass("small text-muted").text(data.voice_pilot_enabled?__("Voice pilot enabled in site configuration"):__("Voice pilot disabled in site configuration")).appendTo(summary);
      rows.empty();
      const labels={ready:["Available","#15803d"],on_call:["Busy / Reserved","#b91c1c"],ringing:["Ringing","#b45309"],offline:["Offline","#64748b"],disabled:["Disabled","#64748b"]};
      for(const a of data.agents||[]){
        const [label,color]=labels[a.status]||["Unknown","#64748b"];
        const row=$("<label>").addClass("border rounded p-2 mb-2 d-flex align-items-center").css({gap:"10px",cursor:"pointer"}).appendTo(rows);
        $("<input>").attr({type:"checkbox","aria-label":a.user}).val(a.user).prop({checked:!!a.selected,disabled:!editable||!a.eligible}).appendTo(row);
        const copy=$("<div>").css({flex:1,minWidth:0,overflowWrap:"anywhere"}).appendTo(row);
        $("<strong>").text(a.name||a.user).appendTo(copy);
        $("<div>").addClass("text-muted small").text(a.user).appendTo(copy);
        $("<span>").css({color,fontWeight:600}).text(__(label)).appendTo(row);
        $("<small>").text(String(a.whatsapp_slots)+" "+__("slots")).appendTo(row);
      }
      if(!data.agents?.length)$("<p>").addClass("text-muted").text(__("No eligible incoming agents found.")).appendTo(rows);
      numbers.val((data.recipients||[]).join("\n")).prop("disabled",!editable);
      save.prop("disabled",!editable);
      note.text(editable?__("Assignments can be edited while the pilot is disabled."):__("Disable the pilot and finish active calls before editing. Verify the sender first."));
    }
    async function refresh(){
      if(pending)return;
      pending=true;reload.prop("disabled",true);save.prop("disabled",true);
      try{draw(await rpc("whatsapp_voice_assignments"));}
      catch(e){editable=false;summary.text(__("WhatsApp agent status unavailable."));}
      finally{pending=false;reload.prop("disabled",false);save.prop("disabled",!editable);}
    }
    reload.on("click",refresh);
    save.on("click",async()=>{
      if(pending||!editable)return;
      const users=rows.find("input:checked").map(function(){return this.value;}).get();
      const recipients=String(numbers.val()||"").split(/[\s,]+/).filter(Boolean);
      if(!users.length||!recipients.length)return frappe.msgprint(__("Select agents and enter test caller numbers."));
      pending=true;save.prop("disabled",true);reload.prop("disabled",true);
      try{
        draw(await rpc("save_whatsapp_voice_assignments",{users:JSON.stringify(users),recipients:JSON.stringify(recipients)}));
        frappe.show_alert({message:__("WhatsApp assignments saved"),indicator:"green"});
      }catch(e){note.text(__("Assignments not saved. Check agent permissions and phone numbers."));}
      finally{pending=false;save.prop("disabled",!editable);reload.prop("disabled",false);}
    });
    refresh();
  }
  async function render(frm){
    const s=await rpc("status");
    if(frappe.get_route()[1]!==frm.doctype)return;
    const again=()=>render(frm);
    section(panel(frm,"account"),"Twilio Account","Configure the account and primary verified voice number. Enter the Auth Token again only when saving account settings.",[
      field("account_sid","Account SID","Data",{reqd:1,default:s.account_sid}),
      field("auth_token","Auth Token","Password",{reqd:1}),
      field("phone_number_sid","Phone Number SID (PN...)","Data",{reqd:1,default:s.phone_number_sid}),
      field("business_number","Business Number","Data",{reqd:1,default:s.business_number})
    ],"save_account",again,s.voice_enabled);
    section(panel(frm,"calling"),"Calling Credentials","Shared credentials for all agents. Calls remain disabled until test activation.",[
      field("api_key_sid","API Key SID","Data",{reqd:1,default:s.api_key_sid}),
      field("api_key_secret","API Key Secret","Password",{reqd:1}),
      field("application_sid","TwiML App SID","Data",{reqd:1,default:s.application_sid}),
      field("test_destination","Authorized Test Phone Number","Data",{reqd:1,default:s.test_destination})
    ],"save_voice",again,s.voice_enabled);
    section(panel(frm,"whatsapp"),"WhatsApp Configuration","Register your sender in Twilio Console first. Verify the sender before configuring chat and calling. Verification does not activate messaging.",[
      field("number","WhatsApp Business Number","Data",{reqd:1,default:s.whatsapp_number}),
      field("sender_sid","WhatsApp Sender SID (XE...)","Data",{reqd:1,default:s.whatsapp_sender_sid}),
      field("messaging_service_sid","Messaging Service SID (optional)","Data",{default:s.messaging_service_sid}),
      field("test_user","Authorized Chat Test User","Link",{options:"User",default:s.whatsapp_test_user}),
      field("test_recipient","Authorized Chat Test Recipient","Data",{default:s.whatsapp_test_recipient})
    ],"save_whatsapp",again);
    const wa=panel(frm,"whatsapp");
    const waBox=$("<div>").addClass("border rounded p-3 mt-3").appendTo(wa);
    $("<h5>").text(__("WhatsApp Connection Status")).appendTo(waBox);
    const waStatus=$("<div>").addClass("mb-2").attr("role","status").text(__("Not checked")).appendTo(waBox);
    const verifyButton=$("<button>").attr("type","button").addClass("btn btn-default btn-sm mr-2").text(__("Check Sender Status")).appendTo(waBox);
    verifyButton.on("click",async()=>{
      verifyButton.prop("disabled",true);
      try{
        const result=await rpc("whatsapp_sender_status");
        waStatus.empty();
        $("<strong>").css("color",result.verified?"#15803d":"#b45309").text(__("Sender")+": "+result.status).appendTo(waStatus);
        $("<div>").text(__("Voice application")+": "+(result.voice_application_configured?__("Configured at provider"):__("Not configured"))).appendTo(waStatus);
        $("<div>").addClass("text-muted").text(__("ERP chat and voice transport: not activated")).appendTo(waStatus);
      }catch(e){waStatus.text(__("Unable to check sender status."));}
      finally{verifyButton.prop("disabled",false);}
    });
    $("<a>").attr({href:"https://console.twilio.com/",target:"_blank",rel:"noopener noreferrer"}).text(__("Open Twilio Console")).appendTo(waBox);
    whatsappFeatures(wa);
    whatsappAgents(wa);
    const conn=panel(frm,"connection").empty();
    $("<h4>").text(__("Connection Status")).appendTo(conn);
    const list=$("<div>").addClass("border rounded p-3 mb-3").appendTo(conn);
    for(const [label,value] of [
      ["Account",s.account_configured?"Configured":"Not configured"],
      ["Voice credentials",s.voice_configured?"Configured":"Not configured"],
      ["Calling",s.voice_enabled?"Enabled":"Disabled"],
      ["Unrestricted live calls",s.live_calls?"Enabled":"Disabled"],
      ["WhatsApp",s.whatsapp_sender_sid?"Sender saved — check online status; transport pending":s.whatsapp_configured?"Legacy settings — sender verification required":"Not configured"],
      ["Incoming POST webhook",s.incoming_url],["Outgoing POST webhook",s.outgoing_url]
    ]){
      const row=$("<div>").addClass("mb-2").appendTo(list);
      $("<strong>").text(__(label)+": ").appendTo(row);
      $("<span>").css("overflow-wrap","anywhere").text(value).appendTo(row);
    }
    const action=(label,method,message,disabled)=>$("<button>").attr("type","button").addClass("btn btn-default mr-2 mb-2").text(__(label)).prop("disabled",disabled).appendTo(conn).on("click",()=>frappe.confirm(__(message),async()=>{try{await rpc(method);await again();}catch(e){}}));
    action("Enable Test Calling","enable_test_voice","Enable calling only to the authorized test number?",s.voice_enabled||!s.voice_configured);
    $("<button>").attr("type","button").addClass("btn btn-primary mr-2 mb-2").text(__("Enable Live Calling")).prop("disabled",!s.voice_enabled||s.live_calls||!s.voice_configured).appendTo(conn).on("click",()=>frappe.confirm(__("Enable real incoming and outgoing calls for assigned agents? Twilio charges may apply. Confirm authorized business use and finish any active tests first."),async()=>{try{await rpc("enable_live_voice",{confirm:"ENABLE LIVE CALLING"});await again();}catch(e){}}));
    action("Disable Calling","disable_voice","Disable voice access? Ensure no calls are active.",!s.voice_enabled);
    $("<button>").attr("type","button").addClass("btn btn-default mb-2").text(__("Refresh Status")).appendTo(conn).on("click",()=>again().catch(()=>frappe.msgprint(__("Unable to load configuration."))));
    await Promise.all(["numbers","agents"].map(key=>assignmentPanel(key,panel(frm,key))));
  }
  frappe.ui.form.on("Abenext Twilio Settings",{
    refresh(frm){
      frm.disable_save();
      if(!manager())return;
      render(frm).catch(()=>frappe.msgprint(__("Unable to load Twilio configuration. Check the site URL and private file permissions.")));
    }
  });
  frappe.ui.form.on("Abenext Call Center Settings",{
    refresh(frm){
      if(manager())frm.add_custom_button(__("Twilio Settings"),()=>frappe.set_route("Form","Abenext Twilio Settings"));
    }
  });
})();
