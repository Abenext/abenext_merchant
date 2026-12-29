(() => {
  "use strict";
  const api="abenext_merchant.support.whatsapp_desk.";
  let button, badge, busy=false, started=false, dialog;
  const rpc=(method,args={})=>frappe.call({method:api+method,args,type:"POST",quiet:true}).then(r=>r.message||{});
  const twilio=(method,args={})=>frappe.call({method:"abenext_merchant.support.twilio_whatsapp_chat."+method,args,type:"POST",quiet:true}).then(r=>r.message||{});
  const chatEvent="abenext_twilio_whatsapp_changed";
  let activePilotRefresh=null;
  async function pilotCalls(item){
    const pane=new frappe.ui.Dialog({title:__("WhatsApp Call History"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"}]});
    const root=pane.fields_dict.body.$wrapper;
    $("<button>").attr("type","button").addClass("btn btn-default btn-sm mb-2").text(__("Back to Inbox")).appendTo(root).on("click",()=>{pane.hide();open();});
    $("<div>").addClass("font-weight-bold mb-2").text(item.merchant+" · "+item.recipient).appendTo(root);
    const filters=$("<div>").addClass("d-flex flex-wrap mb-3").css("gap","6px").appendTo(root);
    const note=$("<div>").addClass("small text-muted mb-2").attr("role","status").appendTo(root);
    const list=$("<div>").css({maxHeight:"50vh",overflowY:"auto"}).appendTo(root);
    let filter="all",rows=[],closed=false,pending=false,dirty=false,timer;
    const buttons={};
    const labels={completed:["Answered","#15803d"],"no-answer":["Missed","#b91c1c"],busy:["Busy","#b45309"],failed:["Failed","#b91c1c"],canceled:["Canceled","#64748b"],initiated:["Pending outcome","#64748b"],ringing:["Ringing","#64748b"],"in-progress":["In progress","#15803d"]};
    const matches=(row,key)=>key==="all"||(key==="missed"?["no-answer","canceled"].includes(row.status):row.status===key);
    function draw(){
      list.empty();
      for(const [key,button] of Object.entries(buttons)){
        button.toggleClass("btn-primary",key===filter).toggleClass("btn-default",key!==filter).attr("aria-pressed",String(key===filter));
        button.text(__(button.data("label"))+" ("+rows.filter(r=>matches(r,key)).length+")");
      }
      const visible=rows.filter(row=>matches(row,filter));
      if(!visible.length){$("<p>").addClass("text-muted").text(__("No matching calls.")).appendTo(list);return;}
      for(const row of visible){
        const [label,color]=labels[row.status]||["Unknown","#64748b"];
        const card=$("<div>").addClass("border rounded p-3 mb-2 d-flex align-items-center").css("gap","12px").appendTo(list);
        $("<span>").css({color,fontSize:"22px"}).text(row.direction==="Outgoing"?"↗":"↙").appendTo(card);
        const copy=$("<div>").css({flex:1,minWidth:0,overflowWrap:"anywhere"}).appendTo(card);
        $("<strong>").text(item.recipient).appendTo(copy);
        $("<div>").css({color,fontWeight:600}).text(__(label)).appendTo(copy);
        $("<small>").addClass("text-muted d-block").text(__("Agent")+": "+(row.agent||"—")).appendTo(copy);
        $("<small>").addClass("text-muted d-block").text(new Date(row.timestamp*1000).toLocaleString()).appendTo(copy);
        const seconds=Number(row.duration);
        const duration=row.duration!=null&&Number.isFinite(seconds)&&seconds>=0?Math.floor(seconds/60)+":"+String(Math.floor(seconds%60)).padStart(2,"0"):"—";
        $("<strong>").text(duration).appendTo(card);
      }
    }
    for(const [key,label] of [["all","All Calls"],["completed","Answered"],["missed","Missed"],["busy","Busy"],["failed","Failed"]]){
      buttons[key]=$("<button>").attr("type","button").addClass("btn btn-sm").data("label",label).appendTo(filters).on("click",()=>{filter=key;draw();});
    }
    async function refresh(){
      if(closed)return;
      if(pending){dirty=true;return;}
      pending=true;dirty=false;clearTimeout(timer);
      try{
        const data=await twilio("history",{merchant:item.merchant,recipient:item.recipient});
        if(closed)return;
        rows=Array.isArray(data.calls)?data.calls:[];
        note.text(__("Latest 30 calls · provider outcome or pending verification"));
        draw();
      }catch(e){if(!closed){rows=[];draw();note.text(__("Call history unavailable."));}}
      finally{pending=false;if(!closed)timer=setTimeout(refresh,dirty?100:15000);}
    }
    $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Refresh")).appendTo(filters).on("click",refresh);
    activePilotRefresh=refresh;
    pane.$wrapper.on("hidden.bs.modal",()=>{closed=true;clearTimeout(timer);if(activePilotRefresh===refresh)activePilotRefresh=null;});
    pane.show();draw();refresh();
  }
  async function pilotChat(item){
    const pane=new frappe.ui.Dialog({title:__(item.live?"WhatsApp Chat":"WhatsApp Chat — Twilio Test"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"},{fieldname:"reply",label:__("Reply"),fieldtype:"Small Text"}]});
    const root=pane.fields_dict.body.$wrapper;
    $("<div>").addClass("font-weight-bold mb-2").text(item.merchant+" · "+item.recipient).appendTo(root);
    const note=$("<p>").addClass("text-muted").appendTo(root);
    const list=$("<div>").css({maxHeight:"48vh",overflowY:"auto"}).appendTo(root);
    const attachments=$("<div>").addClass("mt-2").appendTo(root);
    let busy=false,closed=false,timer,dirty=false,attachmentKey="";
    let canMedia=false,canRecord=false,selected=null,recording=null,stream=null,recordTimer=null,previewUrl=null,starting=false;
    const toolbar=$("<div>").addClass("d-flex flex-wrap mt-3 mb-2").css("gap","8px").appendTo(root);
    const preview=$("<div>").addClass("border rounded p-2 mb-2").hide().appendTo(root);
    const fileInput=$("<input>").attr({type:"file",accept:"image/jpeg,image/png,video/mp4,application/pdf,audio/ogg,audio/mpeg"}).hide().appendTo(toolbar);
    const attach=$("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Attach file")).appendTo(toolbar);
    const mic=$("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Record voice note")).appendTo(toolbar);
    const stop=$("<button>").attr("type","button").addClass("btn btn-danger btn-sm").text(__("Stop recording")).hide().appendTo(toolbar);
    const mediaSend=$("<button>").attr("type","button").addClass("btn btn-primary btn-sm").text(__("Send attachment")).hide().appendTo(toolbar);
    const cancel=$("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Cancel attachment")).hide().appendTo(toolbar);
    const mediaNote=$("<span>").addClass("small text-muted").appendTo(toolbar);
    function controls(){
      attach.prop("disabled",!canMedia||busy||starting||!!recording);
      mic.prop("disabled",!canRecord||busy||starting||!!recording||!!selected);
      stop.toggle(!!recording).prop("disabled",!recording||recording.state!=="recording");
      mediaSend.toggle(!!selected).prop("disabled",!canMedia||busy||!!recording);
      cancel.toggle(!!selected||!!recording||starting).prop("disabled",busy);
    }
    function releaseMic(){
      clearTimeout(recordTimer);
      if(stream)stream.getTracks().forEach(t=>t.stop());
      stream=null;
    }
    function clearSelection(){
      if(previewUrl)URL.revokeObjectURL(previewUrl);
      previewUrl=null;selected=null;preview.empty().hide();fileInput.val("");controls();
    }
    function choose(blob,voice){
      const mime=String(blob.type||"").split(";")[0];
      const allowed=["image/jpeg","image/png","video/mp4","application/pdf","audio/ogg","audio/mpeg"];
      if(!blob.size||blob.size>(voice?2:10)*1024*1024||(!voice&&!allowed.includes(mime))||(!voice&&mime.startsWith("image/")&&blob.size>5*1024*1024)){
        frappe.msgprint(__("Unsupported attachment or file too large."));return;
      }
      clearSelection();
      selected={blob,voice,id:Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("")};
      preview.show();
      $("<div>").text((voice?__("Voice note"):blob.name||mime)+" · "+Math.ceil(blob.size/1024)+" KB").appendTo(preview);
      if(/^(image|audio|video)\//.test(mime)){
        previewUrl=URL.createObjectURL(blob);
        const tag=mime.startsWith("image/")?"img":mime.startsWith("audio/")?"audio":"video";
        $("<"+tag+">").attr({src:previewUrl,controls:true}).css({display:"block",maxWidth:"100%",maxHeight:"180px"}).appendTo(preview);
      }
      controls();
    }
    attach.on("click",()=>{if(canMedia&&!busy)fileInput.trigger("click");});
    fileInput.on("change",()=>{const file=fileInput[0].files[0];if(file&&canMedia&&!busy)choose(file,false);});
    let recordingGeneration=0;
    mic.on("click",async()=>{
      if(!canRecord||busy||starting||recording||selected||closed)return;
      if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){frappe.msgprint(__("Microphone recording is unavailable in this browser."));return;}
      const generation=++recordingGeneration;
      starting=true;controls();
      try{
        const acquired=await navigator.mediaDevices.getUserMedia({audio:true});
        if(closed||generation!==recordingGeneration||!canRecord){acquired.getTracks().forEach(t=>t.stop());return;}
        stream=acquired;
        const mime=["audio/ogg;codecs=opus","audio/webm;codecs=opus","audio/mp4"].find(t=>MediaRecorder.isTypeSupported(t));
        if(!mime)throw new Error("Unsupported format");
        const recorder=new MediaRecorder(stream,{mimeType:mime,audioBitsPerSecond:24000});
        recording=recorder;
        const chunks=[];let size=0,discard=false;
        recorder.ondataavailable=e=>{
          if(e.data.size){size+=e.data.size;if(size>2*1024*1024){discard=true;if(recorder.state==="recording")recorder.stop();}else chunks.push(e.data);}
        };
        recorder.onerror=()=>{discard=true;releaseMic();recording=null;mediaNote.text(__("Recording failed"));controls();};
        recorder.onstop=()=>{
          releaseMic();recording=null;mediaNote.text("");
          if(!closed&&!discard&&generation===recordingGeneration&&canRecord)choose(new Blob(chunks,{type:recorder.mimeType}),true);
          controls();
        };
        recorder.start(1000);
        mediaNote.text(__("Recording — maximum 2 minutes"));
        recordTimer=setTimeout(()=>{if(recorder.state==="recording")recorder.stop();},120000);
      }catch(e){releaseMic();recording=null;frappe.msgprint(__("Microphone could not be started."));}
      finally{starting=false;controls();}
    });
    stop.on("click",()=>{if(recording?.state==="recording")recording.stop();});
    cancel.on("click",()=>{
      recordingGeneration++;
      if(recording?.state==="recording")recording.stop();
      releaseMic();clearSelection();
    });
    mediaSend.on("click",async()=>{
      if(!selected||!canMedia||busy||closed)return;
      busy=true;controls();pane.disable_primary_action();
      const pending=selected;
      try{
        const form=new FormData();
        form.append("merchant",item.merchant);
        form.append("recipient",item.recipient);
        form.append("request_id",pending.id);
        form.append("voice_note",pending.voice?"1":"0");
        form.append("file",pending.blob,pending.voice?"voice-note":pending.blob.name||"attachment");
        const response=await fetch("/api/method/abenext_merchant.support.twilio_whatsapp_chat.send_media",{
          method:"POST",credentials:"same-origin",redirect:"error",headers:{"X-Frappe-CSRF-Token":frappe.csrf_token},body:form});
        if(!response.ok)throw new Error("Send unconfirmed");
        const result=(await response.json()).message||{};
        frappe.show_alert({message:__("Attachment status: ")+String(result.status||"unknown"),indicator:result.status==="accepted"?"green":"orange"});
        if(result.status==="accepted"||result.status==="uncertain"||result.status==="sending")clearSelection();
      }catch(e){frappe.msgprint(__("Attachment send not confirmed. Check history before retrying; the same request ID is retained."));}
      finally{busy=false;controls();refresh();}
    });
    controls();
    function drawAttachments(items){
      const key=JSON.stringify(items);
      if(key===attachmentKey)return;
      attachmentKey=key;attachments.empty();
      if(!items.length)return;
      $("<h6>").text(__("Received attachments")).appendTo(attachments);
      for(const a of items){
        const url="/api/method/abenext_merchant.support.twilio_whatsapp_chat.download_media?"+new URLSearchParams({merchant:item.merchant,recipient:item.recipient,message_id:a.message_id,media_id:a.media_id});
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
        const data=await twilio("history",{merchant:item.merchant,recipient:item.recipient});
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
        canMedia=!!data.can_send_media;canRecord=!!data.can_record;controls();
        if(data.can_send)pane.enable_primary_action();else pane.disable_primary_action();
      }catch(e){canMedia=false;canRecord=false;controls();note.text(__("Chat status unavailable"));pane.disable_primary_action();}
      finally{busy=false;controls();if(!closed)timer=setTimeout(refresh,dirty?100:15000); }
    }
    pane.set_primary_action(__("Send"),async()=>{
      if(busy||closed)return;
      const body=(pane.get_value("reply")||"").trim();
      if(!body||body.length>1600||!window.crypto?.getRandomValues)return;
      busy=true;pane.disable_primary_action();
      try{
        const request_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
        const result=await twilio("send_text",{merchant:item.merchant,recipient:item.recipient,channel:"whatsapp",body,request_id});
        frappe.show_alert({message:__("Message status: ")+String(result.status||"unknown"),indicator:result.status==="accepted"?"green":"orange"});
        if(result.status==="accepted")pane.set_value("reply","");
      }catch(e){frappe.msgprint(__("Send not confirmed. Check history before retrying."));}
      finally{busy=false;refresh();}
    });
    activePilotRefresh=refresh;
    pane.$wrapper.on("hidden.bs.modal",()=>{closed=true;recordingGeneration++;if(recording?.state==="recording")recording.stop();releaseMic();clearSelection();clearTimeout(timer);mediaUrls.forEach(url=>URL.revokeObjectURL(url));if(activePilotRefresh===refresh)activePilotRefresh=null;});
    pane.show();pane.disable_primary_action();refresh();
  }
  function makeButton(){
    if(!document.body||document.getElementById("abenext-floating-whatsapp"))return;
    button=document.createElement("button");
    button.id="abenext-floating-whatsapp";button.type="button";button.className="abenext-float-button abenext-float-whatsapp";
    button.title=__("WhatsApp Inbox");button.setAttribute("aria-label",__("WhatsApp Inbox"));
    button.innerHTML='<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 11.7a8.5 8.5 0 0 1-12.7 7.4L3 20.5l1.4-4.7A8.5 8.5 0 1 1 20.5 11.7Z"/><path d="M8 8c0 4 4 8 8 8l1-2-3-1-1 1c-2-1-3-2-4-4l1-1-1-2Z"/></svg>';
    badge=document.createElement("span");badge.hidden=true;badge.style.cssText="position:absolute;top:-4px;right:-4px;background:#c62828;color:white;border-radius:12px;min-width:19px;padding:2px 4px;font-size:11px;font-weight:600";
    button.appendChild(badge);button.addEventListener("click",()=>open());document.body.appendChild(button);
  }
  function update(data){
    makeButton();
    if(!badge)return;
    badge.hidden=!data.allowed||!data.enabled||!data.unread;badge.textContent=data.allowed?(data.unread>99?"99+":String(data.unread||0)):"";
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
      if(!data.allowed&&!pilot.allowed)return frappe.msgprint(__("WhatsApp is not enabled for your user yet. Contact your System Manager for an authorized assignment."));
      if(!data.enabled&&!pilot.allowed)return frappe.msgprint(__("WhatsApp chat is not configured."));
      if(dialog)dialog.hide();
      dialog=new frappe.ui.Dialog({title:__("WhatsApp Inbox"),size:"large",fields:[{fieldname:"body",fieldtype:"HTML"}]});
      const root=dialog.fields_dict.body.$wrapper;
      $("<p>").addClass("text-muted").text(__("Recent verified merchant conversations")).appendTo(root);
      if(pilot.allowed&&pilot.live){
        if(!(pilot.conversations||[]).length)$("<p>").addClass("text-muted").text(__("No conversations yet. A registered merchant can message your WhatsApp business number to start a conversation.")).appendTo(root);
        for(const thread of pilot.conversations||[]){
          const item={...thread,live:true};
          const row=$("<div>").addClass("border rounded p-2 mb-2 d-flex align-items-center").css("gap","8px").appendTo(root);
          const chatButton=$("<button>").attr("type","button").addClass("btn btn-default text-left").css({flex:1,minWidth:0,overflowWrap:"anywhere"}).text((item.name||item.merchant)+" · "+item.recipient).appendTo(row);
          chatButton.on("click",()=>{dialog.hide();pilotChat(item);});
          $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Calls")).appendTo(row).on("click",()=>{dialog.hide();pilotCalls(item);});
        }
      }else if(pilot.allowed){
        $("<button>").attr("type","button").addClass("btn btn-default btn-block text-left mb-3").text(__("Twilio Test Chat")+" · "+pilot.merchant+" · "+pilot.recipient).appendTo(root).on("click",()=>{dialog.hide();pilotChat(pilot);});
        $("<button>").attr("type","button").addClass("btn btn-default btn-block text-left mb-3").text(__("WhatsApp Call History")).appendTo(root).on("click",()=>{dialog.hide();pilotCalls(pilot);});
      }
      if(!pilot.allowed&&!(data.conversations||[]).length)$("<p>").text(__("No conversations available.")).appendTo(root);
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
  function initialize(){
    if(started||!frappe.session?.user||frappe.session.user==="Guest"||!document.body)return;
    started=true;makeButton();poll();window.setInterval(poll,60000);
    if(frappe.realtime?.on)frappe.realtime.on(chatEvent,event=>{
      if(activePilotRefresh)activePilotRefresh();
      if(event?.kind==="incoming"&&!activePilotRefresh){
        frappe.show_alert({message:__("New WhatsApp message"),indicator:"green"});
        poll();
      }
    });
  }
  frappe.after_ajax(initialize);
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",initialize,{once:true});
  else initialize();
})();
