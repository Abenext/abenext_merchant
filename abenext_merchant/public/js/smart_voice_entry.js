(() => {
  "use strict";
  let initialized=false;
  function installOption(){
    if(document.getElementById("aripay-install-calling"))return;
    const button=document.createElement("a");
    button.id="aripay-install-calling";button.className="btn btn-default btn-sm";
    button.href="/aripay-call/";button.textContent=__("Install Calling App");
    button.style.cssText="min-height:44px;display:flex;align-items:center;justify-content:center";
    document.getElementById("aripay-voice-actions")?.appendChild(button);
  }
  frappe.after_ajax(() => {
    if (initialized || !frappe.session || frappe.session.user === "Guest") return;
    initialized=true;
    frappe.call({method:"abenext_merchant.support.voice_access.available", type:"POST"})
      .then(r => {
        if (!r.message || !r.message.enabled || !window.aripaySmartVoice) return;
        if (!document.getElementById("aripay-smart-voice-launch")) {
          const button = document.createElement("button");
          button.id = "aripay-smart-voice-launch";
          button.type = "button";
          button.className = "btn btn-default btn-sm";
          button.textContent = __("Abenext Dialer");
          frappe.call({method:"abenext_merchant.support.voice_settings.branding"}).then(r=>{if(r.message?.dialer_name)button.textContent=r.message.dialer_name;}).catch(()=>{});
          button.style.cssText = "min-height:44px";
          button.addEventListener("click", () => window.aripaySmartVoice.open());
          const actions=document.createElement("div");
          actions.id="aripay-voice-actions";
          actions.style.cssText="position:fixed;bottom:calc(16px + env(safe-area-inset-bottom));left:calc(12px + env(safe-area-inset-left));right:auto;max-width:calc(100% - 24px);display:flex;flex-wrap:wrap;gap:6px;z-index:1000";
          actions.appendChild(button);
          document.body.appendChild(actions);
        }
        installOption();
        window.aripaySmartVoice.autoRegister().catch(()=>{});
        if(new URLSearchParams(window.location.search).get("aripay_voice")==="1")window.aripaySmartVoice.open();
        frappe.ui.form.on("Master Data", {
          refresh(frm) {
            if (!frm.is_new()) frm.add_custom_button(__("Call Merchant"), () => window.aripaySmartVoice.open(frm.doc.name));
          }
        });
      }).catch(() => {});
  });
})();
