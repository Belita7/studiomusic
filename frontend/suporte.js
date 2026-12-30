"use strict";
const SUPPORT_API="https://studiomusic.onrender.com";
const $=id=>document.getElementById(id);
const token=()=>localStorage.getItem("access_token")||"";
let tickets=[],selectedTicket=null,pollHandle=null;
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function date(v){if(!v)return "";const d=new Date(/Z$|[+-]\d\d:\d\d$/.test(String(v))?v:String(v)+"Z");return Number.isNaN(d.getTime())?String(v):d.toLocaleString("pt-PT",{day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit"});}
function statusLabel(s){return({open:"Aberto",in_progress:"Em análise",waiting_user:"A aguardar resposta",resolved:"Resolvido",closed:"Fechado"})[s]||s;}
async function api(path,options={}){const r=await fetch(SUPPORT_API+path,{...options,headers:{Authorization:"Bearer "+token(),...(options.body?{"Content-Type":"application/json"}:{}),...(options.headers||{})}});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||"Não foi possível concluir o pedido.");return d;}
function toast(msg){$("supportToast").textContent=msg;$("supportToast").classList.add("show");setTimeout(()=>$("supportToast").classList.remove("show"),3200);}
function renderTickets(){
    const host=$("ticketList");
    if(!tickets.length){
        host.innerHTML='<p class="support-muted">Ainda não criaste pedidos de suporte.</p>';
        return;
    }
    host.innerHTML=tickets.map(t=>`
        <button class="ticket-item ${Number(t.id)===Number(selectedTicket)?"active":""}" data-ticket="${Number(t.id)}">
            <div class="ticket-item-top">
                <span>${esc(t.ticket_number)}</span>
                <span class="ticket-status">${esc(statusLabel(t.status))}</span>
            </div>
            <strong>${esc(t.subject)}</strong>
            ${Number(t.unread_count||0)>0?`<small class="ticket-unread">${Number(t.unread_count)} nova(s) mensagem(ns)</small>`:""}
            <small>${date(t.updated_at)}</small>
        </button>
    `).join("");
}
async function loadTickets(){const d=await api("/api/support/tickets");tickets=d.tickets||[];renderTickets();if(selectedTicket&&!tickets.some(t=>Number(t.id)===Number(selectedTicket))){selectedTicket=null;showEmpty();}}
function showEmpty(){$("emptyConversation").classList.remove("hidden");$("ticketConversation").classList.add("hidden");}
async function openTicket(id){selectedTicket=Number(id);renderTickets();$("emptyConversation").classList.add("hidden");$("ticketConversation").classList.remove("hidden");await loadConversation();}
async function loadConversation(){if(!selectedTicket)return;const d=await api("/api/support/tickets/"+selectedTicket);const t=d.ticket,m=d.messages||[];$("ticketNumber").textContent=t.ticket_number;$("ticketSubject").textContent=t.subject;$("ticketMeta").textContent=(t.category||"") .replaceAll("_"," ")+" · Actualizado "+date(t.updated_at);$("ticketStatus").textContent=statusLabel(t.status);$("messageList").innerHTML=m.map(x=>'<article class="message '+(Number(x.sender_id)!==Number(t.user_id)?"staff":"mine")+'"><div class="message-head"><strong>'+esc(x.sender_name||"Utilizador")+(x.sender_is_admin?" · Suporte":"")+'</strong><time>'+date(x.created_at)+'</time></div><p>'+esc(x.message)+'</p></article>').join("");$("messageList").scrollTop=$("messageList").scrollHeight;const closed=t.status==="closed";$("replyMessage").disabled=closed;$("replyForm").querySelector("button").disabled=closed;if(closed)$("replyMessage").placeholder="Este pedido está fechado.";else $("replyMessage").placeholder="Escreve a tua mensagem...";}
function modal(open){$("ticketModal").classList.toggle("hidden",!open);}
document.addEventListener("DOMContentLoaded",async()=>{if(!token()){location.href="login.html";return;}try{await loadTickets();}catch(e){toast(e.message);} $("newTicketBtn").onclick=()=>modal(true);$("closeTicketModal").onclick=()=>modal(false);$("refreshTickets").onclick=()=>loadTickets().catch(e=>toast(e.message));$("ticketList").onclick=e=>{const b=e.target.closest("[data-ticket]");if(b)openTicket(b.dataset.ticket).catch(x=>toast(x.message));};$("ticketForm").onsubmit=async e=>{e.preventDefault();const form=e.currentTarget;const b=form.querySelector("button[type=submit]");b.disabled=true;$("ticketFormError").textContent="";try{const d=await api("/api/support/tickets",{method:"POST",body:JSON.stringify({subject:$("ticketSubjectInput").value.trim(),category:$("ticketCategory").value,description:$("ticketDescription").value.trim()})});form.reset();modal(false);await loadTickets();await openTicket(d.ticket_id);toast("Pedido "+d.ticket_number+" criado.");}catch(x){$("ticketFormError").textContent=x.message;}finally{b.disabled=false;}};$("replyForm").onsubmit=async e=>{e.preventDefault();const field=$("replyMessage"),message=field.value.trim();if(!message)return;const b=e.currentTarget.querySelector("button");b.disabled=true;try{await api("/api/support/tickets/"+selectedTicket+"/messages",{method:"POST",body:JSON.stringify({message})});field.value="";await Promise.all([loadTickets(),loadConversation()]);}catch(x){toast(x.message);}finally{b.disabled=false;}};pollHandle=setInterval(async()=>{try{await loadTickets();if(selectedTicket)await loadConversation();}catch(e){console.warn("Actualização do suporte:",e.message);}},12000);});
window.addEventListener("beforeunload",()=>{if(pollHandle)clearInterval(pollHandle);});