/* Opt-in dialer foundation. Requires locally bundled official Twilio Voice SDK. */
(() => {
  "use strict";
  let device, call, dialog, presenceTimer, presenceGeneration = 0;
  function stopPresence() {
    clearTimeout(presenceTimer);
    presenceGeneration++;
    presenceTimer = null;
    rpc('voice_presence.heartbeat', {available:'false'}).catch(() => {});
  }
  function startPresence() {
    clearTimeout(presenceTimer);
    const generation = ++presenceGeneration;
    const beat = async () => {
      let seconds = 15;
      try {
        const data = await rpc('voice_presence.heartbeat', {available:'true'});
        seconds = Math.max(5, Math.min(60, Number(data.heartbeat_seconds) || 15));
      } catch (_) {}
      if (generation === presenceGeneration) presenceTimer = setTimeout(beat, seconds * 1000);
    };
    beat();
  }
  const api = "abenext_merchant.support.";
  async function rpc(method, args = {}) {
    const result = await frappe.call({method: api + method, args, type: "POST"});
    return result.message;
  }
  let callTimer, connectedAt, currentStatus="Idle";
  function refreshHeader(){
    if(!dialog)return;
    const root=dialog.fields_dict.call_header.$wrapper;
    root.empty();
    const number=dialog.get_value("destination")||"";
    const elapsed=connectedAt?Math.floor((Date.now()-connectedAt)/1000):0;
    const duration=[Math.floor(elapsed/60),elapsed%60].map(x=>String(x).padStart(2,"0")).join(":");
    const header=$("<div>").css({textAlign:"center",padding:"16px 8px"}).appendTo(root);
    $("<div>").css({width:"68px",height:"68px",borderRadius:"50%",background:"var(--control-bg)",display:"grid",placeItems:"center",margin:"0 auto 12px",fontSize:"26px"}).text("☎").appendTo(header);
    $("<div>").css({fontSize:"22px",fontWeight:600}).text(number||"Smart Calling").appendTo(header);
    $("<div>").addClass("text-muted").text(currentStatus+(connectedAt?" · "+duration:"")).appendTo(header);
  }
  function status(message) {
    currentStatus=message;
    if (dialog) {dialog.set_value("call_status", message);refreshHeader();}
  }
  function bindCall(connection) {
    call = connection;
    status("Connecting");
    connection.on("accept", () => {
      if(call!==connection)return;
      connectedAt=Date.now();clearInterval(callTimer);
      status("Connected");callTimer=setInterval(refreshHeader,1000);
    });
    for (const event of ["disconnect", "cancel", "reject", "error"]) {
      connection.on(event, () => { if (call === connection) { call = null; connectedAt=null;clearInterval(callTimer);status("Idle"); } });
    }
  }
  async function enable() {
    if (device) return;
    if (!window.Twilio || !window.Twilio.Device) throw new Error("Voice SDK not installed");
    const data = await rpc("voice_access.get_access_token");
    device = new window.Twilio.Device(data.token);
    device.on("tokenWillExpire", async () => {
      try { device.updateToken((await rpc("voice_access.get_access_token")).token); }
      catch (_) { device.unregister(); status("Authorization expired"); }
    });
    device.on("incoming", incoming => {
      if (call) { incoming.reject(); return; }
      if(incoming.parameters?.From)dialog.set_value("destination",incoming.parameters.From);
      bindCall(incoming);
      status("Incoming call");
      dialog.show();
      frappe.confirm(__("Accept incoming call?"), () => incoming.accept(), () => incoming.reject());
    });
    device.on("error", () => { stopPresence(); status("Voice connection error"); });
    device.on("registered", startPresence);
    device.on("unregistered", stopPresence);
    device.on("destroyed", stopPresence);
    try { await device.register(); }
    catch (error) { device.destroy(); device = null; throw error; }
    dialog.set_df_property("caller_id", "options", data.numbers.join("\n"));
    dialog.set_value("caller_id", data.numbers[0]);
    status("Ready");
  }
  async function conferenceControls() {
    if (!call || !call.parameters?.CallSid) return frappe.msgprint("No active conference call.");
    const state=await rpc("voice_session.controls",{agent_call_sid:call.parameters.CallSid});
    if (!state.available) return frappe.msgprint("Conference controls are not available for this call.");
    const panel=new frappe.ui.Dialog({title:"Conference Controls",fields:[
      {fieldtype:"Button",fieldname:"hold",label:state.held?"Resume Customer":"Hold Customer",click:async()=>{
        const result=await rpc("voice_session.hold_customer",{root_call_sid:state.root_call_sid,hold:state.held?"false":"true"});
        state.held=result.hold;
        panel.set_df_property("hold","label",state.held?"Resume Customer":"Hold Customer");
      }},
      {fieldtype:"Select",fieldname:"target",label:"Transfer Agent",options:["",...state.targets].join("\n")},
      {fieldtype:"Select",fieldname:"mode",label:"Transfer Mode",options:"warm\nblind",default:"warm"},
      {fieldtype:"Button",fieldname:"invite",label:"Invite Agent",click:async()=>{
        const target=panel.get_value("target");
        if(!target)return frappe.msgprint("Select an agent.");
        await rpc("voice_transfer_state.invite",{root_call_sid:state.root_call_sid,target_user:target,mode:panel.get_value("mode")});
        frappe.show_alert("Invitation sent. Complete transfer after target joins.");
      }},
      {fieldtype:"Button",fieldname:"complete",label:"Complete Transfer",click:async()=>{
        await rpc("voice_transfer_state.complete",{root_call_sid:state.root_call_sid});panel.hide();
      }}
    ]});panel.show();
  }
  function renderKeypad(root) {
    root.empty();
    const grid=$("<div>").css({display:"grid",gridTemplateColumns:"repeat(3,minmax(0,1fr))",gap:"8px"}).appendTo(root);
    for(const [digit,letters] of [["1",""],["2","ABC"],["3","DEF"],["4","GHI"],["5","JKL"],["6","MNO"],["7","PQRS"],["8","TUV"],["9","WXYZ"],["*",""],["0","+"],["#",""]]){
      const button=$("<button>").attr({type:"button","aria-label":"Key "+digit}).addClass("btn btn-default").css({minHeight:"48px",display:"flex",flexDirection:"column",alignItems:"center",justifyContent:"center"}).appendTo(grid);
      $("<strong>").css("fontSize","20px").text(digit).appendTo(button);
      $("<small>").addClass("text-muted").text(letters).appendTo(button);
      button.on("click",()=>{
        if(call){
          if(call.status()!=="open")return;
          try{call.sendDigits(digit);}catch(e){frappe.msgprint("Unable to send keypad tone.");}
        }else dialog.set_value("destination",(dialog.get_value("destination")||"")+digit);
      });
    }
    const actions=$("<div>").addClass("mt-2").css({display:"flex",gap:"8px"}).appendTo(root);
    for(const [label,fn] of [["+",v=>v.startsWith("+")?v:"+"+v],["Backspace",v=>v.slice(0,-1)],["Clear",()=> ""]]){
      $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(label).appendTo(actions).on("click",()=>{if(!call)dialog.set_value("destination",fn(dialog.get_value("destination")||""));});
    }
    $("<small>").addClass("text-muted").text("During a connected call, keypad sends DTMF tones for phone menus.").appendTo(root);
  }
  function open(merchant) {
    if (!dialog) dialog = new frappe.ui.Dialog({
      title: __("AriPay Smart Connect"),
      fields: [
        {fieldname:"call_header",fieldtype:"HTML"},
        {fieldname:"destination", label:__("Customer Number"), fieldtype:"Data",onchange:refreshHeader},
        {fieldname:"keypad",label:__("Keypad"),fieldtype:"Button",click:()=>{
          const pad=new frappe.ui.Dialog({title:__("Keypad"),fields:[{fieldname:"keys",fieldtype:"HTML"}]});
          renderKeypad(pad.fields_dict.keys.$wrapper);
          pad.show();
        }},
        {fieldname:"caller_id", label:__("Calling Number"), fieldtype:"Select"},
        {fieldname:"call_status", label:__("Status"), fieldtype:"Data", read_only:1},
        {fieldname:"enable", label:__("Enable Calling"), fieldtype:"Button", click: async () => {
          try { await enable(); } catch (_) { frappe.msgprint(__("Voice setup or permission unavailable.")); }
        }},
        {fieldname:"conference",label:__("Hold / Transfer"),fieldtype:"Button",click:async()=>{try{await conferenceControls();}catch(e){frappe.msgprint("Conference action unavailable.");}}},
        {fieldname:"mute", label:__("Mute / Unmute"), fieldtype:"Button", click: () => { if (call) call.mute(!call.isMuted()); }},
        {fieldname:"hangup", label:__("End Call"), fieldtype:"Button", click: () => { if (call) call.disconnect(); }}
      ],
      primary_action_label: __("Call"),
      primary_action: async values => {
        if (!device || call) return frappe.msgprint(__("Enable calling first or end the active call."));
        try { bindCall(await device.connect({params:{To:values.destination, CallerId:values.caller_id}})); }
        catch (_) { status("Call failed"); }
      }
    });
    dialog.show();
    refreshHeader();
    if (merchant) rpc("voice_crm.merchant_numbers", {master_data:merchant}).then(data => {
      dialog.set_value("destination", data.cell || data.business || "");
    }).catch(() => status("Merchant unavailable"));
  }
  window.aripaySmartVoice = {open};
})();
