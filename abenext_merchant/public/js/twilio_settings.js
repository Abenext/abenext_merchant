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

  async function assignmentPanel(kind,host){
    const data=await rpc("assignments");
    const isAgent=kind==="agents";
    const root=host.empty();
    $("<p>").addClass("text-muted").text(isAgent?__("Manage agents without disabling calling. Close the selected agent’s dialer and finish their calls before editing or removing."):data.voice_enabled?__("Calling is enabled. Finish active calls and disable calling before editing numbers."):__("Configure credentials once, then manage assignments here.")).appendTo(root);
    const refresh=()=>assignmentPanel(kind,host).catch(()=>frappe.msgprint(__("Unable to reload assignments.")));
    const edit=(item)=>{
      if(isAgent){
        if(!data.numbers.length)return frappe.msgprint(__("Configure a calling number first."));
        const fields=[field("user","ERP User","Link",{options:"User",reqd:1,default:item?.user||"",read_only:!!item,get_query:()=>({filters:{enabled:1,user_type:"System User"}})}),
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
      const values=isAgent?[item.full_name?`${item.full_name} (${item.user})`:item.user+(item.user_exists===false?" — "+__("User renamed or missing"):""),item.numbers.join(", "),yes(item.incoming),yes(item.outgoing),yes(item.enabled)]:[item.number,item.phone_sid,item.primary?__("Primary"):__("Additional")];
      values.forEach(v=>$("<td>").text(v).appendTo(row));
      const actions=$("<td>").appendTo(row);
      if(isAgent||(!data.voice_enabled&&!item.primary)){
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs mr-2").text(__("Edit")).appendTo(actions).on("click",()=>edit(item));
        $("<button>").attr("type","button").addClass("btn btn-default btn-xs").text(__("Remove")).appendTo(actions).on("click",()=>frappe.confirm(__("Remove this assignment?"),async()=>{
          try{await rpc(isAgent?"remove_agent":"remove_number",isAgent?{user:item.user}:{number:item.number});refresh();}catch(e){}
        }));
      }
    }
    if(!rows.length)$("<p>").addClass("text-muted").text(__("No records yet.")).appendTo(root);
    if((isAgent||!data.voice_enabled)&&data.voice_configured)$("<button>").attr("type","button").addClass("btn btn-primary btn-sm mt-2").text(__(isAgent?"Add Agent":"Add Calling Number")).appendTo(root).on("click",()=>edit());
  }
  const manager=()=>frappe.session.user==="Administrator"||(frappe.user_roles||frappe.boot?.user?.roles||[]).includes("System Manager");
  const panel=(frm,key)=>frm.fields_dict[key+"_panel"].$wrapper;
  function section(root,title,description,fields,method,done,disabled=false){
    root.empty();
    $("<h4>").text(__(title)).appendTo(root);
    $("<p>").addClass("text-muted").text(__(description)).appendTo(root);
    const controls=[];
    const body=$("<div>").css({maxWidth:"720px"}).appendTo(root);
    for(const df of fields){
      const control=frappe.ui.form.make_control({parent:body,df,render_input:true});
      control.refresh();
      if(df.default!==undefined)control.set_value(df.default);
      controls.push(control);
    }
    const button=$("<button>").attr("type","button").addClass("btn btn-primary mt-2").text(__("Verify & Save")).prop("disabled",disabled).appendTo(body);
    button.on("click",async()=>{
      const values={};
      for(const c of controls){
        const value=c.get_value();
        if(c.df.reqd&&!value)return frappe.msgprint(__("Required field: ")+c.df.label);
        values[c.df.fieldname]=value||"";
      }
      button.prop("disabled",true);
      try{
        await rpc(method,values);
        frappe.show_alert({message:__("Configuration saved"),indicator:"green"});
        await done();
      }catch(e){frappe.msgprint(__("Configuration could not be saved. Check the details and permissions."));}
      finally{
        for(const c of controls)if(c.df.fieldtype==="Password")c.set_value("");
        button.prop("disabled",disabled);
      }
    });
  }
  async function render(frm){
    const s=await rpc("status");
    if(frappe.get_route()[1]!==frm.doctype)return;
    const again=()=>render(frm);
    section(panel(frm,"account"),"Twilio Account","Configure the account and primary verified voice number. Enter the Auth Token again only when saving account settings.",[
      field("account_sid","Account SID","Data",{reqd:1,default:s.account_sid}),
      field("auth_token","Auth Token","Password",{reqd:1}),
      field("phone_number_sid","Phone Number SID (PN...)","Data",{reqd:1,default:s.phone_number_sid}),
      field("business_number","Business Number","Data",{reqd:1,default:s.business_number})
    ],"save_account",again,s.voice_enabled);
    section(panel(frm,"calling"),"Calling Credentials","Shared credentials for all agents. Calls remain disabled until test activation.",[
      field("api_key_sid","API Key SID","Data",{reqd:1,default:s.api_key_sid}),
      field("api_key_secret","API Key Secret","Password",{reqd:1}),
      field("application_sid","TwiML App SID","Data",{reqd:1,default:s.application_sid}),
      field("test_destination","Authorized Test Phone Number","Data",{reqd:1,default:s.test_destination})
    ],"save_voice",again,s.voice_enabled);
    section(panel(frm,"whatsapp"),"WhatsApp Configuration","Settings only. Twilio messaging transport and sender verification are not implemented.",[
      field("number","WhatsApp Business Number","Data",{reqd:1,default:s.whatsapp_number}),
      field("messaging_service_sid","Messaging Service SID (optional)","Data",{default:s.messaging_service_sid})
    ],"save_whatsapp",again);
    const conn=panel(frm,"connection").empty();
    $("<h4>").text(__("Connection Status")).appendTo(conn);
    const list=$("<div>").addClass("border rounded p-3 mb-3").appendTo(conn);
    for(const [label,value] of [
      ["Account",s.account_configured?"Configured":"Not configured"],
      ["Voice credentials",s.voice_configured?"Configured":"Not configured"],
      ["Calling",s.voice_enabled?"Enabled":"Disabled"],
      ["Unrestricted live calls",s.live_calls?"Enabled":"Disabled"],
      ["WhatsApp",s.whatsapp_configured?"Settings saved — transport pending":"Not configured"],
      ["Incoming POST webhook",s.incoming_url],["Outgoing POST webhook",s.outgoing_url]
    ]){
      const row=$("<div>").addClass("mb-2").appendTo(list);
      $("<strong>").text(__(label)+": ").appendTo(row);
      $("<span>").css("overflow-wrap","anywhere").text(value).appendTo(row);
    }
    const action=(label,method,message,disabled)=>$("<button>").attr("type","button").addClass("btn btn-default mr-2 mb-2").text(__(label)).prop("disabled",disabled).appendTo(conn).on("click",()=>frappe.confirm(__(message),async()=>{try{await rpc(method);await again();}catch(e){}}));
    action("Enable Test Calling","enable_test_voice","Enable calling only to the authorized test number?",s.voice_enabled||!s.voice_configured);
    $("<button>").attr("type","button").addClass("btn btn-primary mr-2 mb-2").text(__("Enable Live Calling")).prop("disabled",!s.voice_enabled||s.live_calls||!s.voice_configured).appendTo(conn).on("click",()=>frappe.confirm(__("Enable real incoming and outgoing calls for assigned agents? Twilio charges may apply. Confirm authorized business use and finish any active tests first."),async()=>{try{await rpc("enable_live_voice",{confirm:"ENABLE LIVE CALLING"});await again();}catch(e){}}));
    action("Disable Calling","disable_voice","Disable voice access? Ensure no calls are active.",!s.voice_enabled);
    $("<button>").attr("type","button").addClass("btn btn-default mb-2").text(__("Refresh Status")).appendTo(conn).on("click",()=>again().catch(()=>frappe.msgprint(__("Unable to load configuration."))));
    await Promise.all(["numbers","agents"].map(key=>assignmentPanel(key,panel(frm,key))));
  }
  frappe.ui.form.on("Abenext Twilio Settings",{
    refresh(frm){
      frm.disable_save();
      if(!manager())return;
      render(frm).catch(()=>frappe.msgprint(__("Unable to load Twilio configuration. Check the site URL and private file permissions.")));
    }
  });
  frappe.ui.form.on("Abenext Call Center Settings",{
    refresh(frm){
      if(manager())frm.add_custom_button(__("Twilio Settings"),()=>frappe.set_route("Form","Abenext Twilio Settings"));
    }
  });
})();
