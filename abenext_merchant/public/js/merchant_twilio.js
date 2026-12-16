/* One opt-in persistent test phone; no auto-answer or auto-send. */
(function(){
    "use strict";
    if(window.abenextTwilioPilot)return;
    const api="abenext_merchant.support.twilio_api.";
    let root,panel,status,context,numberLabel,historyBox,body,channel,enable,callButton,answer,reject,mute,hangup,send,task,record;
    let frm=null,merchantName=null,device=null,active=null,connected=false,registered=false,busy=false,ready={},epoch=0,refreshing=false,sendBusy=false,callStart=0;
    let lastRequest=null, recording=null,recordBusy=false;
    const phone='<svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 20 20 0 0 1-8.7-3.1 20 20 0 0 1-6-6A20 20 0 0 1 2 4.2 2 2 0 0 1 4 2h3a2 2 0 0 1 2 1.7l.6 3a2 2 0 0 1-.5 2.1l-1.3 1.3a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5l3 .6a2 2 0 0 1 1.8 2z"/></svg>';
    const rpc=(name,args={},type="POST")=>new Promise((resolve,rejectPromise)=>frappe.call({method:api+name,args,type,
        callback:r=>r.exc?rejectPromise(Error("Request failed")):resolve(r.message||{}),error:()=>rejectPromise(Error("Request failed"))}));
    const current=()=>{const r=frappe.get_route();return !!(frm&&frm.doc&&!frm.is_new()&&!frm.is_dirty()&&r&&r[0]==="Form"&&r[1]==="Master Data"&&r[2]===frm.doc.name&&frm.doc.name===merchantName);};
    const say=t=>status.text(__(t));
    function buttons(){
        const matched=current()&&ready.matched;
        enable.prop("disabled",busy||!!active||(!device&&!ready.voice));
        enable.text(device?__("Disable phone"):__("Enable phone"));
        callButton.prop("disabled",!matched||!ready.voice||!registered||!!active||busy);
        answer.prop("disabled",!active||connected||active.direction!=="INCOMING"||busy);
        reject.prop("disabled",!active||connected||active.direction!=="INCOMING"||busy);
        mute.prop("disabled",!active||!connected);
        hangup.prop("disabled",!active);
        record.prop("disabled",recordBusy||!current()||!ready.matched||!connected||(!recording&&!ready.recording)||!!(recording&&recording.status!=="recording"));
        record.text(recording?__("Stop recording"):__("Start recording"));
        task.prop("disabled",!matched||!!active||busy);
        if(!matched)send.prop("disabled",true);
    }
    function bindCall(call){
        active=call;connected=false;callStart=0;recording=null;
        mute.text(__("Mute"));buttons();
        const finished=()=>{if(active!==call)return;active=null;connected=false;busy=false;callStart=0;recording=null;say("Call ended");buttons();refresh();};
        call.on("accept",()=>{if(active!==call)return;connected=true;busy=false;callStart=Date.now();say("Connected");buttons();});
        ["disconnect","cancel","reject"].forEach(e=>call.on(e,finished));
        call.on("error",()=>{if(active!==call)return;say("Call error — use End Call if still connected");buttons();});
    }
    function dispose(){
        const d=device;device=null;registered=false;active=null;connected=false;busy=false;callStart=0;
        if(d){try{d.destroy();}catch(e){}}
        if(root)buttons();
    }
    async function sdk(){
        if(window.Twilio&&window.Twilio.Device)return;
        await new Promise((resolve,rejectPromise)=>{
            const tag=document.createElement("script");
            tag.src="/assets/abenext_merchant/js/twilio-voice-sdk.min.js";
            tag.onload=resolve;tag.onerror=()=>{tag.remove();rejectPromise(Error("SDK missing"));};
            document.head.appendChild(tag);
        });
        if(!window.Twilio||!window.Twilio.Device)throw Error("SDK unavailable");
    }
    async function toggleDevice(){
        if(busy||active)return;
        if(device){dispose();say("Phone disabled");return;}
        busy=true;buttons();
        try{
            if(!window.isSecureContext)throw Error("HTTPS required");
            await sdk();
            const token=await rpc("voice_token");
            const d=new window.Twilio.Device(token.token,{closeProtection:true,allowIncomingWhileBusy:false});
            device=d;
            d.on("registered",()=>{if(device!==d)return;registered=true;busy=false;say("Phone online");buttons();});
            d.on("unregistered",()=>{if(device!==d)return;registered=false;busy=false;say("Phone offline");buttons();});
            d.on("error",()=>{if(device!==d)return;registered=false;busy=false;say("Phone error — disable and enable again");buttons();});
            d.on("tokenWillExpire",async()=>{if(device!==d)return;try{const r=await rpc("voice_token");if(device===d)d.updateToken(r.token);}catch(e){if(device===d){registered=false;say("Phone authorization expired");buttons();if(!active)dispose();}}});
            d.on("incoming",call=>{
                if(device!==d||active||busy){call.reject();return;}
                bindCall(call);panel.css("display","flex");
                say("Incoming test call — "+String(call.parameters.From||"Unknown number"));
                // Never automatically answer.
            });
            await d.register();
        }catch(e){dispose();say("Phone setup failed. Check SDK, credentials and microphone permissions.");}
        finally{busy=false;buttons();}
    }
    async function dial(){
        if(!current()||!ready.matched||!registered||!device||busy||active)return;
        const name=frm.doc.name;
        if(!window.confirm(__("Call the registered test customer?")))return;
        busy=true;buttons();
        const d=device;
        try{
            const r=await rpc("prepare_call",{merchant:name});
            if(device!==d||!current()||frm.doc.name!==name)throw Error("Context changed");
            const c=await d.connect({params:{Ticket:r.ticket}});
            if(device!==d){c.disconnect();return;}
            bindCall(c);
            if(c.status()==="open"){connected=true;callStart=Date.now();say("Connected");}
            else say("Calling…");
        }catch(e){say("Call not confirmed — check provider call log before retrying.");}
        finally{busy=false;buttons();}
    }
    async function recordingAction(){
        if(recordBusy||!current()||!ready.matched||!active||!connected)return;
        const name=frm.doc.name,call=active;
        if(!recording&&!window.confirm(__("Have all participants explicitly consented to recording this call? Recording may incur charges.")))return;
        recordBusy=true;buttons();
        try{
            if(recording){
                const r=await rpc("stop_recording",{merchant:name,call_sid:recording.call_sid});
                if(active===call){recording=null;say("Recording stop: "+String(r.status));if(r.status!=="stopped")recording={status:"uncertain"};}
            }else{
                const sid=String(call.parameters.CallSid||"");
                if(!/^CA[0-9a-f]{32}$/i.test(sid))throw Error("Call SID unavailable");
                const r=await rpc("start_recording",{merchant:name,call_sid:sid,consent:1});
                if(active===call){recording=r;say("Recording: "+String(r.status));}
            }
        }catch(e){if(active===call){recording={status:"uncertain"};say("Recording outcome not confirmed — review Twilio Console.");}}
        finally{recordBusy=false;buttons();refresh();}
    }
    async function noteDialog(row,name){
        if(!current()||frm.doc.name!==name)return;
        const d=new frappe.ui.Dialog({title:__("Call Notes"),
            fields:[{fieldname:"note",fieldtype:"Small Text",label:__("Notes"),default:row.note||""}],
            primary_action_label:__("Save"),primary_action:async values=>{
                if(!current()||frm.doc.name!==name){d.hide();return;}
                d.get_primary_btn().prop("disabled",true);
                try{await rpc("save_call_note",{merchant:name,call_sid:row.id,note:values.note||""});d.hide();refresh();}
                catch(e){frappe.msgprint(__("Could not save call notes."));d.get_primary_btn().prop("disabled",false);}
            }});
        d.show();
    }
    async function refresh(){
        if(!root||refreshing)return;
        refreshing=true;
        const mark=epoch,name=current()?frm.doc.name:null;
        try{
            const data=await rpc("readiness",{merchant:name||""},"GET");
            if(mark!==epoch)return;
            ready=data;buttons();
            if(!data.authorized){if(device&&!active)dispose();historyBox.text(__("Twilio pilot not configured for this user."));return;}
            if(!name||!data.matched){context.text(__("Open the registered test merchant to view history."));numberLabel.empty();historyBox.empty();send.prop("disabled",true);return;}
            context.text(name);numberLabel.text(data.number||"");
            const c=channel.val();
            if(!data[c]){historyBox.text(__("Selected channel is disabled."));send.prop("disabled",true);return;}
            const r=await rpc("history",{merchant:name,channel:c},"GET");
            if(mark!==epoch||!current()||frm.doc.name!==name||channel.val()!==c)return;
            historyBox.empty();
            for(const row of r.messages||[]){
                const item=$("<div>").css({padding:"9px",margin:"5px 0",borderRadius:"8px",background:"var(--control-bg,#eef2f6)"}).appendTo(historyBox);
                $("<div>").addClass("small text-muted").text(row.direction+" · "+new Date(row.timestamp*1000).toLocaleString()+" · "+row.status).appendTo(item);
                $("<div>").css({whiteSpace:"pre-wrap",overflowWrap:"anywhere"}).text(row.body).appendTo(item);
            }
            if((r.attachments||[]).length){
                $("<strong>").text(__("Received Attachments")).appendTo(historyBox);
                for(const row of r.attachments){
                    const link="/api/method/"+api+"download_media?"+new URLSearchParams({
                        merchant:name,channel:c,message_id:row.message_id,media_id:row.media_id}).toString();
                    $("<a>",{href:link,download:"attachment",rel:"noopener"}).addClass("d-block small")
                        .text(__("Download attachment")+" · "+row.mime).appendTo(historyBox);
                }
            }
            const suggestion=r.support_suggestion||{};
            if(suggestion.reply||suggestion.task_subject){
                const card=$("<div>").css({padding:"10px",margin:"8px 0",border:"1px solid var(--border-color)",borderRadius:"8px"}).appendTo(historyBox);
                $("<strong>").text(__("Support suggestion · review first")).appendTo(card);
                if(suggestion.reply){
                    $("<div>").css({whiteSpace:"pre-wrap",margin:"6px 0"}).text(suggestion.reply).appendTo(card);
                    $("<button>",{type:"button",class:"btn btn-default btn-xs"}).text(__("Use reply")).on("click",()=>{
                        if(current()&&frm.doc.name===name&&channel.val()===c&&r.can_send&&!sendBusy)body.val(suggestion.reply).focus();
                    }).appendTo(card);
                }
                if(suggestion.task_subject){
                    $("<button>",{type:"button",class:"btn btn-default btn-xs"}).text(__("Draft support task")).on("click",async function(){
                        if(!current()||frm.doc.name!==name||channel.val()!==c)return;
                        const button=$(this).prop("disabled",true);
                        try{
                            const values=await rpc("support_task_draft",{merchant:name,message_id:suggestion.message_id});
                            if(current()&&frm.doc.name===name&&channel.val()===c)
                                frappe.new_doc("Merchant Follow Up Task",values);
                        }catch(e){frappe.msgprint(__("Support task draft unavailable."));}
                        finally{button.prop("disabled",false);}
                    }).appendTo(card);
                }
            }
            if((r.support_tasks||[]).length){
                $("<strong>").text(__("Automatic Support Tasks")).appendTo(historyBox);
                for(const item of r.support_tasks){
                    $("<div>").addClass("small").css({padding:"6px 0"}).text(item.subject+" · "+item.state).appendTo(historyBox);
                }
            }
            $("<strong>").text(__("Call History")).appendTo(historyBox);
            for(const row of r.calls||[]){
                const item=$("<div>").addClass("small").css({padding:"7px 0",borderBottom:"1px solid var(--border-color)"}).appendTo(historyBox);
                $("<div>").text(row.direction+" · "+row.status+" · "+(row.duration==null?"—":row.duration+"s")+" · "+new Date(row.timestamp*1000).toLocaleString()).appendTo(item);
                if(row.note)$("<div>").css({whiteSpace:"pre-wrap",overflowWrap:"anywhere"}).text(row.note).appendTo(item);
                if(row.recording&&row.recording!=="not_started")$("<div>").addClass("text-muted").text("Recording: "+row.recording).appendTo(item);
                if(row.id&&ready.voice)$("<button>",{type:"button",class:"btn btn-default btn-xs"}).text(__("Notes")).on("click",()=>noteDialog(row,name)).appendTo(item);
                if(row.id&&["recording","stopped"].includes(row.recording)&&["completed","busy","failed","no-answer","canceled"].includes(row.status)&&ready.recording_playback){
                    const link="/api/method/"+api+"recording_download?"+new URLSearchParams({merchant:name,call_sid:row.id}).toString();
                    $("<a>",{href:link,download:"call-recording.mp3",rel:"noopener"}).addClass("btn btn-default btn-xs").text(__("Download recording")).appendTo(item);
                }
            }
            send.prop("disabled",sendBusy||!r.can_send||c==="voice");
        }catch(e){if(mark===epoch){historyBox.text(__("Communication data unavailable."));send.prop("disabled",true);}}
        finally{refreshing=false;}
    }
    function requestId(){
        return Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    }
    async function sendText(){
        if(sendBusy||!current()||!ready.matched||send.prop("disabled"))return;
        const name=frm.doc.name,c=channel.val(),text=body.val();
        if(!text.trim()||text.length>1600||!window.confirm(__("Send this test message?")))return;
        const key=JSON.stringify([name,c,text]);
        if(!lastRequest||lastRequest.key!==key)lastRequest={key,id:requestId()};
        sendBusy=true;send.prop("disabled",true);
        try{
            const r=await rpc("send_text",{merchant:name,channel:c,body:text,request_id:lastRequest.id});
            say("Message: "+String(r.status));
            if(r.status==="accepted"&&current()&&frm.doc.name===name&&channel.val()===c&&body.val()===text){body.val("");lastRequest=null;}
        }catch(e){say("Message outcome not confirmed. Do not resend before review.");}
        finally{sendBusy=false;refresh();}
    }
    function build(){
        if(root)return;
        root=$("<div>",{id:"merchant-twilio-launcher"}).appendTo(document.body);
        const launch=$("<button>",{type:"button",title:"Twilio","aria-label":"Open Twilio"}).html(phone).css({
            position:"fixed",right:"152px",bottom:"24px",width:"52px",height:"52px",border:0,borderRadius:"50%",
            background:"#185acb",color:"white",zIndex:1035,boxShadow:"0 5px 22px #0003"}).appendTo(root);
        panel=$("<section>",{role:"dialog","aria-label":"Twilio Merchant Communication"}).css({
            position:"fixed",right:"24px",bottom:"88px",width:"min(550px,calc(100vw - 32px))",
            height:"min(690px,calc(100dvh - 105px))",zIndex:1036,background:"var(--card-bg,#fff)",color:"var(--text-color)",
            border:"1px solid var(--border-color)",borderRadius:"14px",boxShadow:"0 16px 60px #0004",overflow:"hidden",
            display:"none",flexDirection:"column"}).appendTo(root);
        const header=$("<div>").css({display:"flex",alignItems:"center",gap:"10px",padding:"12px 14px",background:"#174ea6",color:"white"}).appendTo(panel);
        $("<span>").html(phone).appendTo(header);$("<strong>").text("AriPay · Twilio").css("flex",1).appendTo(header);
        $("<button>",{type:"button","aria-label":"Minimize"}).text("−").css({border:0,background:"transparent",color:"white",fontSize:"24px"}).on("click",()=>panel.hide()).appendTo(header);
        const section=$("<div>").css({padding:"12px",borderBottom:"1px solid var(--border-color)"}).appendTo(panel);
        context=$("<strong>").appendTo(section);numberLabel=$("<div>").addClass("small text-muted").appendTo(section);
        status=$("<div>",{role:"status"}).addClass("small").css({padding:"8px 0",overflowWrap:"anywhere"}).text(__("Phone disabled")).appendTo(section);
        const controls=$("<div>").css({display:"flex",flexWrap:"wrap",gap:"6px"}).appendTo(section);
        const btn=(label,fn,css="btn-default")=>$("<button>",{type:"button",class:"btn btn-sm "+css}).text(__(label)).prop("disabled",true).on("click",fn).appendTo(controls);
        enable=btn("Enable phone",toggleDevice);callButton=btn("Call",dial,"btn-primary");
        answer=btn("Answer",()=>{if(active&&!connected&&!busy){busy=true;buttons();try{active.accept();}catch(e){busy=false;buttons();say("Could not answer");}}},"btn-primary");
        reject=btn("Reject",()=>{if(active&&!connected){try{active.reject();}catch(e){say("Reject not confirmed");}}});
        mute=btn("Mute",()=>{if(active&&connected){const value=!active.isMuted();active.mute(value);mute.text(value?__("Unmute"):__("Mute"));}});
        hangup=btn("End Call",()=>{if(active){try{active.disconnect();}catch(e){say("Disconnect not confirmed");}}},"btn-danger");
        record=btn("Start recording",recordingAction);
        task=btn("Follow Up Task",()=>{if(current()&&ready.matched&&!active){frappe.new_doc("Merchant Follow Up Task",{master_data:frm.doc.name,mid_number:frm.doc.mid_number});}});
        channel=$("<select>",{class:"form-control input-sm","aria-label":"Channel"}).css({marginTop:"10px"}).appendTo(section);
        [["voice","Calls"],["whatsapp","WhatsApp"],["sms","SMS"]].forEach(([v,t])=>$("<option>").val(v).text(t).appendTo(channel));
        channel.on("change",()=>{epoch++;send.prop("disabled",true);body.val("");refresh();});
        historyBox=$("<div>").css({flex:1,minHeight:0,overflow:"auto",padding:"12px"}).appendTo(panel);
        const composer=$("<div>").css({display:"flex",gap:"8px",padding:"10px",borderTop:"1px solid var(--border-color)"}).appendTo(panel);
        body=$("<textarea>",{class:"form-control",placeholder:__("Test message"),maxlength:1600,rows:2}).css({flex:1,minWidth:0}).appendTo(composer);
        send=$("<button>",{type:"button",class:"btn btn-primary btn-sm"}).text(__("Send")).prop("disabled",true).on("click",sendText).appendTo(composer);
        launch.on("click",()=>{panel.css("display","flex");refresh();});
        setInterval(()=>{
            if(frm&&!current()){frm=null;merchantName=null;epoch++;ready.matched=false;buttons();historyBox.empty();context.empty();numberLabel.empty();body.val("");}
            launch.toggle(!!frm||!!device||!!active);
            if(connected&&callStart)status.text(__("Connected")+" · "+Math.floor((Date.now()-callStart)/1000)+"s");
            if(panel.is(":visible")&&!document.hidden)refresh();
        },3000);
        window.addEventListener("pagehide",dispose);
    }
    function mount(f){if(f.is_new())return;build();if(frm!==f||merchantName!==f.doc.name){frm=f;merchantName=f.doc.name;epoch++;ready={};body.val("");historyBox.empty();buttons();}refresh();}
    window.abenextTwilioPilot={mount};
    frappe.ui.form.on("Master Data",{refresh:function(f){
        if(f.is_new())return;
        mount(f);
        f.add_custom_button(__("Twilio"),()=>{if(!f.is_dirty()){mount(f);panel.css("display","flex");refresh();}else frappe.msgprint(__("Save Master Data first."));});
    }});
})();