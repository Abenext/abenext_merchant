/* RingEX Embeddable, isolated in an official provider-origin iframe.
 * No adapter script, OAuth credentials or tokens in the ERP origin.
 * No automatic dial, no automatic recording or CRM data write. */
(function () {
    "use strict";
    if (window.abenextMerchantPhone) return;
    const ORIGIN="https://apps.ringcentral.com";
    const BASE=ORIGIN+"/integration/ringcentral-embeddable/latest/app.html";
    let root=null, panel=null, frame=null, launcher=null, status=null, choices=null, prepare=null;
    let frm=null, generation=0, loading=false, ready=false, loaded=false, client=null;
    let permittedNumbers=[];
    const icon='<svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 20 20 0 0 1-8.7-3.1 20 20 0 0 1-6-6A20 20 0 0 1 2 4.2 2 2 0 0 1 4 2h3a2 2 0 0 1 2 1.7l.6 3a2 2 0 0 1-.5 2.1l-1.3 1.3a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5l3 .6a2 2 0 0 1 1.8 2z"/></svg>';
    function currentForm(f) {
        if(!f||!f.doc||f.is_new()||f.is_dirty())return false;
        const r=frappe.get_route();
        return r&&r[0]==="Form"&&r[1]==="Master Data"&&r[2]===f.doc.name;
    }
    function clearTargets() {
        permittedNumbers=[];choices.empty();prepare.prop("disabled",true);
    }
    function resetContext() {
        generation++;frm=null;clearTargets();
        status.text(__("Open a saved Master Data record to prepare a customer number."));
    }
    function ensure() {
        if(root&&root.closest("body").length)return;
        root=$("<div>",{id:"merchant-rc-phone"}).appendTo(document.body);
        launcher=$("<button>",{type:"button",title:__("RingCentral"),"aria-label":__("Open RingCentral")})
            .html(icon).css({position:"fixed",right:"152px",bottom:"24px",zIndex:1035,width:"52px",height:"52px",
                border:0,borderRadius:"50%",color:"white",background:"#1765d1",boxShadow:"0 5px 22px #0003",
                display:"none",placeItems:"center",cursor:"pointer"}).appendTo(root);
        panel=$("<section>",{role:"dialog","aria-label":__("RingCentral phone")}).css({
            position:"fixed",right:"24px",bottom:"88px",width:"min(430px,calc(100vw - 32px))",
            height:"min(720px,calc(100dvh - 105px))",zIndex:1036,background:"var(--card-bg,#fff)",
            color:"var(--text-color,#162534)",border:"1px solid var(--border-color,#ddd)",
            borderRadius:"14px",boxShadow:"0 16px 60px #0004",overflow:"hidden",display:"none",
            flexDirection:"column"}).appendTo(root);
        const head=$("<div>").css({display:"flex",alignItems:"center",gap:"10px",padding:"12px 14px",
            color:"white",background:"#1859b5"}).appendTo(panel);
        $("<span>").html(icon).appendTo(head);
        $("<strong>").text("RingCentral").css("flex",1).appendTo(head);
        $("<button>",{type:"button","aria-label":__("Minimize RingCentral")}).text("−")
            .css({border:0,color:"white",background:"transparent",fontSize:"24px"}).appendTo(head)
            .on("click",()=>panel.hide()); // Keep the phone alive across Desk routes.
        const context=$("<div>").css({padding:"10px 12px",borderBottom:"1px solid var(--border-color,#ddd)"}).appendTo(panel);
        status=$("<div>",{role:"status"}).addClass("small text-muted").css({marginBottom:"8px",overflowWrap:"anywhere"}).appendTo(context);
        const controls=$("<div>").css({display:"flex",gap:"8px"}).appendTo(context);
        choices=$("<select>",{class:"form-control input-sm","aria-label":__("Registered customer number")})
            .css({flex:1,minWidth:0}).appendTo(controls);
        prepare=$("<button>",{type:"button",class:"btn btn-primary btn-sm"}).text(__("Prepare dial"))
            .prop("disabled",true).appendTo(controls);
        const frameHost=$("<div>").css({flex:1,minHeight:0,position:"relative"}).appendTo(panel);
        panel.data("frame-host",frameHost);
        launcher.on("click",function(){open(currentForm(frm)?frm:null);});
        prepare.on("click",function(){
            if(!currentForm(frm)||!ready||!loaded||!frame||!frame.contentWindow)return;
            const number=choices.val();
            if(!permittedNumbers.includes(number))return;
            // Never auto-dial. The agent must click Call in the provider phone.
            frame.contentWindow.postMessage({type:"rc-adapter-new-call",phoneNumber:number,toCall:false},ORIGIN);
            status.text(__("Number sent to the dialer. Review it and press Call in RingCentral."));
        });
        setInterval(function(){
            if(frm&&!currentForm(frm))resetContext();
            if(!frm&&!frame)launcher.hide();
        },500);
    }
    function refreshTargets(f) {
        clearTargets();
        if(!currentForm(f)){resetContext();return;}
        frm=f;
        const token=++generation;
        status.text(__("Loading registered phone numbers…"));
        frappe.call({method:"abenext_merchant.support.ringcentral_api.merchant_numbers",type:"POST",
            args:{merchant:f.doc.name},quiet:true,
            callback:function(r){
                if(token!==generation||!currentForm(f))return;
                clearTargets();
                const data=r.message;
                if(r.exc||!data||data.merchant!==f.doc.name){status.text(__("Customer number unavailable."));return;}
                for(const row of (data.numbers||[])){
                    if(!/^\+[1-9]\d{7,14}$/.test(row.number))continue;
                    permittedNumbers.push(row.number);
                    $("<option>").val(row.number).text(__(row.label)+" · "+row.number).appendTo(choices);
                }
                status.text(permittedNumbers.length?__("Choose a customer number. Sign in to RingCentral to call."):
                    __("Save an international phone number with country code and + in Master Data."));
                prepare.prop("disabled",!(loaded&&ready&&permittedNumbers.length));
            },
            error:function(){if(token===generation){clearTargets();status.text(__("Customer numbers could not be loaded."));}}
        });
    }
    function startFrame(cfg) {
        if(frame)return;
        client=cfg.client_id;
        const u=new URL(BASE);
        u.searchParams.set("clientId",client);
        u.searchParams.set("appServer","https://platform.ringcentral.com");
        frame=document.createElement("iframe");
        frame.title="RingCentral official web phone";
        frame.allow="microphone "+ORIGIN+"; autoplay "+ORIGIN;
        frame.referrerPolicy="no-referrer";
        frame.style.cssText="border:0;width:100%;height:100%;display:block;";
        frame.addEventListener("load",function(){loaded=true;prepare.prop("disabled",!(ready&&permittedNumbers.length));});
        frame.src=u.href;
        panel.data("frame-host")[0].appendChild(frame);
    }
    function open(f) {
        ensure();panel.css("display","flex");launcher.css("display","grid");
        if(currentForm(f))frm=f;
        else resetContext();
        if(loading)return;
        loading=true;
        clearTargets();status.text(__("Checking RingCentral configuration…"));
        frappe.call({method:"abenext_merchant.support.ringcentral_api.config",type:"GET",quiet:true,
            callback:function(r){
                loading=false;
                const cfg=r.message;
                ready=!!(!r.exc&&cfg&&cfg.enabled&&cfg.configured&&/^[A-Za-z0-9_-]{8,128}$/.test(cfg.client_id));
                if(!ready){status.text(__("RingCentral is not configured or enabled. Contact your administrator."));return;}
                if(frame&&client!==cfg.client_id){ready=false;status.text(__("Configuration changed. Finish active calls, sign out and reload CRM."));return;}
                startFrame(cfg);
                if(currentForm(frm))refreshTargets(frm);
                else resetContext();
            },
            error:function(){loading=false;ready=false;status.text(__("RingCentral configuration unavailable."));}
        });
    }
    window.abenextMerchantPhone={
        mount:function(f){if(!currentForm(f))return;ensure();if(frm!==f)resetContext();frm=f;launcher.css("display","grid");},
        open:open
    };
})();