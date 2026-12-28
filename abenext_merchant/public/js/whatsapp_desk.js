(() => {
  "use strict";
  const api="abenext_merchant.support.whatsapp_desk.";
  let button, badge, busy=false, started=false, dialog;
  const rpc=(method,args={})=>frappe.call({method:api+method,args,type:"POST",quiet:true}).then(r=>r.message||{});
  const twilio=(method,args={})=>frappe.call({method:"abenext_merchant.support.twilio_whatsapp_chat."+method,args,type:"POST",quiet:true}).then(r=>r.message||{});
  const chatEvent="abenext_twilio_whatsapp_changed";
  let activePilotRefresh=null;
  async function pilotChat(item){
    const pane=new frappe.ui.Dialog({title:__("WhatsApp Chat — Twilio Test"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"},{fieldname:"reply",label:__("Reply"),fieldtype:"Small Text"}]});
    const root=pane.fields_dict.body.$wrapper;
    $("<div>").addClass("font-weight-bold mb-2").text(item.merchant+" · "+item.recipient).appendTo(root);
    const note=$("<p>").addClass("text-muted").appendTo(root);
    const list=$("<div>").css({maxHeight:"48vh",overflowY:"auto"}).appendTo(root);
    const attachments=$("<div>").addClass("mt-2").appendTo(root);
    let busy=false,closed=false,timer,dirty=false,attachmentKey="";
    function drawAttachments(items){
      const key=JSON.stringify(items);
      if(key===attachmentKey)return;
      attachmentKey=key;attachments.empty();
      if(!items.length)return;
      $("<h6>").text(__("Received attachments")).appendTo(attachments);
      for(const a of items){
        const url="/api/method/abenext_merchant.support.twilio_whatsapp_chat.download_media?"+new URLSearchParams({merchant:item.merchant,message_id:a.message_id,media_id:a.media_id});
        const row=$("<div>").addClass("border rounded p-2 mb-2").appendTo(attachments);
        $("<span>").addClass("mr-2").text(a.mime).appendTo(row);
        $("<a>").addClass("btn btn-default btn-xs mr-2").attr({href:url,download:"",rel:"noopener"}).text(__("Download")).appendTo(row);
        if(!/^(image|audio|video)\//.test(a.mime))continue;
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs").text(__("Preview")).appendTo(row).on("click",async function(){
          const control=$(this);control.prop("disabled",true);
          try{
            const response=await fetch(url,{credentials:"same-origin",cache:"no-store",redirect:"error"});
            if(!response.ok)throw new Error("Unavailable");
            const blob=await response.blob();
            if(closed||!document.contains(row[0])||!blob.size||blob.size>10*1024*1024)throw new Error("Unavailable");
            const src=URL.createObjectURL(new Blob([blob],{type:a.mime}));
            mediaUrls.push(src);
            const tag=a.mime.startsWith("image/")?"img":a.mime.startsWith("audio/")?"audio":"video";
            $("<"+tag+">").attr({src,controls:true,alt:__("Attachment preview")}).css({display:"block",maxWidth:"100%",maxHeight:"240px",marginTop:"8px"}).appendTo(row);
          }catch(e){control.prop("disabled",false);frappe.msgprint(__("Attachment unavailable or failed security checks."));}
        });
      }
    }
    const mediaUrls=[];
    async function refresh(){
      if(closed)return;
      if(busy){dirty=true;return;}
      busy=true;dirty=false;
      clearTimeout(timer);
      try{
        const data=await twilio("history",{merchant:item.merchant});
        if(closed)return;
        const nearBottom=list[0].scrollHeight-list[0].scrollTop-list[0].clientHeight<80;
        const oldTop=list[0].scrollTop;
        list.empty();
        for(const m of data.messages||[]){
          const row=$("<div>").addClass("border rounded p-2 mb-2").css({marginLeft:m.direction==="Sent"?"15%":"0",marginRight:m.direction==="Sent"?"0":"15%",background:m.direction==="Sent"?"var(--subtle-fg)":"transparent"}).appendTo(list);
          $("<small>").addClass("text-muted").text(m.direction+" · "+m.status+" · "+new Date(m.timestamp*1000).toLocaleString()).appendTo(row);
          $("<div>").css({whiteSpace:"pre-wrap",overflowWrap:"anywhere"}).text(m.body||"").appendTo(row);
        }
        if(nearBottom)list.scrollTop(list[0].scrollHeight);else list.scrollTop(oldTop);
        drawAttachments(data.attachments||[]);
        note.text(data.can_send?__("Customer service window open"):__("Reply unavailable: customer must message first, opt-out and permissions apply."));
        if(data.can_send)pane.enable_primary_action();else pane.disable_primary_action();
      }catch(e){note.text(__("Chat status unavailable"));pane.disable_primary_action();}
      finally{busy=false;if(!closed)timer=setTimeout(refresh,dirty?100:15000); }
    }
    pane.set_primary_action(__("Send"),async()=>{
      if(busy||closed)return;
      const body=(pane.get_value("reply")||"").trim();
      if(!body||body.length>1600||!window.crypto?.getRandomValues)return;
      busy=true;pane.disable_primary_action();
      try{
        const request_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
        const result=await twilio("send_text",{merchant:item.merchant,channel:"whatsapp",body,request_id});
        frappe.show_alert({message:__("Message status: ")+String(result.status||"unknown"),indicator:result.status==="accepted"?"green":"orange"});
        if(result.status==="accepted")pane.set_value("reply","");
      }catch(e){frappe.msgprint(__("Send not confirmed. Check history before retrying."));}
      finally{busy=false;refresh();}
    });
    activePilotRefresh=refresh;
    pane.$wrapper.on("hidden.bs.modal",()=>{closed=true;clearTimeout(timer);mediaUrls.forEach(url=>URL.revokeObjectURL(url));if(activePilotRefresh===refresh)activePilotRefresh=null;});
    pane.show();pane.disable_primary_action();refresh();
  }
  function makeButton(){
    if(document.getElementById("abenext-floating-whatsapp"))return;
    button=document.createElement("button");
    button.id="abenext-floating-whatsapp";button.type="button";button.className="abenext-float-button abenext-float-whatsapp";
    button.title=__("WhatsApp Inbox");button.setAttribute("aria-label",__("WhatsApp Inbox"));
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
    try{const data=await rpc("recent");let pilot={};try{pilot=await twilio("recent");}catch(e){}update({...data,allowed:data.allowed||pilot.allowed});}catch(e){}finally{busy=false;}
  }
  async function open(){
    try{
      const data=await rpc("recent");let pilot={};
      try{pilot=await twilio("recent");}catch(e){}
      update({...data,allowed:data.allowed||pilot.allowed});
      if(!data.allowed&&!pilot.allowed)return frappe.msgprint(__("WhatsApp access denied."));
      if(!data.enabled&&!pilot.allowed)return frappe.msgprint(__("WhatsApp chat is not configured."));
      if(dialog)dialog.hide();
      dialog=new frappe.ui.Dialog({title:__("WhatsApp Inbox"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"}]});
      const root=dialog.fields_dict.body.$wrapper;
      $("<p>").addClass("text-muted").text(__("Recent verified merchant conversations")).appendTo(root);
      if(pilot.allowed)$("<button>").attr("type","button").addClass("btn btn-default btn-block text-left mb-3").text(__("Twilio Test Chat")+" · "+pilot.merchant+" · "+pilot.recipient).appendTo(root).on("click",()=>{dialog.hide();pilotChat(pilot);});
      if(!(data.conversations||[]).length)$("<p>").text(__("No conversations available.")).appendTo(root);
      for(const item of data.conversations||[]){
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
    if(frappe.realtime?.on)frappe.realtime.on(chatEvent,event=>{
      if(activePilotRefresh)activePilotRefresh();
      if(event?.kind==="incoming"&&!activePilotRefresh){
        frappe.show_alert({message:__("New WhatsApp message"),indicator:"green"});
        poll();
      }
    });
  });
})();
