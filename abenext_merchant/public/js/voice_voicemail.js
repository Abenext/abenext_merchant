(() => {
  const api = "abenext_merchant.support.voice_voicemail_management.";
  const rpc = async (method,args={}) => (await frappe.call({method:api+method,args})).message;
  async function open() {
    const dialog = new frappe.ui.Dialog({title:"Voicemail Inbox",size:"large",fields:[{fieldname:"inbox",fieldtype:"HTML"}]});
    const root = dialog.fields_dict.inbox.$wrapper;
    async function refresh() {
      root.empty().text("Loading...");
      try {
        const rows = await rpc("inbox");
        root.empty();
        if (!rows.length) root.text("No voicemails.");
        for (const row of rows) {
          const panel = $("<div>").addClass("border rounded p-3 mb-2").appendTo(root);
          $("<strong>").text(row.business_number+" · "+(row.voicemail_status||"New")).appendTo(panel);
          $("<div>").addClass("text-muted").text(row.queued_at||"").appendTo(panel);
          const detail = $("<div>").appendTo(panel);
          $("<button>").addClass("btn btn-default btn-sm").text("Open voicemail").appendTo(panel).on("click",async function(){
            this.disabled=true;
            try {
              const info=await rpc("details",{name:row.name});
              detail.empty();
              $("<div>").text("Caller: "+info.caller).appendTo(detail);
              const audio=$("<audio>").attr({controls:true,preload:"none",src:"/api/method/"+api+"audio?name="+encodeURIComponent(row.name)}).css("width","100%").appendTo(detail);
              audio.one("playing",()=>rpc("set_status",{name:row.name,status:"Listened"}).catch(()=>{}));
              const select=$("<select>").addClass("form-control").appendTo(detail);
              $("<option>").val("").text("Select matching merchant").appendTo(select);
              for(const m of info.merchants||[]) $("<option>").val(m.name).text(m.business_dba+" · MID "+m.mid_number).appendTo(select);
              $("<button>").addClass("btn btn-primary btn-sm mt-2").text("Create Task").appendTo(detail).on("click",async()=>{
                if(!select.val()) return frappe.msgprint("Select a matching merchant.");
                const task=await rpc("create_task",{name:row.name,master_data:select.val()});
                frappe.show_alert({message:"Task created: "+task.name,indicator:"green"});
              });
              $("<button>").addClass("btn btn-default btn-sm mt-2 ml-2").text("Resolve").appendTo(detail).on("click",async()=>{
                await rpc("set_status",{name:row.name,status:"Resolved"}); await refresh();
              });
              $("<button>").addClass("btn btn-default btn-sm mt-2 ml-2").text("Call Back").appendTo(detail).on("click",()=>{
                if(!window.aripaySmartVoice) return frappe.msgprint("Calling is unavailable.");
                window.aripaySmartVoice.open(select.val()||undefined);
                frappe.msgprint("Select or enter this callback number in the dialer: "+frappe.utils.escape_html(info.caller||""));
              });
            } catch(e){frappe.msgprint("Unable to open voicemail.");}
            finally{this.disabled=false;}
          });
        }
      } catch(e){root.empty().text("Voicemail inbox unavailable.");}
    }
    dialog.show(); await refresh();
  }
  window.aripayVoicemail={open};
  frappe.ready ? frappe.ready(init) : $(init);
  async function init(){
    try{
      const result=await frappe.call({method:"abenext_merchant.support.voice_access.available"});
      if(!result.message?.enabled || document.getElementById("aripay-voicemail-launch")) return;
      const nav=$(".navbar .navbar-nav").first();
      if(!nav.length)return;
      $("<button>").attr("id","aripay-voicemail-launch").addClass("btn btn-default btn-sm").text("Voicemail").appendTo(nav).on("click",open);
    }catch(e){}
  }
})();
