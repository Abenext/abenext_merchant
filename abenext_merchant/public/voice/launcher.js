(() => {
  "use strict";
  const open=document.getElementById("open-dialer"), status=document.getElementById("connection");
  const install=document.getElementById("install-dialer"),help=document.getElementById("install-help");
  let prompt;
  function update(){
    const online=navigator.onLine!==false;
    status.textContent=online?"Internet connection available":"Offline — reconnect to make or receive calls";
    open.setAttribute("aria-disabled",String(!online));
    open.tabIndex=online?0:-1;
  }
  open.addEventListener("click",event=>{if(navigator.onLine===false)event.preventDefault();});
  window.addEventListener("online",update);window.addEventListener("offline",update);update();
  const standalone=window.matchMedia("(display-mode: standalone)").matches||navigator.standalone;
  if(!standalone)install.hidden=false;
  window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();prompt=event;install.hidden=false;});
  install.addEventListener("click",async()=>{
    if(!prompt){help.hidden=false;return;}
    const current=prompt;prompt=null;
    try{await current.prompt();if((await current.userChoice).outcome==="accepted")install.hidden=true;}
    catch(_){help.hidden=false;}
  });
  window.addEventListener("appinstalled",()=>{install.hidden=true;help.hidden=true;});
  if("serviceWorker" in navigator&&window.isSecureContext){
    navigator.serviceWorker.register("/aripay-call/sw.js",{scope:"/aripay-call/"}).catch(()=>{});
  }
})();
