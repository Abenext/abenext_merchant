(() => {
 const api="abenext_merchant.support.voice_history.";
 const rpc=async(method,args={})=>(await frappe.call({method:api+method,args})).message;
 async function open(){
  const d=new frappe.ui.Dialog({title:"Call History",size:"extra-large",fields:[
   {fieldtype:"Select",fieldname:"direction",label:"Direction",options:"All\nIncoming\nOutgoing",default:"All"},
   {fieldtype:"Select",fieldname:"review",label:"Review Status",options:"All\nPending\nReviewed",default:"All"},
   {fieldtype:"HTML",fieldname:"history"}]});
  const root=d.fields_dict.history.$wrapper;
  let rows=[];
  function render(){
   root.empty();
   const direction=d.get_value("direction"),review=d.get_value("review");
   const filtered=rows.filter(r=>(direction==="All"||r.direction===direction)&&(review==="All"||(r.review_status||"Pending")===review));
   $("<div>").addClass("text-muted mb-2").text("Pending review in latest calls: "+rows.filter(r=>r.call_status==="completed"&&r.review_status!=="Reviewed").length).appendTo(root);
   if(!filtered.length)root.append($("<p>").text("No matching calls."));
   for(const row of filtered){
    const panel=$("<div>").addClass("border rounded p-3 mb-2").appendTo(root);
    $("<strong>").text((row.direction||"Call")+" · "+(row.customer_number||"Unknown")).appendTo(panel);
    $("<div>").text((row.started_at||"")+" · "+(row.duration_seconds||0)+" seconds · "+(row.call_status||"")).appendTo(panel);
    $("<div>").text("Review: "+(row.review_status||"Pending")).appendTo(panel);
    if(row.recording_status==="completed") $("<audio>").attr({controls:true,preload:"none",src:"/api/method/"+api+"audio?call_sid="+encodeURIComponent(row.call_sid)}).css("width","100%").appendTo(panel);
    if(row.master_data) $("<a>").attr("href","/app/master-data/"+encodeURIComponent(row.master_data)).text("Open Merchant").appendTo(panel);
    if(row.call_status==="completed"&&row.review_status!=="Reviewed"){
     $("<button>").addClass("btn btn-primary btn-sm ml-2").text("Mark as Reviewed").appendTo(panel).on("click",async function(){
      this.disabled=true;
      try{await rpc("mark_reviewed",{call_sid:row.call_sid});row.review_status="Reviewed";render();}
      catch(e){this.disabled=false;frappe.msgprint("Unable to mark call as reviewed.");}
     });
    }
   }
  }
  d.fields_dict.direction.df.onchange=render;
  d.fields_dict.review.df.onchange=render;
  d.show();root.text("Loading...");
  try{rows=await rpc("my_history",{limit:100})||[];render();}
  catch(e){root.text("Call history unavailable.");}
 }
 window.aripayCallHistory={open};
 $(async()=>{
  try{
   const r=await frappe.call({method:"abenext_merchant.support.voice_access.available"});
   if(!r.message?.enabled||document.getElementById("aripay-call-history"))return;
   $("<button>").attr("id","aripay-call-history").addClass("btn btn-default btn-sm").text("Call History").appendTo($(".navbar .navbar-nav").first()).on("click",open);
  }catch(e){}
 });
})();
