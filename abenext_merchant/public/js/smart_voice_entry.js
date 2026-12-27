(() => {
  "use strict";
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
          button.textContent = __("Calling");
          button.style.cssText = "position:fixed;bottom:24px;left:24px;z-index:1000";
          button.addEventListener("click", () => window.aripaySmartVoice.open());
          document.body.appendChild(button);
        }
        frappe.ui.form.on("Master Data", {
          refresh(frm) {
            if (!frm.is_new()) frm.add_custom_button(__("Call Merchant"), () => window.aripaySmartVoice.open(frm.doc.name));
          }
        });
      }).catch(() => {});
  });
})();
