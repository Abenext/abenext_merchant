(() => {
  "use strict";
  const prefix="abenext_merchant.support.twilio_settings.";
  let teamTimer, teamGeneration=0, teamView="cards";
  function teamStatus(root){
    clearTimeout(teamTimer);
    const generation=++teamGeneration;
    const area=$("<section>").addClass("border rounded p-3 mb-3").appendTo(root);
    const header=$("<div>").addClass("d-flex flex-wrap align-items-center justify-content-between mb-3").appendTo(area);
    $("<h4>").text(__("Agent Live Status")).appendTo(header);
    const tools=$("<div>").addClass("d-flex flex-wrap").appendTo(header);
    const controls={};
    const summary=$("<div>").addClass("d-flex flex-wrap mb-2").css("gap","8px").appendTo(area);
    const note=$("<div>").addClass("text-muted small mb-2").attr("role","status").appendTo(area);
    const search=$("<input>").attr({type:"search",placeholder:__("Search agent or number"),"aria-label":__("Search agent or number")}).addClass("form-control mb-3").appendTo(area);
    const display=$("<div>").appendTo(area);
    const styles={ready:["Available","#15803d","#dcfce7"],on_call:["On Call / Reserved","#b91c1c","#fee2e2"],ringing:["Queue Invitation","#92400e","#fef3c7"],offline:["Not Registered","#475569","#e2e8f0"],disabled:["Disabled","#475569","#e2e8f0"],unknown:["Unknown","#475569","#e2e8f0"]};
    let snapshots=new Map(), pending=false;
    function badge(parent,status){
      const [label,color,bg]=styles[status]||styles.unknown;
      $("<span>").css({display:"inline-flex",alignItems:"center",gap:"6px",background:bg,color,borderRadius:"999px",padding:"4px 10px",fontWeight:"600",fontSize:"12px"}).append($("<span>").css({width:"9px",height:"9px",background:color,borderRadius:"50%"}),document.createTextNode(__(label))).appendTo(parent);
    }
    function draw(){
      display.empty();summary.empty();
      const rows=Array.from(snapshots.values());
      for(const status of Object.keys(styles)){
        const count=rows.filter(a=>a.status===status).length;
        if(count||status==="ready"||status==="on_call")$("<div>").appendTo(summary).each(function(){badge($(this),status);$("<strong>").text(" "+count).appendTo(this);});
      }
      const q=String(search.val()||"").toLowerCase().trim();
      const filtered=rows.filter(a=>[a.name,a.user,...(a.numbers||[])].join(" ").toLowerCase().includes(q));
      for(const [mode,button] of Object.entries(controls))button.toggleClass("btn-primary",teamView===mode).toggleClass("btn-default",teamView!==mode).attr("aria-pressed",String(teamView===mode));
      if(!filtered.length){$("<p>").addClass("text-muted").text(__("No matching agents.")).appendTo(display);return;}
      const number=a=>(a.numbers||[]).join(", ")||"—";
      const perms=a=>__("Incoming")+": "+(a.incoming?__("Yes"):__("No"))+" · "+__("Outgoing")+": "+(a.outgoing?__("Yes"):__("No"));
      if(teamView==="table"){
        const table=$("<table>").addClass("table table-bordered table-hover").appendTo($("<div>").addClass("table-responsive").appendTo(display));
        const head=$("<tr>").appendTo($("<thead>").appendTo(table));
        ["Agent","Assigned Numbers","Live Status","Active / Reserved","Devices","Permissions"].forEach(t=>$("<th>").text(__(t)).appendTo(head));
        const body=$("<tbody>").appendTo(table);
        for(const a of filtered){
          const row=$("<tr>").appendTo(body);
          const name=$("<td>").appendTo(row);
          $("<strong>").text(a.name||a.user).appendTo(name);
          $("<div>").addClass("small text-muted").text(a.user).appendTo(name);
          $("<td>").text(number(a)).appendTo(row);
          badge($("<td>").appendTo(row),a.status);
          [a.active_calls??"—",a.devices??"—",perms(a)].forEach(v=>$("<td>").text(v).appendTo(row));
        }
      }else{
        const grid=$("<div>").css({display:"grid",gridTemplateColumns:"repeat(auto-fill,minmax(min(100%,220px),1fr))",gap:"12px"}).appendTo(display);
        for(const a of filtered){
          const color=(styles[a.status]||styles.unknown)[1];
          const card=$("<article>").addClass("border rounded text-center p-3").css({borderTop:"3px solid "+color,overflowWrap:"anywhere"}).appendTo(grid);
          const avatar=$("<div>").css({position:"relative",margin:"0 auto 10px",width:"54px",height:"54px",borderRadius:"50%",background:"#64748b",color:"white",display:"grid",placeItems:"center",fontSize:"18px"}).text((a.name||a.user).split(/[ @.]+/).filter(Boolean).slice(0,2).map(v=>v[0].toUpperCase()).join("")).appendTo(card);
          $("<span>").css({position:"absolute",bottom:0,right:0,width:"15px",height:"15px",border:"2px solid white",borderRadius:"50%",background:color}).appendTo(avatar);
          $("<strong>").text(a.name||a.user).appendTo(card);
          $("<div>").addClass("text-muted small mb-2").text(a.user).appendTo(card);
          badge(card,a.status);
          $("<div>").addClass("mt-2 font-weight-bold").text(number(a)).appendTo(card);
          $("<div>").addClass("small text-muted mt-1").text(__("Active / Reserved")+": "+(a.active_calls??"—")+" · "+__("Devices")+": "+(a.devices??"—")).appendTo(card);
          $("<div>").addClass("small mt-1").text(perms(a)).appendTo(card);
        }
      }
    }
    for(const [mode,label] of [["cards","Cards"],["table","Table"]])controls[mode]=$("<button>").attr("type","button").addClass("btn btn-sm mr-2").text(__(label)).appendTo(tools).on("click",()=>{teamView=mode;draw();});
    search.on("input",draw);
    const alive=()=>generation===teamGeneration&&document.contains(area[0])&&frappe.get_route()[0]==="abenext-agent-live-status";
    async function poll(){
      if(!alive()||pending)return;
      clearTimeout(teamTimer);
      if(!area.is(":visible")||document.hidden){teamTimer=setTimeout(poll,15000);return;}
      pending=true;
      try{
        const response=await frappe.call({method:prefix+"agent_live_status",type:"POST",freeze:false});
        if(!alive())return;
        snapshots=new Map((response.message?.agents||[]).map(a=>[a.user,a]));
        note.text(__("Local dialer presence; provider availability is not verified.")+" · "+new Date().toLocaleTimeString());
      }catch(e){
        if(!alive())return;
        snapshots.clear();note.text(__("Status unavailable. Retry or refresh."));
      }finally{
        pending=false;
        if(alive()){draw();teamTimer=setTimeout(poll,15000);}
      }
    }
    $("<button>").attr("type","button").addClass("btn btn-default btn-sm").text(__("Refresh")).appendTo(tools).on("click",poll);
    note.text(__("Loading local dialer presence…"));draw();poll();
  }


  frappe.pages["abenext-agent-live-status"]=frappe.pages["abenext-agent-live-status"]||{};
  frappe.pages["abenext-agent-live-status"].on_page_load=function(wrapper){
    const page=frappe.ui.make_app_page({parent:wrapper,title:__("Agent Live Status"),single_column:true});
    wrapper.abenextStatusRoot=$("<div>").appendTo(page.main);
  };
  frappe.pages["abenext-agent-live-status"].on_page_show=function(wrapper){
    if(!wrapper.abenextStatusRoot)return;
    const root=wrapper.abenextStatusRoot.empty();
    if(frappe.session.user!=="Administrator"&&!(frappe.user_roles||[]).includes("System Manager")){
      root.text(__("System Manager required"));return;
    }
    teamStatus(root);
  };
})();
