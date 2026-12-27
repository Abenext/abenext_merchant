(() => {
  "use strict";
  let started=false, opening=false;
  const check=()=>frappe.call({method:"abenext_merchant.support.voice_access.available",type:"POST"}).then(r=>r.message||{});
  const manager=()=>frappe.session.user==="Administrator"||(frappe.user_roles||frappe.boot?.user?.roles||[]).includes("System Manager");
  async function openDialer(merchant){
    if(opening)return;
    opening=true;
    try{
      const access=await check();
      if(!access.enabled){
        frappe.msgprint(__("Calling is not configured or your user has no assigned calling number. Contact your System Manager."));
        return;
      }
      if(!window.aripaySmartVoice||!window.Twilio?.Device){
        frappe.msgprint(__("Voice SDK unavailable. Refresh the page or contact support."));return;
      }
      window.aripaySmartVoice.open(merchant);
    }catch(e){frappe.msgprint(__("Unable to check calling access. Please try again."));}
    finally{opening=false;}
  }
  function mount(){
    if(!document.body||document.getElementById("abenext-floating-dialer"))return;
    const button=document.createElement("button");
    button.id="abenext-floating-dialer";
    button.type="button";button.className="btn btn-default";
    button.style.cssText="position:fixed;bottom:calc(76px + env(safe-area-inset-bottom, 0px));right:calc(76px + env(safe-area-inset-right, 0px));width:48px;height:48px;padding:0;border-radius:50%;display:flex;align-items:center;justify-content:center;z-index:1045;background:var(--primary, #6254cc);color:#fff;border:1px solid transparent;box-shadow:0 4px 16px rgba(0,0,0,.14);";
    button.title=__("Abenext Dialer");button.setAttribute("aria-label",__("Abenext Dialer"));
    button.innerHTML='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7l.8 3.4a2 2 0 0 1-.5 2.1L8.1 10.5a16 16 0 0 0 5.4 5.4l1.3-1.3a2 2 0 0 1 2.1-.5l3.4.8a2 2 0 0 1 1.7 2z"/></svg>';
    button.addEventListener("click",()=>openDialer());
    document.body.appendChild(button);
  }
  function launchRequested(){
    const url=new URL(window.location.href);
    if(url.searchParams.get("aripay_voice")!=="1")return;
    url.searchParams.delete("aripay_voice");
    window.history.replaceState(window.history.state,"",url.pathname+url.search+url.hash);
    openDialer();
  }
  async function initialize(){
    if(started||!frappe.session||frappe.session.user==="Guest")return;
    started=true;
    const showForManager=manager();
    if(showForManager)mount();
    let access={};
    try{access=await check();}catch(e){}
    if(showForManager||access.enabled){
      mount();
      const observer=new MutationObserver(()=>mount());
      observer.observe(document.body,{childList:true,subtree:true});
    }
    launchRequested();
    if(access.enabled){
      window.aripaySmartVoice?.autoRegister().catch(()=>{});
      frappe.ui.form.on("Master Data",{refresh(frm){
        if(!frm.is_new())frm.add_custom_button(__("Call Merchant"),()=>openDialer(frm.doc.name));
      }});
    }
  }
  frappe.after_ajax(initialize);
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",initialize,{once:true});
  else initialize();
})();
