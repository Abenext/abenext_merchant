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

  async function assignmentPanel(kind){
    const data=await rpc("assignments");
    const isAgent=kind==="agents";
    const d=new frappe.ui.Dialog({title:__(isAgent?"Agent Assignment":"Calling Numbers"),size:"extra-large",fields:[{fieldname:"content",fieldtype:"HTML"}]});
    const root=d.fields_dict.content.$wrapper;
    $("<p>").addClass("text-muted").text(data.voice_enabled?__("Calling is enabled. Finish active calls and disable calling before editing."):__("Configure credentials once, then manage assignments here.")).appendTo(root);
    const refresh=()=>{d.hide();assignmentPanel(kind).catch(()=>frappe.msgprint(__("Unable to reload assignments.")));};
    const edit=(item)=>{
      if(isAgent){
        if(!data.numbers.length)return frappe.msgprint(__("Configure a calling number first."));
        const fields=[field("user","ERP User","Link",{options:"User",reqd:1,default:item?.user||"",read_only:!!item}),
          field("enabled","Enabled","Check",{default:item?Number(item.enabled):1}),
          field("incoming","Incoming Calls","Check",{default:item?Number(item.incoming):1}),
          field("outgoing","Outgoing Calls","Check",{default:item?Number(item.outgoing):1}),
          field("numbers_label","Assigned Calling Numbers","Section Break")];
        data.numbers.forEach((n,i)=>fields.push(field("number_"+i,n.number,"Check",{default:item?Number(item.numbers.includes(n.number)):Number(n.primary)})));
        const a=new frappe.ui.Dialog({title:__(item?"Edit Agent":"Add Agent"),fields,primary_action_label:__("Save Assignment"),primary_action:async v=>{
          const numbers=data.numbers.filter((n,i)=>v["number_"+i]).map(n=>n.number);
          try{await rpc("save_agent",{user:v.user,enabled:v.enabled,incoming:v.incoming,outgoing:v.outgoing,numbers:JSON.stringify(numbers)});a.hide();refresh();}catch(e){}
        }});a.show();
      }else{
        editor(item?"Edit Calling Number":"Add Calling Number",[
          field("number","Calling Number","Data",{reqd:1,default:item?.number||"",read_only:!!item}),
          field("phone_sid","Phone Number SID (PN...)","Data",{reqd:1,default:item?.phone_sid||""})
        ],"save_number",refresh);
      }
    };
    const table=$("<table>").addClass("table table-bordered table-hover").appendTo($("<div>").addClass("table-responsive").appendTo(root));
    const head=$("<tr>").appendTo($("<thead>").appendTo(table));
    for(const title of (isAgent?["ERP User","Assigned Numbers","Incoming","Outgoing","Enabled","Actions"]:["Calling Number","Phone Number SID","Type","Actions"]))$("<th>").text(__(title)).appendTo(head);
    const body=$("<tbody>").appendTo(table);
    const rows=isAgent?data.agents:data.numbers;
    const yes=x=>x?__("Yes"):__("No");
    for(const item of rows){
      const row=$("<tr>").appendTo(body);
      const values=isAgent?[item.user,item.numbers.join(", "),yes(item.incoming),yes(item.outgoing),yes(item.enabled)]:[item.number,item.phone_sid,item.primary?__("Primary"):__("Additional")];
      values.forEach(v=>$("<td>").text(v).appendTo(row));
      const actions=$("<td>").appendTo(row);
      if(!data.voice_enabled&&(isAgent||!item.primary)){
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs mr-2").text(__("Edit")).appendTo(actions).on("click",()=>edit(item));
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs").text(__("Remove")).appendTo(actions).on("click",()=>frappe.confirm(__("Remove this assignment?"),async()=>{
          try{await rpc(isAgent?"remove_agent":"remove_number",isAgent?{user:item.user}:{number:item.number});refresh();}catch(e){}
        }));
      }
    }
    if(!rows.length)$("<p>").addClass("text-muted").text(__("No records yet.")).appendTo(root);
    if(!data.voice_enabled&&data.voice_configured)d.set_primary_action(__(isAgent?"Add Agent":"Add Calling Number"),()=>edit());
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
      frm.add_custom_button(__("Calling Credentials"),()=>editor("Twilio Calling",[
        field("api_key_sid","API Key SID","Data",{reqd:1}),
        field("api_key_secret","API Key Secret","Password",{reqd:1}),
        field("application_sid","TwiML App SID","Data",{reqd:1}),
        field("test_destination","Authorized Test Phone Number","Data",{reqd:1})
      ],"save_voice",update),group);
      frm.add_custom_button(__("Calling Numbers"),()=>assignmentPanel("numbers").catch(()=>frappe.msgprint(__("Unable to load numbers."))),group);
      frm.add_custom_button(__("Agent Assignment"),()=>assignmentPanel("agents").catch(()=>frappe.msgprint(__("Unable to load agents."))),group);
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
