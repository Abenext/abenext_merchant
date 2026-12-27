(() => {
  "use strict";
  const api="abenext_merchant.support.whatsapp_desk.";
  let button, badge, busy=false, started=false, dialog;
  const rpc=(method,args={})=>frappe.call({method:api+method,args,type:"POST",quiet:true}).then(r=>r.message||{});
  function makeButton(){
    if(document.getElementById("abenext-floating-whatsapp"))return;
    button=document.createElement("button");
    button.id="abenext-floating-whatsapp";button.type="button";button.className="btn";
    button.title=__("WhatsApp Inbox");button.setAttribute("aria-label",__("WhatsApp Inbox"));
    button.style.cssText="position:fixed;bottom:calc(16px + env(safe-area-inset-bottom, 0px));right:calc(132px + env(safe-area-inset-right, 0px));width:48px;height:48px;border-radius:50%;padding:0;display:flex;align-items:center;justify-content:center;background:#128C7E;color:#fff;border:1px solid transparent;box-shadow:0 4px 16px rgba(0,0,0,.14);z-index:1040";
    button.innerHTML='<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 11.7a8.5 8.5 0 0 1-12.7 7.4L3 20.5l1.4-4.7A8.5 8.5 0 1 1 20.5 11.7Z"/><path d="M8 8c0 4 4 8 8 8l1-2-3-1-1 1c-2-1-3-2-4-4l1-1-1-2Z"/></svg>';
    badge=document.createElement("span");badge.hidden=true;badge.style.cssText="position:absolute;top:-4px;right:-4px;background:#c62828;color:white;border-radius:12px;min-width:19px;padding:2px 4px;font-size:11px;font-weight:600";
    button.appendChild(badge);button.addEventListener("click",()=>open());document.body.appendChild(button);
  }
  function update(data){
    if(!data.allowed){button?.remove();return;}
    makeButton();badge.hidden=!data.enabled||!data.unread;badge.textContent=data.unread>99?"99+":String(data.unread||0);
  }
  async function poll(){
    if(busy||document.hidden)return;
    busy=true;
    try{update(await rpc("recent"));}catch(e){}finally{busy=false;}
  }
  async function open(){
    try{
      const data=await rpc("recent");update(data);
      if(!data.allowed)return frappe.msgprint(__("WhatsApp access denied."));
      if(!data.enabled)return frappe.msgprint(__("WhatsApp chat is not configured. Existing Meta chat must be enabled; Twilio messaging is not yet connected."));
      if(dialog)dialog.hide();
      dialog=new frappe.ui.Dialog({title:__("WhatsApp Inbox (Meta)"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"}]});
      const root=dialog.fields_dict.body.$wrapper;
      $("<p>").addClass("text-muted").text(__("Recent verified merchant conversations")).appendTo(root);
      if(!data.conversations.length)$("<p>").text(__("No conversations available.")).appendTo(root);
      for(const item of data.conversations){
        $("<button>").attr("type","button").addClass("btn btn-default btn-block text-left mb-2").text(item.merchant+" · +"+item.recipient+(item.unread?" ("+item.unread+" unread)":"")).appendTo(root).on("click",()=>chat(item));
      }
      dialog.show();
    }catch(e){frappe.msgprint(__("Unable to load WhatsApp inbox."));}
  }
  async function chat(item){
    const current=dialog;
    try{
      const data=await rpc("open_chat",{merchant:item.merchant,recipient:item.recipient});
      if(current!==dialog)return;
      current.hide();
      const pane=new frappe.ui.Dialog({title:__("WhatsApp Conversation"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"},{fieldname:"reply",label:__("Reply"),fieldtype:"Small Text",hidden:!data.can_send}]});
      const root=pane.fields_dict.body.$wrapper;
      $("<button>").attr("type","button").addClass("btn btn-default btn-sm mb-2").text(__("Back to Inbox")).appendTo(root).on("click",()=>{pane.hide();open();});
      const list=$("<div>").css({maxHeight:"50vh",overflowY:"auto"}).appendTo(root);
      for(const m of data.messages||[]){
        const row=$("<div>").addClass("border rounded p-2 mb-2").appendTo(list);
        $("<small>").addClass("text-muted").text(m.direction+(m.status?" · "+m.status:"")).appendTo(row);
        $("<div>").css({whiteSpace:"pre-wrap",overflowWrap:"anywhere"}).text(m.body||"").appendTo(row);
      }
      if(data.can_send)pane.set_primary_action(__("Send"),async()=>{
        const body=(pane.get_value("reply")||"").trim();if(!body||!window.crypto?.getRandomValues)return;
        pane.disable_primary_action();
        try{
          const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
          const r=await frappe.call({method:"abenext_merchant.support.chat_api.send_text",type:"POST",args:{merchant:item.merchant,recipient:item.recipient,body,request_id:id}});
          frappe.msgprint(__("Message status: ")+String(r.message?.status||"unknown"));
          pane.set_value("reply","");
        }catch(e){frappe.msgprint(__("Sending could not be confirmed. Check history before retrying."));}
        finally{pane.enable_primary_action();}
      });
      else $("<p>").addClass("text-muted").text(__("Reply unavailable: check permissions, opt-out and customer service window.")).appendTo(root);
      pane.show();list.scrollTop(list[0].scrollHeight);poll();
    }catch(e){frappe.msgprint(__("Conversation unavailable."));}
  }
  frappe.after_ajax(()=>{
    if(started||!frappe.session||frappe.session.user==="Guest")return;
    started=true;poll();window.setInterval(poll,60000);
  });
})();
