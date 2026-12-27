(() => {
  "use strict";
  let installPrompt;
  window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();installPrompt=event;});
  function installOption(){
    if(document.getElementById("aripay-install-calling"))return;
    if(!document.querySelector('link[rel="manifest"]')){
      const manifest=document.createElement("link");manifest.rel="manifest";manifest.href="/api/method/abenext_merchant.support.voice_manifest.manifest";document.head.appendChild(manifest);
    }
    if("serviceWorker" in navigator&&window.isSecureContext){
      // Asset-scoped worker only; do not replace an existing ERP/HRMS root worker.
      navigator.serviceWorker.register("/assets/abenext_merchant/voice/sw.js",{scope:"/assets/abenext_merchant/voice/"}).catch(()=>{});
    }
    if(window.matchMedia("(display-mode: standalone)").matches||navigator.standalone)return;
    const button=document.createElement("button");
    button.id="aripay-install-calling";button.type="button";button.className="btn btn-default btn-sm";
    button.textContent=__("Install Calling App");
    button.style.cssText="position:fixed;bottom:24px;left:112px;z-index:1000";
    button.addEventListener("click",async()=>{
      if(installPrompt){
        const prompt=installPrompt;installPrompt=null;await prompt.prompt();
        const choice=await prompt.userChoice;if(choice.outcome==="accepted")button.remove();
      }else frappe.msgprint(__("On iPhone, open Safari Share and choose Add to Home Screen. On desktop or Android, use the browser menu Install App or Add to Home Screen if available."));
    });
    document.body.appendChild(button);
    window.addEventListener("appinstalled",()=>button.remove(),{once:true});
  }
  frappe.after_ajax(() => {
    if (!frappe.session || frappe.session.user === "Guest") return;
    frappe.call({method:"abenext_merchant.support.voice_access.available", type:"POST"})
      .then(r => {
        if (!r.message || !r.message.enabled || !window.aripaySmartVoice) return;
        if (!document.getElementById("aripay-smart-voice-launch")) {
          const button = document.createElement("button");
          button.id = "aripay-smart-voice-launch";
          button.type = "button";
          button.className = "btn btn-default btn-sm";
          button.textContent = __("Abipay Dialer");
          frappe.call({method:"abenext_merchant.support.voice_settings.branding"}).then(r=>{if(r.message?.dialer_name)button.textContent=r.message.dialer_name;}).catch(()=>{});
          button.style.cssText = "position:fixed;bottom:24px;left:24px;z-index:1000";
          button.addEventListener("click", () => window.aripaySmartVoice.open());
          document.body.appendChild(button);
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
