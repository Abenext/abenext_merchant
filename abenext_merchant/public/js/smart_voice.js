/* Opt-in dialer foundation. Requires locally bundled official Twilio Voice SDK. */
(() => {
  "use strict";
  let device, call, dialog, presenceTimer, presenceGeneration = 0, dialing = false, registered = false;
  // Unique per SDK instance/page, not shared by tabs or devices.
  let deviceId, reservation, busyElsewhere = false, dismissIncoming;
  let assignedNumbers=[];
  let presenceChain = Promise.resolve();
  let reconnectTimer, reconnectAttempt=0, reconnectingDevice=false, tokenRefresh;
  let recoveryPending=false;
  const retryDelays=[1000,2000,4000,8000,15000,30000];
  function clearReconnect(){clearTimeout(reconnectTimer);reconnectTimer=null;}
  async function refreshToken(target){
    if(!tokenRefresh)tokenRefresh=(async()=>{
      const data=await rpc("voice_access.get_access_token");
      if(device!==target)throw new Error("Device replaced");
      target.updateToken(data.token);
      return data;
    })().finally(()=>{tokenRefresh=null;});
    return tokenRefresh;
  }
  function scheduleReconnect(immediate=false){
    if(!device||registered||call||dialing||reconnectingDevice||reconnectTimer||navigator.onLine===false)return;
    const target=device;
    const delay=immediate?0:retryDelays[Math.min(reconnectAttempt++,retryDelays.length-1)];
    reconnectTimer=setTimeout(async()=>{
      reconnectTimer=null;
      if(device!==target||registered||call||dialing||navigator.onLine===false)return;
      reconnectingDevice=true;
      status("Reconnecting calling");
      try{
        await refreshToken(target);
        if(device!==target||call||dialing||navigator.onLine===false)return;
        if(target.state==="unregistered")await target.register();
        else if(target.state==="registered"){registered=true;reconnectAttempt=0;startPresence();status("Ready");}
      }catch(_){status("Calling offline — retrying");}
      finally{reconnectingDevice=false;if(!registered)scheduleReconnect();}
    },delay);
  }
  async function recoverCall(){
    const connection=call, token=reservation;
    if(!connection||!token||recoveryPending||navigator.onLine===false)return;
    if(connection.status()==="closed"){finishCall(connection);return;}
    const sid=connection.parameters?.CallSid;
    if(!sid)return;
    recoveryPending=true;
    try{
      const result=await presenceRPC("recover",{reservation:token,agent_call_sid:sid});
      if(call!==connection||reservation!==token)return;
      if(result.state==="ended"){
        // Provider is terminal. Close only this local SDK connection.
        try{connection.disconnect();}finally{finishCall(connection);}
      }else if(result.state==="busy_elsewhere"){
        status("Call ownership uncertain — end call before retrying");
      }
    }catch(_){}
    finally{recoveryPending=false;}
  }
  window.addEventListener("offline",()=>{
    clearReconnect();
    if(device){stopPresence();status(call?"Call network interrupted":"Calling offline");}
  });
  window.addEventListener("online",()=>{
    if(call)recoverCall();
    if(registered)refreshPresence();
    else scheduleReconnect(true);
  });
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden||!device)return;
    if(call)recoverCall();
    if(registered)refreshPresence();else scheduleReconnect(true);
  });
  function presenceRPC(method, args) {
    const id=deviceId;
    const request = presenceChain.then(() => rpc("voice_presence."+method, {device_id:id,...args}));
    presenceChain = request.catch(() => {});
    return request;
  }
  async function heartbeat(available) {
    const data = await presenceRPC("heartbeat", {available:available?"true":"false",reservation:reservation||""});
    busyElsewhere = data.busy_elsewhere;
    if (call && reservation && !data.reservation_valid) recoverCall();
    if (registered && !dialing && busyElsewhere && dismissIncoming && !reservation) dismissIncoming();
    if (registered && !call && !dialing && ["Ready","Idle","Busy on another device","Calling offline","Calling offline — retrying","Reconnecting calling","Voice connection error","Authorization expired"].includes(currentStatus)) {
      status(busyElsewhere?"Busy on another device":"Ready");
    }
    return data;
  }
  let claimFailure = null;
  function claimFailureMessage() {
    const reason = claimFailure || "reservation_denied";
    if (reason === "another_device_reservation") return __("Agent is busy on another device.");
    if (reason === "active_session" || reason === "another_provider_call_active") return __("An active call exists for this agent.");
    if (reason === "queue_invitation") return __("An incoming queue invitation is pending for this agent.");
    if (reason === "device_not_registered") return __("Calling registration is not ready. Try again.");
    if (/^provider_lookup_(failed|error_[0-9]+)$/.test(reason) || reason === "provider_call_identity_mismatch") return __("Unable to verify this agent’s provider call status.")+" ("+reason+")";
    return __("Unable to reserve this call.")+" ("+reason+")";
  }
  async function claimCall(direction) {
    claimFailure = null;
    const token = crypto.randomUUID();
    await heartbeat(true);
    const result = await presenceRPC("claim",{reservation:token,direction});
    if (!result.granted) {claimFailure = result.reason || "reservation_denied";return false;}
    reservation = token;
    return true;
  }
  function releaseCall() {
    const token = reservation;
    reservation = null;
    if (token) presenceRPC("release",{reservation:token}).catch(() => {});
  }
  function refreshPresence() { if (registered && navigator.onLine!==false) startPresence(); }
  function stopPresence() {
    clearTimeout(presenceTimer);
    presenceGeneration++;
    presenceTimer = null;
    if (deviceId) heartbeat(false).catch(() => {});
  }
  function startPresence() {
    clearTimeout(presenceTimer);
    const generation = ++presenceGeneration;
    const beat = async () => {
      let seconds = 15;
      try {
        const data = await heartbeat(true);
        seconds = Math.max(5, Math.min(60, Number(data.heartbeat_seconds) || 15));
      } catch (_) { if(!call&&!dialing&&registered)status("Calling offline — retrying"); }
      if(call?.status()==="closed")finishCall(call);
      if (generation === presenceGeneration) presenceTimer = setTimeout(beat, seconds * 1000);
    };
    beat();
  }
  const api = "abenext_merchant.support.";
  async function rpc(method, args = {}) {
    const result = await frappe.call({method: api + method, args, type: "POST"});
    return result.message;
  }
  let callTimer, connectedAt, currentStatus="Idle", callerInfo, selectedMerchant, lookupGeneration=0, lookupTimer;
  function lookupCaller(){
    const generation=++lookupGeneration;
    clearTimeout(lookupTimer);callerInfo=null;selectedMerchant=null;refreshHeader();
    const number=dialog.get_value("destination");
    if(!number)return;
    lookupTimer=setTimeout(async()=>{
      try{
        const result=await rpc("voice_crm.identify_caller",{number});
        if(generation!==lookupGeneration)return;
        callerInfo=result;selectedMerchant=result.matches.length===1?result.matches[0]:null;refreshHeader();
      }catch(e){}
    },350);
  }
  function followUp(){
    if(!selectedMerchant)return;
    const merchant=selectedMerchant.master_data;
    const task=new frappe.ui.Dialog({title:"Create Merchant Follow Up Task",fields:[
      {fieldname:"subject",label:"Subject",fieldtype:"Data",reqd:1,default:"Call follow-up"},
      {fieldname:"description",label:"Description",fieldtype:"Small Text"},
      {fieldname:"due_date",label:"Due Date",fieldtype:"Date"}],
      primary_action_label:"Create Task",primary_action:async values=>{
        task.disable_primary_action();
        try{const result=await rpc("voice_crm.create_follow_up",{master_data:merchant,...values});task.hide();frappe.set_route("Form","Merchant Follow Up Task",result.name);}
        finally{task.enable_primary_action();}
      }});task.show();
  }
  const isWhatsAppCall=connection=>connection?.customParameters?.get("CallChannel")==="WhatsApp";
  function refreshHeader(){
    if(!dialog)return;
    const root=dialog.fields_dict.call_header.$wrapper;
    const elapsed=connectedAt?Math.floor((Date.now()-connectedAt)/1000):0;
    const duration=[Math.floor(elapsed/60),elapsed%60].map(x=>String(x).padStart(2,"0")).join(":");
    const ready=registered&&!call&&!dialing&&!busyElsewhere&&navigator.onLine!==false&&["Ready","Idle"].includes(currentStatus);
    const live=call?.status()==="open";
    let state=root.find(".abenext-dialer-status");
    if(!state.length){
      root.empty();
      state=$("<div>").addClass("abenext-dialer-status").attr("role","status").appendTo(root);
      const header=$("<div>").addClass("abenext-dialer-summary").appendTo(root);
      $("<div>").addClass("abenext-dialer-avatar").html('<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9l2-5h14l2 5v2a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0V9zM5 14v6h14v-6M9 20v-4h6v4"/></svg>').appendTo(header);
      $("<div>").addClass("abenext-dialer-identity").appendTo(header);
    }
    const whatsapp=isWhatsAppCall(call);
    state.css("color",whatsapp?"#168c53":"").toggleClass("is-ready",ready).text(whatsapp?__("WhatsApp Voice Call")+" · "+currentStatus+(connectedAt?" · "+duration:""):ready?__("Ready • Calling connected"):currentStatus+(connectedAt?" · "+duration:""));
    const identity=root.find(".abenext-dialer-identity");
    const identityKey=JSON.stringify([callerInfo,selectedMerchant?.master_data]);
    if(identity.data("identity-key")!==identityKey){
      identity.data("identity-key",identityKey).empty();
      $("<div>").addClass("abenext-merchant-name").text(selectedMerchant?(selectedMerchant.merchant||selectedMerchant.master_data):callerInfo?.matches?.length>1?__("Select merchant"):callerInfo?__("Unknown merchant"):__("Customer")).appendTo(identity);
      $("<div>").addClass("text-muted").text("Agent: "+(callerInfo?.agent_name||callerInfo?.agent||frappe.boot?.user?.full_name||frappe.session.user)).appendTo(identity);
      if(callerInfo?.matches?.length>1){
        const select=$("<select>").addClass("form-control mt-2").attr("aria-label",__("Select matching merchant")).appendTo(identity);
        $("<option>").val("").text(__("Select matching merchant")).appendTo(select);
        for(const m of callerInfo.matches)$("<option>").val(m.master_data).text(m.merchant+" · "+m.mid).appendTo(select);
        select.val(selectedMerchant?.master_data||"").on("change",()=>{selectedMerchant=callerInfo.matches.find(m=>m.master_data===select.val());refreshHeader();});
      }
      if(selectedMerchant){
        $("<small>").addClass("text-muted d-block").text("MID: "+(selectedMerchant.mid||"—")).appendTo(identity);
        $("<button>").attr("type","button").addClass("btn btn-link btn-sm px-0").text(__("View Merchant")).appendTo(identity).on("click",()=>frappe.set_route("Form","Master Data",selectedMerchant.master_data));
      }
    }
    const tools=dialog.fields_dict.dialer_tools?.$wrapper;
    if(tools){
      tools.find("[data-action=mute]").prop("disabled",!live).attr("aria-pressed",String(!!(live&&call.isMuted()))).find(".abenext-tool-label").text(live&&call.isMuted()?__("Unmute"):__("Mute"));
      tools.find("[data-action=conference],[data-action=transfer],[data-action=hold]").prop("disabled",!live||whatsapp);
      tools.find("[data-action=record]").prop("disabled",whatsapp||!!call&&!live);
      tools.find("[data-action=followup]").prop("disabled",!selectedMerchant);
    }
    dialog.$wrapper.find(".abenext-end-call").prop("disabled",!call).toggleClass("abenext-action-hidden",!call);
    dialog.get_primary_btn().prop("disabled",!!call||dialing).toggleClass("abenext-action-hidden",!!call);
    dialog.$wrapper.toggleClass("abenext-call-active",!!call);
    // Do not permit destination changes while a call is in progress.
    dialog.fields_dict.destination.$input?.prop("readonly",!!call||dialing);
    dialog.fields_dict.caller_id.$input?.prop("disabled",!!call||dialing);
  }
  const dialerIcons={
    mute:'<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-4 0h8"/>',
    hold:'<path d="M9 5v14M15 5v14" stroke-width="3"/>',
    record:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/>',
    transfer:'<path d="M4 7h15m-4-4 4 4-4 4M20 17H5m4-4-4 4 4 4"/>',
    conference:'<circle cx="12" cy="7" r="3"/><path d="M6 20v-2a6 6 0 0 1 12 0v2M4 6a3 3 0 0 0 0 6m16-6a3 3 0 0 1 0 6M2 20v-3a4 4 0 0 1 3-4m17 7v-3a4 4 0 0 0-3-4"/>',
    keypad:'<circle cx="6" cy="5" r="1"/><circle cx="12" cy="5" r="1"/><circle cx="18" cy="5" r="1"/><circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/><circle cx="6" cy="19" r="1"/><circle cx="12" cy="19" r="1"/><circle cx="18" cy="19" r="1"/>',
    followup:'<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7"/>',
    audio:'<path d="M3 14v-3a9 9 0 0 1 18 0v3M3 14v4h4v-7H3m18 3v4h-4v-7h4"/>',
    notifications:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
    phone:'<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7l.8 3.4a2 2 0 0 1-.5 2.1L8.1 10.5a16 16 0 0 0 5.4 5.4l1.3-1.3a2 2 0 0 1 2.1-.5l3.4.8a2 2 0 0 1 1.7 2z"/>',
    end:'<path d="M3 16v-3c0-4 18-4 18 0v3h-5v-3H8v3z"/>'
  };
  const dialerIcon=name=>'<svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+dialerIcons[name]+'</svg>';
  function openKeypad(){
    const pad=new frappe.ui.Dialog({title:__("Keypad"),fields:[{fieldname:"keys",fieldtype:"HTML"}]});
    renderKeypad(pad.fields_dict.keys.$wrapper);pad.show();
  }
  function mountDialerTools(){
    const root=dialog.fields_dict.dialer_tools.$wrapper;
    if(root.find(".abenext-dialer-tools").length){mountDialerFooter();return;}
    root.empty();
    const tools=$("<div>").addClass("abenext-dialer-tools").appendTo(root);
    const add=(key,label,action)=>{
      const b=$("<button>").attr({type:"button","data-action":key,"aria-label":__(label)}).addClass("abenext-dialer-tool").appendTo(tools);
      $("<span>").addClass("abenext-tool-icon").html(dialerIcon(key)).appendTo(b);
      $("<span>").addClass("abenext-tool-label").text(__(label)).appendTo(b);
      b.on("click",()=>Promise.resolve().then(action).catch(()=>frappe.msgprint(__("Action unavailable."))));
    };
    add("mute","Mute",()=>{if(call?.status()==="open"){call.mute(!call.isMuted());refreshHeader();}});
    add("hold","Hold",async()=>{
      const connection=call;
      if(connection?.status()!=="open"||!connection.parameters?.CallSid)return;
      const state=await rpc("voice_session.controls",{agent_call_sid:connection.parameters.CallSid});
      if(call!==connection||connection.status()!=="open")return;
      if(!state.available)return frappe.msgprint(__("Hold requires a conference call."));
      const result=await rpc("voice_session.hold_customer",{root_call_sid:state.root_call_sid,hold:state.held?"false":"true"});
      frappe.show_alert(result.hold?__("Customer on hold"):__("Customer resumed"));
    });
    add("keypad","Keypad",()=>dialog.fields_dict.inline_keypad.$wrapper.find(".abenext-inline-keypad").toggle());
    add("transfer","Transfer",()=>conferenceControls("transfer"));
    add("conference","Conference",()=>conferenceControls("conference"));
    add("record","Record",async()=>{
      if(!call){await showRecordingPreferences();return;}
      const connection=call;
      if(connection?.status()!=="open"||!connection.parameters?.CallSid)return;
      const state=await rpc("voice_session.controls",{agent_call_sid:connection.parameters.CallSid});
      if(call!==connection||connection.status()!=="open")return;
      if(!state.available)return frappe.msgprint(__("Recording controls require a conference call."));
      const panel=new frappe.ui.Dialog({title:__("Call Recording"),fields:[
        {fieldtype:"Button",fieldname:"start",label:__("Start Recording"),click:()=>frappe.confirm(__("Do you consent to recording this call? Customer consent is also required."),async()=>{
          if(call!==connection||connection.status()!=="open")return;
          try{await rpc("voice_recording_controls.start",{root_call_sid:state.root_call_sid,agent_consent:"true"});frappe.show_alert(__("Recording started"));panel.hide();}
          catch(e){frappe.msgprint(__("Recording unavailable or consent missing."));}
        })},
        {fieldtype:"Button",fieldname:"stop",label:__("Stop Recording"),click:async()=>{
          if(call!==connection||connection.status()!=="open")return;
          try{await rpc("voice_recording_controls.stop",{root_call_sid:state.root_call_sid});frappe.show_alert(__("Recording stopped"));panel.hide();}
          catch(e){frappe.msgprint(__("Unable to stop recording."));}
        }}
      ]});panel.show();
    });
    add("followup","Follow up",followUp);
    const extras=$("<div>").addClass("abenext-dialer-extras").appendTo(root);
    const extra=(key,label,action)=>{
      $("<button>").attr({type:"button","aria-label":__(label)}).addClass("btn btn-link btn-sm").append($(dialerIcon(key)),$("<span>").text(__(label))).appendTo(extras).on("click",()=>Promise.resolve().then(action).catch(()=>frappe.msgprint(__("Action unavailable."))));
    };
    extra("audio","Audio devices",audioDevices);
    extra("notifications","Call alerts",async()=>{
      if(!window.Notification)return frappe.msgprint(__("Desktop notifications unavailable."));
      const permission=await Notification.requestPermission();
      frappe.msgprint(permission==="granted"?__("Call notifications enabled."):__("Notification permission not granted."));
    });
    mountDialerFooter();
  }
  function mountDialerFooter(){
    const primary=dialog.get_primary_btn();
    if(!primary?.length)return;
    primary.addClass("abenext-main-call");
    primary.parent().addClass("abenext-call-actions");
    if(!primary.find("svg").length)primary.empty().append($(dialerIcon("phone")),$("<span>").text(__("Call")));
    if(!dialog.$wrapper.find(".abenext-end-call").length)$("<button>").attr("type","button").addClass("btn abenext-end-call").append($(dialerIcon("end")),$("<span>").text(__("End Call"))).insertBefore(primary).on("click",()=>{if(call)call.disconnect();});
  }
  function status(message) {
    currentStatus=message;
    if (dialog) {dialog.set_value("call_status", message);refreshHeader();}
  }
  let recordingConsent=false, recordingPolicy=false, preferenceLoaded=false, preferenceBusy=false, preferenceGeneration=0;
  let preferenceDialog;
  async function showRecordingPreferences(){
    if(!preferenceDialog)preferenceDialog=new frappe.ui.Dialog({title:__("Recording Preferences"),fields:[{fieldname:"preference",fieldtype:"HTML"}]});
    preferenceDialog.show();renderRecordingPreference();await loadRecordingPreference();
  }
  function renderRecordingPreference(){
    if(!preferenceDialog)return;
    const root=preferenceDialog.fields_dict.preference.$wrapper;
    root.empty();
    const row=$("<div>").addClass("abenext-record-preference").appendTo(root);
    const copy=$("<div>").appendTo(row);
    $("<strong>").text(__("Automatic call recording")).appendTo(copy);
    $("<small>").addClass("text-muted d-block").text(!preferenceLoaded?__("Checking preference…"):recordingConsent?(recordingPolicy?__("On · customer consent required"):__("Consent saved · recording policy disabled")):__("Off · enable once for future eligible calls")).appendTo(copy);
    $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(recordingConsent?__("Turn off"):__("Enable once")).prop("disabled",!preferenceLoaded||preferenceBusy).appendTo(row).on("click",()=>{
      if(recordingConsent){saveRecordingPreference(false);return;}
      frappe.confirm(__("I consent to automatic recording of my future eligible calls when the customer also consents. I can turn this off at any time."),()=>saveRecordingPreference(true));
    });
  }
  async function loadRecordingPreference(){
    const generation=++preferenceGeneration;
    try{
      const result=await rpc("voice_recording_controls.preference");
      if(generation!==preferenceGeneration)return;
      recordingConsent=result.consented===true;recordingPolicy=result.policy_enabled===true;preferenceLoaded=true;
    }catch(e){if(generation===preferenceGeneration){recordingConsent=false;preferenceLoaded=false;}}
    if(generation===preferenceGeneration)renderRecordingPreference();
  }
  async function saveRecordingPreference(value){
    if(preferenceBusy)return;
    preferenceBusy=true;++preferenceGeneration;renderRecordingPreference();
    try{
      const result=await rpc("voice_recording_controls.set_preference",{consent:value?"true":"false"});
      recordingConsent=result.consented===true;recordingPolicy=result.policy_enabled===true;preferenceLoaded=true;
      frappe.show_alert(recordingConsent?__("Recording consent saved for future calls"):__("Automatic recording disabled for future calls"));
    }catch(e){recordingConsent=false;preferenceLoaded=false;frappe.msgprint(__("Could not confirm recording preference."));}
    finally{preferenceBusy=false;renderRecordingPreference();}
  }
  async function autoRecord(connection){
    // Reload persisted consent for each accepted call, including calls answered in another tab.
    let consent;
    try{consent=await rpc("voice_recording_controls.preference");}catch(e){return;}
    if(!consent.consented||!consent.policy_enabled)return;
    for(let attempt=0;attempt<60;attempt++){
      if(call!==connection||connection.status()!=="open")return;
      try{
        const state=await rpc("voice_session.controls",{agent_call_sid:connection.parameters.CallSid});
        if(state.available&&call===connection&&connection.status()==="open"){
          await rpc("voice_recording_controls.start_automatic",{root_call_sid:state.root_call_sid});return;
        }
      }catch(e){return;}
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
  }

  function finishCall(connection) {
    if (call !== connection) return;
    const endedLeg=connection.parameters?.CallSid;
    const normalVoice=!isWhatsAppCall(connection);
    call = null;
    dismissIncoming = null;
    connectedAt = null;
    clearInterval(callTimer);
    releaseCall();
    if(normalVoice&&/^CA[0-9a-fA-F]{32}$/.test(endedLeg||"")){
      // The SDK disconnect is a hint only; server checks the provider and owner.
      // A bounded retry covers eventual consistency without continuous polling.
      const reconcile=async(attempt=0)=>{
        try{
          const result=await rpc("voice_session.reconcile_disconnected",{agent_call_sid:endedLeg});
          if(!result?.completed&&attempt<1)setTimeout(()=>reconcile(attempt+1),8000);
        }catch(e){if(attempt<1)setTimeout(()=>reconcile(attempt+1),8000);}
      };
      setTimeout(()=>reconcile(),2000);
    }
    status(!registered||navigator.onLine===false?"Calling offline":busyElsewhere?"Busy on another device":"Idle");
    if(registered)refreshPresence();else scheduleReconnect();
  }
  function bindCall(connection) {
    call = connection;
    refreshPresence();
    status("Connecting");
    const accepted=()=>{
      if(call!==connection||connectedAt)return;
      dismissIncoming=null;
      connectedAt=Date.now();clearInterval(callTimer);
      status("Connected");callTimer=setInterval(refreshHeader,1000);if(!isWhatsAppCall(connection))autoRecord(connection);
    };
    connection.on("accept",accepted);
    connection.on("reconnecting",()=>{if(call===connection)status("Reconnecting call");});
    connection.on("reconnected",()=>{if(call===connection){status("Connected");refreshPresence();}});
    connection.on("error",()=>{
      if(call!==connection)return;
      if(connection.status()==="closed")finishCall(connection);
      else {status("Call connection uncertain");recoverCall();}
    });
    for (const event of ["disconnect", "cancel", "reject"]) {
      connection.on(event, () => finishCall(connection));
    }
    if(connection.status()==="open")accepted();
  }
  let enabling;
  function enable(){if(!enabling)enabling=enableInternal().finally(()=>{enabling=null;});return enabling;}
  async function enableInternal() {
    if (device) {if(!registered)scheduleReconnect(true);return;}
    if (!window.Twilio || !window.Twilio.Device) throw new Error("Voice SDK not installed");
    if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia)throw new Error("Secure microphone access required");
    const stream=await navigator.mediaDevices.getUserMedia({audio:true});
    stream.getTracks().forEach(track=>track.stop());
    const data = await rpc("voice_access.get_access_token");
    const branding=await rpc("voice_settings.branding");
    deviceId = crypto.randomUUID();
    device = new window.Twilio.Device(data.token);
    if(device.audio?.incoming)device.audio.incoming(false);
    let ring;
    function stopRing(){if(ring){clearInterval(ring.timer);if(ring.audio){ring.audio.pause();ring.audio.src="";}if(ring.context)ring.context.close().catch(()=>{});ring=null;}}
    function startRing(){
      stopRing();
      if(!branding.ringtone_enabled||!branding.ringtone_volume)return;
      if(branding.ringtone_url){
        const audio=new Audio(branding.ringtone_url);audio.loop=true;audio.volume=branding.ringtone_volume/100;
        ring={audio};audio.play().catch(()=>{});return;
      }
      const AudioContext=window.AudioContext||window.webkitAudioContext;
      if(!AudioContext)return;
      try{
        const context=new AudioContext();
        const pulse=()=>{if(context.state!=="running")return;const osc=context.createOscillator(),gain=context.createGain();osc.frequency.value=440;gain.gain.value=Math.min(1,branding.ringtone_volume/100)*0.12;osc.connect(gain);gain.connect(context.destination);osc.start();osc.stop(context.currentTime+0.35);};
        context.resume().catch(()=>{});pulse();ring={context,timer:setInterval(pulse,1500)};
      }catch(e){}
    }
    device.on("destroyed",stopRing);
    const target=device;
    device.on("tokenWillExpire", async () => {
      try { await refreshToken(target); }
      catch (_) {
        if(device!==target)return;
        // Do not tear down an existing media call merely because refresh failed.
        if(call){status("Call authorization refresh pending");return;}
        registered=false;stopPresence();status("Authorization expired");
        try{await target.unregister();}catch(_){}
        scheduleReconnect();
      }
    });
    device.on("incoming", incoming => {
      // ignore() is local; reject() would decline the shared identity's invitation.
      if (!registered || call || dialing || busyElsewhere) { incoming.ignore(); return; }
      const whatsapp=isWhatsAppCall(incoming);
      const claimedCaller=whatsapp?incoming.customParameters.get("WhatsAppCaller"):null;
      const number=(whatsapp&&/^\+[1-9][0-9]{7,14}$/.test(claimedCaller||"")?claimedCaller:incoming.parameters?.From)||"Unknown caller";
      if(number!=="Unknown caller")dialog.set_value("destination",number);
      bindCall(incoming);
      startRing();
      for(const event of ["accept","reject","cancel","disconnect","error"])incoming.on(event,stopRing);
      status("Incoming call");
      if(whatsapp)dialog.show();
      const popup=new frappe.ui.Dialog({title:__(whatsapp?"Incoming WhatsApp Call":"Incoming Call"),fields:[{fieldname:"caller",fieldtype:"HTML"}],
        primary_action_label:__("Accept"),primary_action:async()=>{
          if (dialing || call!==incoming) return;
          dialing=true;popup.disable_primary_action();
          try {
            if (!await claimCall("incoming")) {
              busyElsewhere=claimFailure==="another_device_reservation";dismissIncoming?.();
              frappe.msgprint(claimFailureMessage());
              return;
            }
            if (call!==incoming || !registered) {releaseCall();return;}
            dismissIncoming=null;popup.hide();incoming.accept();if(!whatsapp)dialog.show();
          } catch (_) {
            if (call===incoming) {incoming.ignore();finishCall(incoming);}
            else releaseCall();
            stopRing();popup.hide();notice?.close();
            frappe.msgprint(__("Unable to reserve this call."));
          } finally {dialing=false;if(registered)refreshPresence();else scheduleReconnect();}
        },
        secondary_action_label:__("Reject"),secondary_action:()=>{if(!dialing&&call===incoming){popup.hide();incoming.reject();}}});
      const root=popup.fields_dict.caller.$wrapper;
      if(whatsapp){
        $("<div>").css({color:"#168c53",fontWeight:"600",marginBottom:"8px"}).text(__("WhatsApp Voice Call")).appendTo(root);
        popup.get_primary_btn().css({background:"#168c53",borderColor:"#168c53",color:"#fff"});
        popup.$wrapper.find(".btn-modal-secondary").css({color:"#b91c1c"});
      }
      let detail;
      if(!whatsapp){
        popup.$wrapper.addClass("abenext-incoming-voice");
        const body=$("<div>").addClass("abenext-incoming-card").appendTo(root);
        $("<div>").addClass("abenext-incoming-avatar").html(dialerIcon("phone")).appendTo(body);
        $("<div>").addClass("abenext-incoming-kicker").text(__("INCOMING CALL")).appendTo(body);
        $("<div>").addClass("abenext-incoming-number").text(number).appendTo(body);
        detail=$("<div>").addClass("abenext-incoming-detail").text(__("Identifying caller...")).appendTo(body);
        popup.get_primary_btn().addClass("abenext-incoming-accept");
        popup.$wrapper.find(".btn-modal-secondary").addClass("abenext-incoming-reject");
      }else{
        $("<h4>").text(number).appendTo(root);
        detail=$("<div>").addClass("text-muted").appendTo(root);
      }
      popup.show();
      let notice;
      if(document.hidden&&window.Notification&&Notification.permission==="granted"){
        try{notice=new Notification(whatsapp?__("Incoming WhatsApp Call"):(dialog.$wrapper.find(".modal-title").text()||"Abenext Dialer"),{body:"Open Abenext to answer",tag:"aripay-incoming"});notice.onclick=()=>{window.focus();notice.close();};}catch(e){}
      }
      dismissIncoming=()=>{
        if(call!==incoming)return;
        incoming.ignore();finishCall(incoming);stopRing();popup.hide();notice?.close();
      };
      for(const event of ["accept","cancel","reject","disconnect","error"])incoming.on(event,()=>{popup.hide();notice?.close();});
      rpc("voice_crm.identify_caller",{number}).then(result=>{
        if(result.matches.length===1){const m=result.matches[0];detail.text((m.merchant||m.master_data)+" · MID: "+(m.mid||"—"));}
        else detail.text(result.matches.length?"Multiple matching merchants":"Unknown merchant");
      }).catch(()=>{if(!whatsapp)detail.text(__("Unknown merchant"));});
    });
    device.on("error", () => {
      if(device!==target)return;
      if(call){status("Call connection uncertain");recoverCall();return;}
      if(target.state!=="registered"){registered=false;stopPresence();scheduleReconnect();}
      status("Voice connection error");
    });
    device.on("registered", () => {
      if(device!==target)return;
      registered=true;reconnectAttempt=0;clearReconnect();refreshPresence();
      if(!call&&!dialing)status("Ready");
    });
    device.on("unregistered", () => {
      if(device!==target)return;
      registered=false;stopPresence();
      if(!call&&!dialing){status("Calling offline");scheduleReconnect();}
    });
    device.on("destroyed", () => {
      if(device!==target)return;
      registered=false;clearReconnect();stopPresence();device=null;
    });
    assignedNumbers=Array.isArray(data.numbers)?data.numbers:[];
    dialog.set_df_property("caller_id", "options", assignedNumbers.join("\n"));
    await dialog.set_value("caller_id", data.numbers[0]);
    dialog.set_df_property("caller_id","hidden",data.numbers.length===1);
    dialog.fields_dict.caller_caption.$wrapper.empty().append($("<small>").addClass("text-muted").text(data.numbers.length===1?"Calling from "+data.numbers[0]:"Select your assigned calling number"));
    try { await device.register(); }
    catch (error) { registered=false;scheduleReconnect();throw error; }
    if(registered&&!call)status("Ready");
  }
  async function conferenceControls(mode) {
    if(!call?.parameters?.CallSid||call.status()!=="open")return frappe.msgprint(__("No active conference call."));
    const connection=call;
    const active=()=>call===connection&&connection.status()==="open";
    const state=await rpc("voice_session.controls",{agent_call_sid:connection.parameters.CallSid});
    if(!active())return;
    if(!state.available)return frappe.msgprint(__("Conference controls are not available for this call."));
    const args={root_call_sid:state.root_call_sid};
    const customer=String(dialog.get_value("destination")||__("Customer"));
    const agent=frappe.session.user;
    if(mode==="transfer"){
      let busy=false;
      const panel=new frappe.ui.Dialog({title:__("Transfer Call"),fields:[
        {fieldtype:"HTML",fieldname:"summary"},
        {fieldtype:"Select",fieldname:"target",label:__("Transfer Agent"),options:["",...state.targets].join("\n"),reqd:1},
        {fieldtype:"HTML",fieldname:"progress"},
        {fieldtype:"Button",fieldname:"cancel_pending",label:__("Cancel Pending Transfer"),hidden:1,click:async()=>{
          if(busy||!active())return;
          busy=true;
          try{
            const result=await rpc("voice_transfer_state.cancel",args);
            panel.fields_dict.progress.$wrapper.text(result.status==="cancelled"?__("Transfer cancelled"):__("Cancellation pending"));
            if(result.status==="cancelled"){panel.set_df_property("cancel_pending","hidden",true);panel.enable_primary_action();}
          }catch(e){frappe.msgprint(__("Cancellation could not be confirmed."));}
          finally{busy=false;}
        }}
      ],primary_action_label:__("Transfer Call"),primary_action:async()=>{
        const target=panel.get_value("target");
        if(!target||busy||!active())return;
        busy=true;panel.disable_primary_action();
        const progress=panel.fields_dict.progress.$wrapper;
        try{
          let result=await rpc("voice_transfer_state.status",args);
          if(result.status==="none"){
            await rpc("voice_transfer_state.invite",{...args,target_user:target,mode:"blind"});
          }
          progress.text(__("Waiting for agent to answer..."));
          for(let attempt=0;attempt<30&&active();attempt++){
            result=await rpc("voice_transfer_state.status",args);
            if(result.status==="joined"){
              const done=await rpc("voice_transfer_state.complete",args);
              frappe.show_alert(done.status==="transferred"?__("Transfer completed"):__("Transfer requires reconciliation"));panel.hide();return;
            }
            if(result.status==="ended"){
              const cancelled=await rpc("voice_transfer_state.cancel",args);
              progress.text(cancelled.status==="cancelled"?__("Agent unavailable; transfer cancelled"):__("Cancellation pending"));
              panel.set_df_property("cancel_pending","hidden",cancelled.status==="cancelled");return;
            }
            if(result.status!=="pending"){progress.text(__("Transfer state requires verification."));return;}
            await new Promise(resolve=>setTimeout(resolve,2000));
          }
          if(active()){progress.text(__("Transfer pending. Check again or cancel."));panel.set_df_property("cancel_pending","hidden",false);}
        }catch(e){progress.text(__("Transfer could not be confirmed. Check status before retrying."));}
        finally{busy=false;if(active())panel.enable_primary_action();}
      },secondary_action_label:__("Close"),secondary_action:()=>panel.hide()});
      panel.$wrapper.addClass("abenext-transfer-panel");
      const summary=panel.fields_dict.summary.$wrapper;
      $("<div>").addClass("abenext-participant-caption").text(__("Current Call")).appendTo(summary);
      $("<strong>").text(customer).appendTo(summary);
      panel.show();return;
    }
    let external={enabled:false,status:"unavailable"},busy=false,closed=false,timer;
    const alive=()=>!closed&&active();
    const panel=new frappe.ui.Dialog({title:__("Conference Call"),fields:[
      {fieldtype:"HTML",fieldname:"participants"},
      {fieldtype:"Data",fieldname:"external_number",label:__("Participant Phone Number"),description:__("International format, including country code")},
      {fieldtype:"HTML",fieldname:"participant_keypad"},
      {fieldtype:"Button",fieldname:"external_add",label:__("Add Participant"),hidden:1,click:()=>{
        const destination=String(panel.get_value("external_number")||"").trim();
        if(!/^\+[1-9][0-9]{7,14}$/.test(destination))return frappe.msgprint(__("Enter a valid international phone number."));
        frappe.confirm(__("Add this participant to the conversation? Confirm that existing participants agree."),()=>run(async()=>{
          const result=await rpc("voice_external_conference.invite",{...args,destination,confirm:"ADD PARTICIPANT"});
          if(result.status==="invited")frappe.show_alert(__("Participant invitation sent."));
          else frappe.show_alert(__("Invitation not confirmed. Checking status."));
        }));
      }},
      {fieldtype:"HTML",fieldname:"participant_notice"},
      {fieldtype:"Button",fieldname:"external_refresh",label:__("Refresh Status"),click:()=>run(async()=>{})},
      {fieldtype:"Button",fieldname:"external_remove",label:__("Remove Participant"),hidden:1,click:()=>{
        frappe.confirm(__("Disconnect only the added participant?"),()=>run(async()=>{
          const result=await rpc("voice_external_conference.remove",{...args,confirm:"REMOVE PARTICIPANT"});
          frappe.show_alert(result.status==="removed"?__("Participant removed"):__("Removal not confirmed. Checking status."));
        }));
      }}
    ]});
    panel.$wrapper.addClass("abenext-conference-panel");
    const notice=panel.fields_dict.participant_notice.$wrapper;
    const draw=()=>{
      const root=panel.fields_dict.participants.$wrapper.empty();
      $("<div>").addClass("abenext-participant-caption").text(__("Participants")).appendTo(root);
      const item=(name,role,status)=>{
        const row=$("<div>").addClass("abenext-participant-row").appendTo(root);
        const avatar=$("<span>").addClass("abenext-participant-avatar").html(dialerIcon("conference")).appendTo(row);
        const info=$("<div>").addClass("abenext-participant-info").appendTo(row);
        $("<strong>").text(name).appendTo(info);$("<small>").text(role).appendTo(info);
        $("<span>").addClass("abenext-participant-state").text(status).appendTo(row);
      };
      item(agent,__("Agent · You"),__("Connected"));
      item(customer,__("Customer"),__("In call"));
      if(external.destination&&!["none","ended"].includes(external.status))item(external.destination,__("Added Participant"),external.status);
      notice.text(external.status==="operation_busy"?__("Conference busy. Refreshing status..."):external.status==="unavailable"?__("Status unavailable. Refresh to retry."):external.status==="uncertain"?__("Invitation requires verification. Do not redial."):external.status==="transfer_pending"?__("A transfer is pending."):external.enabled?"":__("Conference invitations disabled."));
      panel.set_df_property("external_add","hidden",!external.enabled||!["none","ended"].includes(external.status));
      panel.set_df_property("external_remove","hidden",!["ringing","connecting","connected"].includes(external.status));
    };
    const refresh=async()=>{
      if(!alive())return;
      const result=await rpc("voice_external_conference.status",args);
      if(!alive())return;
      external=result;draw();
    };
    const run=async(action)=>{
      if(busy||!alive())return;
      busy=true;
      try{await action();await refresh();}
      catch(e){if(alive()){external={...external,status:"unavailable",enabled:false};draw();}}
      finally{busy=false;}
    };
    const keys=panel.fields_dict.participant_keypad.$wrapper;
    const grid=$("<div>").addClass("abenext-conference-keys").appendTo(keys);
    for(const [digit,letters] of [["1",""],["2","ABC"],["3","DEF"],["4","GHI"],["5","JKL"],["6","MNO"],["7","PQRS"],["8","TUV"],["9","WXYZ"],["*",""],["0","+"],["#",""]]){
      const key=$("<button>").attr({type:"button"}).addClass("btn btn-default").appendTo(grid);
      $("<strong>").text(digit).appendTo(key);$("<small>").text(letters).appendTo(key);
      key.on("click",()=>panel.set_value("external_number",String(panel.get_value("external_number")||"")+digit));
    }
    const actions=$("<div>").addClass("abenext-conference-keys").appendTo(keys);
    for(const [label,change] of [["+",v=>"+"+v.replace(/^\+/,"")],["Backspace",v=>v.slice(0,-1)],["Clear",()=> ""]]){
      $("<button>").attr("type","button").addClass("btn btn-default").text(__(label)).appendTo(actions).on("click",()=>panel.set_value("external_number",change(String(panel.get_value("external_number")||""))));
    }
    panel.show();draw();
    panel.$wrapper.one("hidden.bs.modal",()=>{closed=true;clearTimeout(timer);});
    await run(async()=>{});
    const tick=async()=>{
      if(!alive())return;
      if(!["none","ended"].includes(external.status))await run(async()=>{});
      if(alive())timer=setTimeout(tick,5000);
    };
    if(alive())timer=setTimeout(tick,5000);
  }
  function renderKeypad(root) {
    root.empty();
    const grid=$("<div>").addClass("abenext-keypad-grid").appendTo(root);
    for(const [digit,letters] of [["1",""],["2","ABC"],["3","DEF"],["4","GHI"],["5","JKL"],["6","MNO"],["7","PQRS"],["8","TUV"],["9","WXYZ"],["*",""],["0","+"],["#",""]]){
      const button=$("<button>").attr({type:"button","aria-label":"Key "+digit}).addClass("btn btn-default").css({minHeight:"48px",display:"flex",flexDirection:"column",alignItems:"center",justifyContent:"center"}).appendTo(grid);
      $("<strong>").css("fontSize","20px").text(digit).appendTo(button);
      $("<small>").addClass("text-muted").text(letters).appendTo(button);
      button.on("click",()=>{
        if(call){
          if(call.status()!=="open")return;
          try{call.sendDigits(digit);}catch(e){frappe.msgprint("Unable to send keypad tone.");}
        }else if(!dialing)dialog.set_value("destination",(dialog.get_value("destination")||"")+digit);
      });
    }
    const actions=$("<div>").addClass("abenext-keypad-actions").appendTo(root);
    for(const [label,fn] of [["+",v=>v.startsWith("+")?v:"+"+v],["Backspace",v=>v.slice(0,-1)],["Clear",()=> ""]]){
      $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(label).appendTo(actions).on("click",()=>{if(!call&&!dialing)dialog.set_value("destination",fn(dialog.get_value("destination")||""));});
    }
    $("<small>").addClass("text-muted abenext-keypad-hint").text("During a connected call, keypad sends DTMF tones for phone menus.").appendTo(root);
  }
  async function audioDevices(){
    if(!device?.audio)return frappe.msgprint("Enable calling first.");
    const audio=device.audio;
    const inputs=Array.from(audio.availableInputDevices.values());
    const outputs=Array.from(audio.availableOutputDevices.values());
    const fields=[{fieldname:"mic",label:"Microphone",fieldtype:"Select",options:inputs.map(d=>({value:d.deviceId,label:d.label||"Microphone"}))}];
    if(audio.isOutputSelectionSupported)fields.push({fieldname:"speaker",label:"Speaker",fieldtype:"Select",options:outputs.map(d=>({value:d.deviceId,label:d.label||"Speaker"}))});
    const panel=new frappe.ui.Dialog({title:"Audio Devices",fields,primary_action_label:"Apply",primary_action:async values=>{
      try{
        if(values.mic)await audio.setInputDevice(values.mic);
        if(values.speaker&&audio.isOutputSelectionSupported){await audio.speakerDevices.set(values.speaker);await audio.ringtoneDevices.set(values.speaker);}
        panel.hide();frappe.show_alert("Audio devices updated");
      }catch(e){frappe.msgprint("Audio device unavailable or permission denied.");}
    }});panel.show();
  }
  function open(merchant, silent=false) {
    if (!dialog) dialog = new frappe.ui.Dialog({
      title: __("Abenext Dialer"),
      size: "small",
      fields: [
        {fieldname:"call_header",fieldtype:"HTML"},
        {fieldname:"destination", label:__("Customer Number"), fieldtype:"Data",onchange:lookupCaller},
        {fieldname:"caller_id", label:__("Calling Number"), fieldtype:"Select"},
        {fieldname:"caller_caption",fieldtype:"HTML"},
        {fieldname:"call_status", label:__("Status"), fieldtype:"Data", read_only:1,hidden:1},
        {fieldname:"inline_keypad",fieldtype:"HTML"},
        {fieldname:"dialer_tools",fieldtype:"HTML"}
      ],
      primary_action_label: __("Call"),
      primary_action: async values => {
        if(navigator.onLine===false)return frappe.msgprint(__("Internet connection required for calling."));
        if(call||dialing)return frappe.msgprint(__("End the active call first."));
        try{if(!registered)await enable();}catch(e){return frappe.msgprint(__("Calling unavailable. Check microphone permission and connection."));}
        if(!device||!registered||call||dialing)return frappe.msgprint(__("Calling is connecting. Try again when Ready."));
        values=dialog.get_values();
        if(!values||!values.destination)return frappe.msgprint(__("Enter a customer number."));
        const caller=assignedNumbers.length===1?assignedNumbers[0]:dialog.get_value("caller_id");
        if(!caller)return frappe.msgprint(__("No assigned calling number."));
        dialing=true;refreshHeader();
        try {
          const check=await rpc("voice_access.check_outgoing",{destination:values.destination,caller_id:caller});
          if(!check.allowed){status(check.reason);return frappe.msgprint(__(check.reason));}
          if (!await claimCall("outgoing")) {
            busyElsewhere=claimFailure==="another_device_reservation";
            status(busyElsewhere?"Busy on another device":"Ready");
            return frappe.msgprint(claimFailureMessage());
          }
          if (!registered) throw new Error("Calling unavailable");
          const connection = await device.connect({params:{To:check.destination,CallerId:caller,VoiceDevice:deviceId,VoiceReservation:reservation}});
          if (connection.status()==="closed") throw new Error("Call closed");
          bindCall(connection);
        } catch (error) { releaseCall();const code=Number(error?.code||error?.twilioError?.code);const detail=Number.isInteger(code)&&code>0?" (Twilio "+code+")":"";status("Call failed"+detail);frappe.msgprint(__("Unable to start call. Check the authorized test number and Twilio call logs.")+detail); }
        finally { dialing=false;refreshHeader(); if(registered)refreshPresence();else scheduleReconnect(); }
      }
    });
    dialog.$wrapper.addClass("aripay-mobile-dialer");
    const mount=()=>{
      const root=dialog.fields_dict.inline_keypad.$wrapper;
      if(!root.find(".abenext-inline-keypad").length){root.empty();renderKeypad($("<div>").addClass("abenext-inline-keypad").appendTo(root));}
      mountDialerTools();refreshHeader();
    };
    dialog.$wrapper.off("shown.bs.modal.abenextDialer").on("shown.bs.modal.abenextDialer",mount);
    mount();
    const input=dialog.fields_dict.destination.$input;
    if(input)input.attr({inputmode:"tel",autocomplete:"tel"});
    if(!silent){dialog.show();mount();if(!registered){status("Connecting calling");enable().catch(()=>status("Microphone or calling connection unavailable"));}}
    rpc("voice_settings.branding").then(data=>{dialog.set_title(data.dialer_name);}).catch(()=>{});
    dialog.$wrapper.find(".modal-dialog").css({width:"calc(100% - 24px)",maxWidth:"540px",marginLeft:"auto",marginRight:"auto"});
    refreshHeader();
    if (merchant) rpc("voice_crm.merchant_numbers", {master_data:merchant}).then(data => {
      dialog.set_value("destination", data.cell || data.business || "");
    }).catch(() => status("Merchant unavailable"));
  }
  async function autoRegister(){
    const opts=await rpc("voice_settings.branding");
    if(!opts.auto_register_calling||device)return;
    if(!navigator.permissions?.query)return;
    const permission=await navigator.permissions.query({name:"microphone"}).catch(()=>null);
    if(permission?.state!=="granted"){
      // Ask for microphone access on the first user gesture, not a hidden background prompt.
      document.addEventListener("click",()=>{if(!device){open(null,true);enable().catch(()=>status("Microphone permission required"));}},{once:true});
      return;
    }
    open(null,true);
    try{await enable();}catch(e){status("Calling unavailable — open dialer to retry");}
  }
  window.addEventListener("pagehide",()=>{clearReconnect();if(device){try{device.destroy();}catch(e){}}});
  window.addEventListener("pageshow",event=>{if(event.persisted)autoRegister().catch(()=>{});});
  window.aripaySmartVoice = {open,autoRegister};
})();
