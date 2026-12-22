"use strict";
const API="https://studiomusic.onrender.com";
const $=id=>document.getElementById(id);
const token=()=>localStorage.getItem("access_token")||"";
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function toast(msg){const el=$("toast");el.textContent=msg;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),4000)}
async function api(path,opts={}){const r=await fetch(API+path,{...opts,headers:{Authorization:"Bearer "+token(),...(opts.body?{"Content-Type":"application/json"}:{}),...(opts.headers||{})}});const t=await r.text();let d={};try{d=t?JSON.parse(t):{}}catch{}if(!r.ok)throw new Error(d.detail||("Erro HTTP "+r.status));return d}
function date(v){return v?new Date(v).toLocaleString("pt-PT"):"—"}
async function load(){
 if(!token()){location.replace("admin.html");return}
 const response=await api("/auth/me");
 const user=response?.user||response;
 if(!user?.is_admin){document.body.innerHTML="<main><h2>Acesso reservado ao administrador.</h2><a href='admin.html'>Voltar ao painel administrativo</a></main>";return}
 const [o,l,c,e,p]=await Promise.all([api("/api/admin/sales-agent/overview"),api("/api/admin/sales-agent/leads"),api("/api/admin/sales-agent/campaigns"),api("/api/admin/sales-agent/events"),api("/api/admin/sales-agent/prospecting")]);
 $("leadTotal").textContent=o.leads.total;$("leadNew").textContent=o.leads.new_count;$("leadInterested").textContent=o.leads.interested;$("leadCustomers").textContent=o.leads.customers;$("leadEligible").textContent=o.leads.eligible;$("emailsSent").textContent=o.campaigns.sent;
 $("deliveryStatus").textContent=o.delivery_configured?(o.delivery_provider==="brevo"?"Brevo configurado. O estado enviado significa aceite pelo Brevo; a confirmação de entrega será apresentada após integração de webhooks.":"Serviço SMTP detectado. O envio continua condicionado à aprovação e aos consentimentos."):"Envio desactivado: falta configurar as credenciais do Brevo ou SMTP no servidor.";
 renderLeads(l.leads);renderCampaigns(c.campaigns);renderProspects(p.prospects);await loadDeliveries();$("events").innerHTML=e.events.length?e.events.map(x=>'<div class="event"><strong>'+esc(x.event_type)+'</strong> · '+esc(x.lead_name||x.campaign_name||"Sistema")+' · '+esc(x.details)+' <span class="muted">'+esc(date(x.created_at))+'</span></div>').join(""):"<p class='muted'>Ainda não existem actividades.</p>";
}
async function loadDeliveries(){
 const status=$("deliveryFilter").value;
 const data=await api("/api/admin/sales-agent/deliveries?status="+encodeURIComponent(status)+"&limit=300");
 const totals=data.totals||{};
 for(const key of ["sent","failed","unknown","sending","pending","skipped"]) $("delivery"+key[0].toUpperCase()+key.slice(1)).textContent=totals[key]||0;
 $("deliveriesTable").innerHTML=data.deliveries.length?data.deliveries.map(x=>'<tr><td><strong>'+esc(x.lead_name)+'</strong><br><span class="muted">'+esc(x.lead_email)+'</span></td><td>'+esc(x.campaign_name)+'</td><td><span class="pill '+esc(x.status)+'">'+esc(x.status)+'</span></td><td>'+Number(x.attempts||0)+'</td><td>'+esc(date(x.updated_at))+'</td><td>'+esc(x.last_error||"—")+'</td><td>'+(x.status==="unknown"?'<button class="secondary" data-review="'+x.id+'" data-outcome="sent">Confirmar enviado</button> <button class="secondary" data-review="'+x.id+'" data-outcome="failed">Confirmar não enviado</button>':"—")+'</td></tr>').join(""):"<tr><td colspan='7'>Não existem entregas para este filtro.</td></tr>";
 document.querySelectorAll("[data-review]").forEach(button=>button.onclick=async()=>{
  const outcome=button.dataset.outcome;
  const instruction=outcome==="sent"?"Confirmas que verificaste e que esta mensagem foi entregue?":"Confirmas que verificaste e que esta mensagem não foi enviada?";
  if(!confirm(instruction+" Esta decisão ficará registada e não provoca qualquer reenvio."))return;
  const reason=prompt("Indica o motivo da revisão (mínimo 10 caracteres):");
  if(reason===null)return;
  if(reason.trim().length<10){toast("O motivo deve ter pelo menos 10 caracteres.");return;}
  try{button.disabled=true;await api("/api/admin/sales-agent/deliveries/"+button.dataset.review+"/review",{method:"PATCH",body:JSON.stringify({outcome,reason:reason.trim()})});toast("Revisão registada. Nenhum email foi enviado.");await loadDeliveries()}catch(e){toast(e.message);button.disabled=false}
 });
}
function renderProspectingDiagnostics(r){
 const host=$("prospectingDiagnostics");
 const sources=Number(r.sources||0),found=Number(r.found||0),saved=Number(r.saved||0);
 const invalid=Number(r.skipped_invalid||0),unverified=Number(r.skipped_unverified||0),duplicates=Number(r.duplicates||0);
 let explanation="";
 if(!sources) explanation="A pesquisa pública não encontrou fontes. Isto aponta para bloqueio ou indisponibilidade dos motores de pesquisa, não para falta de potenciais clientes.";
 else if(!found) explanation="Foram consultadas fontes, mas a IA não identificou candidatos utilizáveis. É necessário rever as consultas e a análise da IA.";
 else if(!saved) explanation="A IA encontrou candidatos, mas nenhum foi guardado. Verifica os contadores de segmento inválido, fonte não verificada e duplicados.";
 else explanation="A pesquisa encontrou e guardou oportunidades. Revê cada perfil antes de qualquer contacto.";
 host.innerHTML='<div class="event"><strong>Diagnóstico da última pesquisa</strong><div class="stats"><article><span>Fontes consultadas</span><strong>'+sources+'</strong></article><article><span>Candidatos IA</span><strong>'+found+'</strong></article><article><span>Guardados</span><strong>'+saved+'</strong></article><article><span>Segmento inválido</span><strong>'+invalid+'</strong></article><article><span>Fonte não verificada</span><strong>'+unverified+'</strong></article><article><span>Duplicados</span><strong>'+duplicates+'</strong></article></div><p>'+esc(explanation)+'</p><p class="muted">Fornecedor de análise: '+esc(r.ai_provider||"não indicado")+'</p></div>';
}
function renderProspects(items){
 const host=$("prospectingResults");
 host.innerHTML=items.length?items.map(x=>'<article class="event"><strong>'+esc(x.name)+'</strong> · '+esc(x.segment.replaceAll("_"," "))+' · '+esc(x.country)+'<br><span class="muted">Adequação: '+Number(x.fit_score||0)+'/100 · Perfil: '+esc(x.profile_type)+'</span><p>'+esc(x.summary)+'</p><p>'+(x.website?'<a href="'+esc(x.website)+'" target="_blank" rel="noopener">Website / perfil</a> · ':"")+'<a href="'+esc(x.source_url)+'" target="_blank" rel="noopener">Fonte pública</a></p><div>'+(x.status==="new"?'<button class="secondary" data-prospect-review="'+x.id+'" data-status="approved">Aprovar oportunidade</button> <button class="secondary" data-prospect-review="'+x.id+'" data-status="rejected">Rejeitar</button>':('<span class="pill">'+esc(x.status==="approved"?"Aprovada":"Rejeitada")+'</span>'))+'</div></article>').join(""):"<p class='muted'>Ainda não existem oportunidades. Executa uma pesquisa para começar.</p>";
 host.querySelectorAll("[data-prospect-review]").forEach(b=>b.onclick=async()=>{
  const status=b.dataset.status;
  if(!confirm("Confirmas esta decisão? A aprovação não autoriza o envio de emails."))return;
  b.disabled=true;
  try{
   await api("/api/admin/sales-agent/prospecting/"+b.dataset.prospectReview,{method:"PATCH",body:JSON.stringify({status})});
   toast(status==="approved"?"Oportunidade aprovada e adicionada aos contactos.":"Oportunidade rejeitada.");
   try{await load()}catch(refreshError){toast("A decisão foi guardada, mas a lista não actualizou. Actualiza a página.")}
  }catch(e){toast(e.message);b.disabled=false}
 });
}
$("prospectingForm").onsubmit=async ev=>{ev.preventDefault();const form=ev.currentTarget;const data=Object.fromEntries(new FormData(form));data.segments=[...form.querySelectorAll('input[name="segments"]:checked')].map(x=>x.value);data.limit=Number(data.limit);if(!data.segments.length){toast("Selecciona pelo menos um segmento.");return}const b=$("prospectingBtn");b.disabled=true;b.textContent="A IA está a pesquisar...";try{const r=await api("/api/admin/sales-agent/prospecting/search",{method:"POST",body:JSON.stringify(data)});renderProspectingDiagnostics(r);renderProspects(r.prospects||[]);toast("Fontes: "+(r.sources||0)+"; candidatos IA: "+(r.found||0)+"; guardados: "+(r.saved||0)+".")}catch(e){$("prospectingDiagnostics").innerHTML="<p class=\"muted\">A pesquisa falhou: "+esc(e.message)+"</p>";toast(e.message)}finally{b.disabled=false;b.textContent="Pesquisar potenciais clientes com IA"}};
function renderLeads(items){const q=($("leadSearch").value||"").toLowerCase();const filtered=items.filter(x=>(x.name+" "+(x.email||"")+" "+x.company+" "+(x.phone||"")).toLowerCase().includes(q));$("leadsTable").innerHTML=filtered.length?filtered.map(x=>{const links=[x.phone?'<a href="tel:'+esc(x.phone)+'">Telefone: '+esc(x.phone)+'</a>':"",x.whatsapp?'<a href="'+esc(x.whatsapp)+'" target="_blank" rel="noopener">WhatsApp</a>':"",x.instagram_url?'<a href="'+esc(x.instagram_url)+'" target="_blank" rel="noopener">Instagram</a>':"",x.facebook_url?'<a href="'+esc(x.facebook_url)+'" target="_blank" rel="noopener">Facebook</a>':"",x.linkedin_url?'<a href="'+esc(x.linkedin_url)+'" target="_blank" rel="noopener">LinkedIn</a>':"",x.contact_page_url?'<a href="'+esc(x.contact_page_url)+'" target="_blank" rel="noopener">Página de contacto</a>':""].filter(Boolean).join(" · ");return '<tr><td><strong>'+esc(x.name)+'</strong><br><span class="muted">'+(x.email?'<a href="mailto:'+esc(x.email)+'">'+esc(x.email)+'</a>':"Email ainda não disponível")+'</span><br><span class="muted">'+(links||"Outros contactos ainda não encontrados")+'</span>'+(x.contact_checked_at?'<br><small class="muted">Verificado: '+esc(date(x.contact_checked_at))+'</small>':"")+'</td><td>'+esc(x.company)+'</td><td>'+esc(x.market)+'</td><td>'+esc(x.segment)+'</td><td><span class="pill '+esc(x.consent_status)+'">'+esc(x.consent_status)+'</span></td><td><select data-status="'+x.id+'">'+["new","qualified","contacted","interested","customer","disqualified"].map(s=>'<option '+(x.status===s?"selected":"")+'>'+s+'</option>').join("")+'</select></td><td>'+(x.website?'<button class="secondary" data-enrich="'+x.id+'">Pesquisar contactos</button><br>':"")+'<button class="secondary" data-consent="'+x.id+'" data-value="'+(x.consent_status==="opted_in"?"opted_out":"opted_in")+'">'+(x.consent_status==="opted_in"?"Retirar consentimento":"Marcar consentimento")+'</button></td></tr>'}).join(""):"<tr><td colspan='7'>Nenhum contacto encontrado.</td></tr>";
 document.querySelectorAll("[data-status]").forEach(el=>el.onchange=async()=>{try{await api("/api/admin/sales-agent/leads/"+el.dataset.status,{method:"PATCH",body:JSON.stringify({status:el.value})});toast("Estado actualizado.");load()}catch(e){toast(e.message)}});
 document.querySelectorAll("[data-consent]").forEach(el=>el.onclick=async()=>{const warning=el.dataset.value==="opted_in"?"Confirma que este contacto autorizou receber emails?":"Retirar autorização de contacto por email?";if(!confirm(warning))return;try{await api("/api/admin/sales-agent/leads/"+el.dataset.consent,{method:"PATCH",body:JSON.stringify({consent_status:el.dataset.value,do_not_contact:el.dataset.value!=="opted_in"})});toast("Preferência actualizada.");load()}catch(e){toast(e.message)}});
 document.querySelectorAll("[data-enrich]").forEach(el=>el.onclick=async()=>{if(!confirm("Pesquisar apenas o website público deste contacto para encontrar email, telefone, WhatsApp e perfis sociais? Nenhuma mensagem será enviada e o consentimento não será alterado."))return;el.disabled=true;el.textContent="A pesquisar...";try{const r=await api("/api/admin/sales-agent/leads/"+el.dataset.enrich+"/enrich",{method:"POST"});toast(r.message||"Pesquisa concluída.");await load()}catch(e){toast(e.message);el.disabled=false;el.textContent="Pesquisar contactos"}});
}
function renderCampaigns(items){$("campaignsTable").innerHTML=items.length?items.map(x=>'<tr><td><strong>'+esc(x.name)+'</strong><br><span class="muted">'+esc(x.subject)+'</span></td><td>'+esc(x.market)+'</td><td>'+esc(x.language)+'</td><td><span class="pill '+esc(x.status)+'">'+esc(x.status)+'</span></td><td>'+Number(x.sent_count||0)+'</td><td>'+(x.status==="draft"?'<button data-approve="'+x.id+'">Aprovar</button>':x.status==="approved"?'<button data-send="'+x.id+'">Enviar campanha</button>':"—")+'</td></tr>').join(""):"<tr><td colspan='6'>Ainda não existem campanhas.</td></tr>";
 document.querySelectorAll("[data-approve]").forEach(b=>b.onclick=async()=>{if(!confirm("Aprovar esta campanha? A aprovação não envia emails."))return;try{await api("/api/admin/sales-agent/campaigns/"+b.dataset.approve+"/approve",{method:"POST"});toast("Campanha aprovada.");load()}catch(e){toast(e.message)}});
 document.querySelectorAll("[data-send]").forEach(b=>b.onclick=async()=>{if(!confirm("Enviar agora esta campanha apenas aos contactos elegíveis que autorizaram receber emails? Esta acção não pode ser anulada."))return;try{b.disabled=true;const r=await api("/api/admin/sales-agent/campaigns/"+b.dataset.send+"/send",{method:"POST"});toast("Fornecedor: "+(r.provider||"email")+". Aceites: "+r.sent+"; falhas: "+r.failed+"; incertos: "+(r.uncertain||0)+".");load()}catch(e){toast(e.message);b.disabled=false}});
}
$("leadForm").onsubmit=async ev=>{ev.preventDefault();const data=Object.fromEntries(new FormData(ev.currentTarget));try{await api("/api/admin/sales-agent/leads",{method:"POST",body:JSON.stringify(data)});ev.currentTarget.reset();toast("Contacto guardado.");load()}catch(e){toast(e.message)}};
$("campaignForm").onsubmit=async ev=>{ev.preventDefault();const data=Object.fromEntries(new FormData(ev.currentTarget));try{await api("/api/admin/sales-agent/campaigns",{method:"POST",body:JSON.stringify(data)});ev.currentTarget.reset();toast("Campanha guardada como rascunho.");load()}catch(e){toast(e.message)}};
$("deliveryFilter").onchange=()=>loadDeliveries().catch(e=>toast(e.message));
$("refreshBtn").onclick=()=>load().catch(e=>toast(e.message));$("leadSearch").oninput=()=>load().catch(e=>toast(e.message));
load().catch(e=>{toast(e.message);if(/autenticação|token|credenciais/i.test(e.message))location.replace("admin.html")});
