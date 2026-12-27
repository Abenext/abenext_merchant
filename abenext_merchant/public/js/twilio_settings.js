(() => {
  "use strict";
  const prefix="abenext_merchant.support.twilio_settings.";
  const rpc=(method,args={})=>frappe.call({method:prefix+method,args,type:"POST",freeze:true}).then(r=>r.message||{});
  const field=(fieldname,label,fieldtype="Data",extra={})=>({fieldname,label:__(label),fieldtype,...extra});
  function editor(title,fields,method,done){
    const d=new frappe.ui.Dialog({title:__(title),fields,primary_action_label:__("Verify & Save"),primary_action:async values=>{
      try{
        await rpc(method,values);
        for(const f of fields)if(f.fieldtype==="Password")d.set_value(f.fieldname,"");
        d.hide();frappe.show_alert({message:__("Configuration saved"),indicator:"green"});done();
      }catch(e){frappe.msgprint(__("Configuration not saved. Check the details and permissions."));}
    }});
    d.$wrapper.on("hidden.bs.modal",()=>{for(const f of fields)if(f.fieldtype==="Password")d.set_value(f.fieldname,"");});
    d.show();
  }
  frappe.ui.form.on("Abenext Call Center Settings",{
    refresh(frm){
      if(!frappe.user.has_role("System Manager")&&frappe.session.user!=="Administrator")return;
      const group=__("Twilio Configuration");
      const update=()=>rpc("status").then(s=>{
        const lines=[
          __("Account: ")+(s.account_configured?__("Configured"):__("Not configured")),
          __("Calling: ")+(s.voice_enabled?__("Enabled (check live status)"):__("Disabled")),
          __("Live calls: ")+(s.live_calls?__("Enabled"):__("Disabled")),
          __("Twilio WhatsApp: ")+(s.whatsapp_configured?__("Settings saved"):__("Not configured"))+" — "+__("Messaging transport not implemented"),
          __("Incoming webhook: ")+s.incoming_url,__("Outgoing webhook: ")+s.outgoing_url
        ];
        const body=document.createElement("div");
        for(const line of lines){const p=document.createElement("p");p.textContent=line;body.appendChild(p);}
        frappe.msgprint({title:__("Twilio Connection Status"),message:body.innerHTML});
      });
      frm.add_custom_button(__("Account & Number"),()=>editor("Twilio Account",[
        field("account_sid","Account SID","Data",{reqd:1}),
        field("auth_token","Auth Token","Password",{reqd:1}),
        field("phone_number_sid","Phone Number SID (PN...)","Data",{reqd:1}),
        field("business_number","Business Number","Data",{reqd:1})
      ],"save_account",update),group);
      frm.add_custom_button(__("Calling & Agent"),()=>editor("Twilio Calling",[
        field("api_key_sid","API Key SID","Data",{reqd:1}),
        field("api_key_secret","API Key Secret","Password",{reqd:1}),
        field("application_sid","TwiML App SID","Data",{reqd:1}),
        field("agent_user","Agent","Link",{options:"User",reqd:1}),
        field("test_destination","Authorized Test Phone Number","Data",{reqd:1}),
        field("incoming","Incoming Calls","Check",{default:1}),
        field("outgoing","Outgoing Calls","Check",{default:1})
      ],"save_voice",update),group);
      frm.add_custom_button(__("WhatsApp Settings"),()=>editor("Twilio WhatsApp (configuration only)",[
        field("number","WhatsApp Business Number","Data",{reqd:1}),
        field("messaging_service_sid","Messaging Service SID (optional)")
      ],"save_whatsapp",update),group);
      frm.add_custom_button(__("Connection Status"),update,group);
      frm.add_custom_button(__("Enable Test Calling"),()=>frappe.confirm(__("Enable calling only to the authorized test number?"),()=>rpc("enable_test_voice").then(update)),group);
      frm.add_custom_button(__("Disable Calling"),()=>frappe.confirm(__("Disable voice access? Ensure no calls are active."),()=>rpc("disable_voice").then(update)),group);
    }
  });
})();
