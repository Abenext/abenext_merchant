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
  function status(message) {
    if (dialog) dialog.set_value("call_status", message);
  }
  function bindCall(connection) {
    call = connection;
    status("Connecting");
    connection.on("accept", () => status("Connected"));
    for (const event of ["disconnect", "cancel", "reject", "error"]) {
      connection.on(event, () => { if (call === connection) { call = null; status("Idle"); } });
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
  function open(merchant) {
    if (!dialog) dialog = new frappe.ui.Dialog({
      title: __("AriPay Smart Connect"),
      fields: [
        {fieldname:"destination", label:__("Customer Number"), fieldtype:"Data"},
        {fieldname:"caller_id", label:__("Calling Number"), fieldtype:"Select"},
        {fieldname:"call_status", label:__("Status"), fieldtype:"Data", read_only:1},
        {fieldname:"enable", label:__("Enable Calling"), fieldtype:"Button", click: async () => {
          try { await enable(); } catch (_) { frappe.msgprint(__("Voice setup or permission unavailable.")); }
        }},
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
    if (merchant) rpc("voice_crm.merchant_numbers", {master_data:merchant}).then(data => {
      dialog.set_value("destination", data.cell || data.business || "");
    }).catch(() => status("Merchant unavailable"));
  }
  window.aripaySmartVoice = {open};
})();
