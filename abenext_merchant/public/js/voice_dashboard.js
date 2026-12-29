(() => {
 async function open(){
  const d=new frappe.ui.Dialog({title:"Smart Call Center Dashboard",size:"large",fields:[{fieldtype:"HTML",fieldname:"summary"}]});
  const root=d.fields_dict.summary.$wrapper;d.show();root.text("Loading...");
  try{
   const data=(await frappe.call({method:"abenext_merchant.support.voice_dashboard.summary"})).message;
   root.empty();
   const grid=$("<div>").css({display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(150px,1fr))",gap:"12px"}).appendTo(root);
   for(const [key,label] of Object.entries({incoming:"Incoming Calls",outgoing:"Outgoing Calls",pending_review:"Pending Review",waiting:"Waiting Calls",new_voicemail:"New Voicemail",pending_tasks:"Pending Follow Up"})){
    const card=$("<div>").addClass("border rounded p-3").appendTo(grid);
    $("<div>").addClass("text-muted").text(label).appendTo(card);
    $("<h3>").text(data[key]??0).appendTo(card);
   }
   for(const [label,target] of [["Call History","aripayCallHistory"],["Voicemail","aripayVoicemail"],["Pending Calls","aripayPendingMerchant"]]){
    $("<button>").addClass("btn btn-default btn-sm mt-3 mr-2").text(label).appendTo(root).on("click",()=>{if(window[target]){d.hide();window[target].open();}});
   }
  }catch(e){root.text("Dashboard unavailable.");}
 }
 $(async()=>{
  try{
   const r=await frappe.call({method:"abenext_merchant.support.voice_access.available"});
   if(!r.message?.enabled||document.getElementById("aripay-voice-dashboard"))return;
   $("<button>").attr("id","aripay-voice-dashboard").addClass("btn btn-default btn-sm").text("Call Center").appendTo($(".navbar .navbar-nav").first()).on("click",open);
  }catch(e){}
 });
})();
