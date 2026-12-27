(() => {
 const api="abenext_merchant.support.voice_unmatched.";
 const rpc=async(method,args={})=>(await frappe.call({method:api+method,args})).message;
 async function open(){
  const d=new frappe.ui.Dialog({title:"Pending Merchant Identification",size:"large",fields:[{fieldtype:"HTML",fieldname:"rows"}]});
  const root=d.fields_dict.rows.$wrapper;
  async function refresh(){
   root.empty().text("Loading...");
   try{
    const rows=await rpc("pending");root.empty();
    if(!rows.length)root.text("No pending identification.");
    for(const row of rows){
     const panel=$("<div>").addClass("border rounded p-3 mb-2").appendTo(root);
     $("<strong>").text(row.caller||"Unknown caller").appendTo(panel);
     $("<div>").text(row.reason+" · "+row.business_number).appendTo(panel);
     $("<button>").addClass("btn btn-default btn-sm").text("Select Merchant").appendTo(panel).on("click",()=>{
      const pick=new frappe.ui.Dialog({title:"Identify Merchant",fields:[{fieldtype:"Link",options:"Master Data",fieldname:"merchant",label:"Merchant",reqd:1}],primary_action_label:"Create Task & Resolve",primary_action:async(values)=>{
       try{await rpc("resolve",{name:row.name,master_data:values.merchant});pick.hide();await refresh();}
       catch(e){frappe.msgprint("Unable to resolve call. Check permissions and settings.");}
      }});pick.show();
     });
    }
   }catch(e){root.empty().text("Pending calls unavailable.");}
  }
  d.show();await refresh();
 }
 window.aripayPendingMerchant={open};
 $(async()=>{
  try{
   const r=await frappe.call({method:"abenext_merchant.support.voice_access.available"});
   if(!r.message?.enabled||document.getElementById("aripay-pending-merchant"))return;
   $("<button>").attr("id","aripay-pending-merchant").addClass("btn btn-default btn-sm").text("Pending Calls").appendTo($(".navbar .navbar-nav").first()).on("click",open);
  }catch(e){}
 });
})();
