/* Desk-wide incoming WhatsApp test-call notification. No microphone or auto-answer. */
(function () {
    "use strict";
    if (!window.frappe || !frappe.call || !frappe.session || frappe.session.user === "Guest") return;
    var activeId = null, dialog = null, busy = false, pollTimer = null;
    function routeIsTarget(merchant) {
        try { var r=frappe.get_route(); return r && r[0]==="Form" && r[1]==="Master Data" && r[2]===merchant && !(window.cur_frm && cur_frm.is_dirty && cur_frm.is_dirty()); }
        catch(e) { return false; }
    }
    function closeDialog() { if(dialog) { try { dialog.hide(); } catch(e) {} dialog=null; } }
    function showCall(item) {
        if(!item || !item.id || !item.merchant) { activeId=null; closeDialog(); return; }
        if(routeIsTarget(item.merchant)) { activeId=null; closeDialog(); return; }
        if(activeId===item.id) return;
        closeDialog(); activeId=item.id;
        var d=new frappe.ui.Dialog({
            title:__("Incoming WhatsApp call"),
            fields:[{fieldtype:"HTML",fieldname:"call_info"}],
            primary_action_label:__("Open customer"),
            primary_action:function(){ if(busy)return; d.hide(); dialog=null; frappe.set_route("Form","Master Data",item.merchant); }
        });
        dialog=d;
        var wrap=d.fields_dict.call_info.$wrapper; wrap.empty();
        $("<div>").css({fontSize:"15px",fontWeight:"600",marginBottom:"5px"}).text(item.customer_name||item.merchant).appendTo(wrap);
        $("<div>").addClass("text-muted").text(__("Customer is calling your WhatsApp business number.")).appendTo(wrap);
        var actions=$("<div>").css({display:"flex",justifyContent:"flex-end",marginTop:"14px"}).appendTo(wrap);
        var reject=$("<button>",{type:"button",class:"btn btn-danger btn-sm"}).text(__("Reject")).appendTo(actions);
        reject.on("click",function(){
            if(busy)return; busy=true; reject.prop("disabled",true).text(__("Rejecting…"));
            frappe.call({method:"abenext_merchant.support.incoming_api.reject",type:"POST",quiet:true,
                args:{merchant:item.merchant,recipient:item.recipient,incoming_id:item.id},
                callback:function(r){ busy=false; closeDialog(); activeId=null;
                    if(r.exc||!r.message||r.message.state!=="rejected") frappe.show_alert({message:__("Call rejection needs provider verification."),indicator:"orange"},7);
                    else frappe.show_alert({message:__("Incoming call rejected."),indicator:"green"},4);
                },
                error:function(){busy=false;reject.prop("disabled",false).text(__("Reject"));frappe.show_alert({message:__("Could not confirm rejection. Check provider status."),indicator:"orange"},8);}
            });
        });
        d.show();
    }
    function poll(){
        if(busy||!window.frappe||!frappe.session||frappe.session.user==="Guest")return;
        frappe.call({method:"abenext_merchant.support.incoming_api.pending",type:"GET",quiet:true,
            callback:function(r){if(r.exc||!r.message)return;showCall(r.message.call||null);}
        });
    }
    $(function(){poll();pollTimer=window.setInterval(poll,3000);$(window).on("beforeunload.abenextIncomingCall",function(){if(pollTimer)window.clearInterval(pollTimer);closeDialog();});});
})();