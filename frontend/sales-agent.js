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
 const [o,l,c,e,p,legal]=await Promise.all([api("/api/admin/sales-agent/overview"),api("/api/admin/sales-agent/leads"),api("/api/admin/sales-agent/campaigns"),api("/api/admin/sales-agent/events"),api("/api/admin/sales-agent/prospecting"),api("/api/admin/sales-agent/legal/reviews?status="+encodeURIComponent($("legalReviewFilter")?.value||"all")+"&limit=300")]);
 $("leadTotal").textContent=o.leads.total;$("leadNew").textContent=o.leads.new_count;$("leadInterested").textContent=o.leads.interested;$("leadCustomers").textContent=o.leads.customers;$("leadEligible").textContent=o.leads.eligible;$("emailsSent").textContent=o.campaigns.sent;
 $("deliveryStatus").textContent=o.delivery_configured?(o.delivery_provider==="brevo"?"Brevo configurado. Os eventos de entrega, abertura, cliques e devoluções são recebidos automaticamente.":"Serviço SMTP detectado. O envio continua condicionado à aprovação e aos consentimentos."):"Envio desactivado: falta configurar as credenciais do Brevo ou SMTP no servidor.";
 renderLeads(l.leads);renderLegalReviews(legal.reviews||[]);renderCampaigns(c.campaigns);renderProspects(p.prospects);await loadDeliveries();$("events").innerHTML=e.events.length?e.events.map(x=>'<div class="event"><strong>'+esc(x.event_type)+'</strong> · '+esc(x.lead_name||x.campaign_name||"Sistema")+' · '+esc(x.details)+' <span class="muted">'+esc(date(x.created_at))+'</span></div>').join(""):"<p class='muted'>Ainda não existem actividades.</p>";
}
const brevoEventLabel=value=>({sent:"Aceite pelo Brevo",delivered:"Entregue",opened:"Aberto",clicked:"Clicado",soft_bounce:"Devolução temporária",hard_bounce:"Devolução permanente",invalid_email:"Email inválido",blocked:"Bloqueado",spam:"Marcado como spam",error:"Erro",deferred:"Adiado",unsubscribed:"Cancelado"}[value]||"A aguardar evento");
async function loadDeliveries(){
 const status=$("deliveryFilter").value;
 const data=await api("/api/admin/sales-agent/deliveries?status="+encodeURIComponent(status)+"&limit=300");
 const totals=data.totals||{},provider=data.provider_totals||{};
 for(const key of ["sent","failed","unknown","sending","pending","skipped"]) $("delivery"+key[0].toUpperCase()+key.slice(1)).textContent=totals[key]||0;
 for(const [key,id] of [["delivered","brevoDelivered"],["opened","brevoOpened"],["clicked","brevoClicked"],["bounced","brevoBounced"]]) $(id).textContent=provider[key]||0;
 $("deliveriesTable").innerHTML=data.deliveries.length?data.deliveries.map(x=>'<tr><td><strong>'+esc(x.lead_name)+'</strong><br><span class="muted">'+esc(x.lead_email)+'</span></td><td>'+esc(x.campaign_name)+'</td><td><span class="pill '+esc(x.status)+'">'+esc(x.status)+'</span></td><td><strong>'+esc(brevoEventLabel(x.brevo_status))+'</strong><br><span class="muted">'+esc(date(x.brevo_event_at))+'</span></td><td>'+Number(x.attempts||0)+'</td><td>'+esc(date(x.updated_at))+'</td><td>'+esc(x.last_error||"—")+'</td><td>'+(x.status==="unknown"?'<button class="secondary" data-review="'+x.id+'" data-outcome="sent">Confirmar enviado</button> <button class="secondary" data-review="'+x.id+'" data-outcome="failed">Confirmar não enviado</button>':"—")+'</td></tr>').join(""):"<tr><td colspan='8'>Não existem entregas para este filtro.</td></tr>";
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
const selectedApprovedProspectIds=new Set();
function updateApprovedSelection(){
 const count=selectedApprovedProspectIds.size;
 const button=$("deleteSelectedApprovedProspects");
 button.disabled=count===0;
 button.textContent="Apagar seleccionados ("+count+")";
}
function renderProspects(items){
 const host=$("prospectingResults");
 const approved=items.filter(x=>x.status==="approved");
 host.innerHTML=items.length?items.map(x=>'<article class="event"><div>'+(x.status==="approved"?'<label><input type="checkbox" data-approved-select="'+x.id+'" '+(selectedApprovedProspectIds.has(String(x.id))?'checked':"")+'> Seleccionar</label> ':"")+'<strong>'+esc(x.name)+'</strong> · '+esc(x.segment.replaceAll("_"," "))+' · '+esc(x.country)+'</div><br><span class="muted">Adequação: '+Number(x.fit_score||0)+'/100 · Perfil: '+esc(x.profile_type)+'</span><p>'+esc(x.summary)+'</p><p>'+(x.website?'<a href="'+esc(x.website)+'" target="_blank" rel="noopener">Website / perfil</a> · ':"")+'<a href="'+esc(x.source_url)+'" target="_blank" rel="noopener">Fonte pública</a></p><div>'+(x.status==="new"?'<button class="secondary" data-prospect-review="'+x.id+'" data-status="approved">Aprovar oportunidade</button> <button class="secondary" data-prospect-review="'+x.id+'" data-status="rejected">Rejeitar</button>':('<span class="pill">'+esc(x.status==="approved"?"Aprovada":"Rejeitada")+'</span>'))+(x.status==="approved"?' <button class="secondary" data-delete-approved="'+x.id+'">Apagar</button>':"")+'</div></article>').join(""):"<p class='muted'>Ainda não existem oportunidades. Executa uma pesquisa para começar.</p>";
 host.querySelectorAll("[data-approved-select]").forEach(box=>box.onchange=()=>{const id=String(box.dataset.approvedSelect);if(box.checked)selectedApprovedProspectIds.add(id);else selectedApprovedProspectIds.delete(id);updateApprovedSelection()});
 host.querySelectorAll("[data-delete-approved]").forEach(button=>button.onclick=async()=>{
  const id=Number(button.dataset.deleteApproved);
  if(!confirm("Apagar este contacto aprovado? O contacto CRM associado também será removido se não tiver registos de consentimento ou entregas."))return;
  button.disabled=true;
  try{const r=await api("/api/admin/sales-agent/prospecting/approved",{method:"POST",body:JSON.stringify({ids:[id]})});selectedApprovedProspectIds.delete(String(id));toast("Apagados: "+r.deleted_prospects+"; preservados por auditoria: "+r.skipped+".");await load()}
  catch(e){toast(e.message);button.disabled=false}
 });
 host.querySelectorAll("[data-prospect-review]").forEach(b=>b.onclick=async()=>{
  const status=b.dataset.status;
  if(!confirm("Confirmas esta decisão? A aprovação não autoriza o envio de emails."))return;
  b.disabled=true;
  try{await api("/api/admin/sales-agent/prospecting/"+b.dataset.prospectReview,{method:"PATCH",body:JSON.stringify({status})});toast(status==="approved"?"Oportunidade aprovada e adicionada aos contactos.":"Oportunidade rejeitada.");try{await load()}catch(refreshError){toast("A decisão foi guardada, mas a lista não actualizou. Actualiza a página.")}}
  catch(e){toast(e.message);b.disabled=false}
 });
 updateApprovedSelection();
 $("selectAllApprovedProspects").disabled=approved.length===0;
}
$("selectAllApprovedProspects").onclick=()=>{
 document.querySelectorAll("[data-approved-select]").forEach(box=>{box.checked=true;selectedApprovedProspectIds.add(String(box.dataset.approvedSelect))});
 updateApprovedSelection();
};
$("deleteSelectedApprovedProspects").onclick=async()=>{
 const ids=[...selectedApprovedProspectIds].map(Number).filter(Number.isInteger);
 if(!ids.length)return;
 if(!confirm("Apagar "+ids.length+" contactos aprovados seleccionados? Os que tiverem registos de consentimento ou entregas serão preservados."))return;
 const button=$("deleteSelectedApprovedProspects");button.disabled=true;
 try{const r=await api("/api/admin/sales-agent/prospecting/approved",{method:"POST",body:JSON.stringify({ids})});selectedApprovedProspectIds.clear();toast("Apagados: "+r.deleted_prospects+" oportunidades; "+r.deleted_contacts+" contactos CRM. Preservados por auditoria: "+r.skipped+".");await load()}
 catch(e){toast(e.message);button.disabled=false;updateApprovedSelection()}
};
$("prospectingForm").onsubmit=async ev=>{ev.preventDefault();const form=ev.currentTarget;const data=Object.fromEntries(new FormData(form));data.segments=[...form.querySelectorAll('input[name="segments"]:checked')].map(x=>x.value);data.limit=Number(data.limit);if(!data.segments.length){toast("Selecciona pelo menos um segmento.");return}const b=$("prospectingBtn");b.disabled=true;b.textContent="A IA está a pesquisar...";try{const r=await api("/api/admin/sales-agent/prospecting/search",{method:"POST",body:JSON.stringify(data)});renderProspectingDiagnostics(r);renderProspects(r.prospects||[]);toast("Fontes: "+(r.sources||0)+"; candidatos IA: "+(r.found||0)+"; guardados: "+(r.saved||0)+".")}catch(e){$("prospectingDiagnostics").innerHTML="<p class=\"muted\">A pesquisa falhou: "+esc(e.message)+"</p>";toast(e.message)}finally{b.disabled=false;b.textContent="Pesquisar potenciais clientes com IA"}};
const selectedFirstEmailIds=new Set();
function legalStatusLabel(status){
 return ({eligible:"Elegível",review_required:"Revisão necessária",blocked:"Bloqueado",not_reviewed:"Não avaliado"}[status]||status||"Não avaliado");
}
function renderLegalReviews(items){
 const counts={eligible:0,review_required:0,blocked:0,not_reviewed:0};
 items.forEach(x=>{const s=x.legal_review_status||"not_reviewed";if(Object.prototype.hasOwnProperty.call(counts,s))counts[s]++});
 $("legalEligible").textContent=counts.eligible;$("legalReviewRequired").textContent=counts.review_required;$("legalBlocked").textContent=counts.blocked;$("legalNotReviewed").textContent=counts.not_reviewed;
 $("legalReviewsTable").innerHTML=items.length?items.map(x=>{
  let sources=[];try{sources=Array.isArray(x.legal_sources)?x.legal_sources:(typeof x.legal_sources==="string"?JSON.parse(x.legal_sources||"[]"):[])}catch{}
  const links=Array.isArray(sources)?sources.map(s=>{if(!s||!s.url)return "";let host=s.title||s.url;try{host=s.title||new URL(s.url).hostname}catch{}return '<a href="'+esc(s.url)+'" target="_blank" rel="noopener">'+esc(host)+'</a>'}).filter(Boolean).join("<br>"):"";
  const status=x.legal_review_status||"not_reviewed";
  return '<tr><td><strong>'+esc(x.name)+'</strong><br><span class="muted">'+esc(x.email||"Sem email")+'</span><br>'+esc(x.legal_country||x.country||"País desconhecido")+'</td><td><span class="pill '+esc(status)+'">'+esc(legalStatusLabel(status))+'</span></td><td>'+esc(x.legal_recipient_type||"Não identificado")+'</td><td>'+esc(x.legal_basis||"—")+'</td><td>'+esc(x.legal_reason||"Ainda sem avaliação")+'</td><td>'+(links||"Sem fontes oficiais registadas")+'</td><td>'+esc(date(x.legal_reviewed_at))+'<br><small class="muted">Expira: '+esc(date(x.legal_review_expires_at))+'</small></td></tr>';
 }).join(""):"<tr><td colspan=\"7\">Não existem contactos nesta classificação.</td></tr>";
}
async function runLegalReview(id,button){
 if(!confirm("Iniciar pesquisa de legislação e orientações oficiais para este contacto? A avaliação não envia emails nem aprova campanhas."))return;
 button.disabled=true;const previous=button.textContent;button.textContent="A pesquisar fontes oficiais...";
 try{const result=await api("/api/admin/sales-agent/legal/review/"+id,{method:"POST"});toast("Avaliação concluída: "+legalStatusLabel(result.status)+". "+(result.message||""));await load()}
 catch(e){toast(e.message);button.disabled=false;button.textContent=previous}
}
function renderLeads(items){const q=($("leadSearch").value||"").toLowerCase();const seenIdentity=new Map();const duplicateOf=new Map();items.forEach(row=>{let identity="";try{if(row.website){const host=new URL(row.website).hostname.toLowerCase().replace(/^www\\./,"");if(host)identity="domain:"+host}}catch{}if(!identity){const norm=v=>String(v||"").normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]/g,"");identity="name:"+norm(row.company||row.name)}if(identity.length>5){if(seenIdentity.has(identity))duplicateOf.set(String(row.id),seenIdentity.get(identity));else seenIdentity.set(identity,row.id)}});const filtered=items.filter(x=>(x.name+" "+(x.email||"")+" "+x.company+" "+(x.phone||"")).toLowerCase().includes(q));$("leadsTable").innerHTML=filtered.length?filtered.map(x=>{const links=[x.phone?'<a href="tel:'+esc(x.phone)+'">Telefone: '+esc(x.phone)+'</a>':"",x.whatsapp?'<a href="'+esc(x.whatsapp)+'" target="_blank" rel="noopener">WhatsApp</a>':"",x.instagram_url?'<a href="'+esc(x.instagram_url)+'" target="_blank" rel="noopener">Instagram</a>':"",x.facebook_url?'<a href="'+esc(x.facebook_url)+'" target="_blank" rel="noopener">Facebook</a>':"",x.linkedin_url?'<a href="'+esc(x.linkedin_url)+'" target="_blank" rel="noopener">LinkedIn</a>':"",x.contact_page_url?'<a href="'+esc(x.contact_page_url)+'" target="_blank" rel="noopener">Página de contacto</a>':""].filter(Boolean).join(" · ");return '<tr><td>'+(x.email&&x.consent_status!=="opted_out"&&!x.do_not_contact?'<input type="checkbox" aria-label="Seleccionar '+esc(x.name)+'" data-select-first-email="'+x.id+'" '+(selectedFirstEmailIds.has(String(x.id))?'checked':"")+'>':"")+'</td><td><strong>'+esc(x.name)+'</strong>'+(duplicateOf.has(String(x.id))?'<br><span class="muted">Possível duplicado do contacto #'+duplicateOf.get(String(x.id))+'</span>':"")+'<br><span class="muted">'+(x.email?'<a href="mailto:'+esc(x.email)+'">'+esc(x.email)+'</a>':"Email ainda não disponível")+'</span><br><span class="muted">'+(links||"Outros contactos ainda não encontrados")+'</span>'+(x.contact_checked_at?'<br><small class="muted">Verificado: '+esc(date(x.contact_checked_at))+'</small>':"")+'</td><td>'+esc(x.company)+'</td><td>'+esc(x.market)+'</td><td>'+esc(x.segment)+'</td><td><span class="pill '+(x.consent_verified&&x.consent_status==="opted_in"?"opted_in":"unknown")+'">'+(x.consent_verified&&x.consent_status==="opted_in"?"Autorização comprovada":x.consent_status==="opted_out"?"Não autorizado":"Sem prova de autorização")+'</span>'+(x.consent_verified&&x.consent_confirmed_at?'<br><small class="muted">Confirmada em '+esc(date(x.consent_confirmed_at))+' · '+esc(x.consent_confirmation_source||"formulário")+'</small>':"")+'</td><td><select data-status="'+x.id+'">'+["new","qualified","contacted","interested","customer","disqualified"].map(s=>'<option '+(x.status===s?"selected":"")+'>'+s+'</option>').join("")+'</select></td><td>'+(x.country?'<button class="secondary" data-legal-review="'+x.id+'">Avaliar legalidade B2B</button><br>':'<span class="muted">Indica o país para avaliação legal</span><br>')+(x.website?'<button class="secondary" data-enrich="'+x.id+'">Pesquisar contactos</button><br>':"")+(x.email&&x.consent_status!=="opted_out"&&!x.do_not_contact?'<button class="secondary" data-first-email="'+x.id+'">Escrever 1.º email</button><br>':"")+(x.email&&!x.consent_verified&&x.consent_status!=="opted_out"&&!x.do_not_contact?'<button class="secondary" data-consent-request="'+x.id+'">Preparar formulário</button><br>':"")+(x.consent_status==="opted_in"&&x.consent_verified?'<button class="secondary" data-consent="'+x.id+'">Retirar consentimento</button>':"")+( !x.email&&(x.phone||x.whatsapp||x.instagram_url||x.facebook_url||x.linkedin_url)?'<button class="secondary" data-first-contact="'+x.id+'">Preparar primeira abordagem</button>':"")+'</td></tr>'}).join(""):"<tr><td colspan='8'>Nenhum contacto encontrado.</td></tr>";
 document.querySelectorAll("[data-status]").forEach(el=>el.onchange=async()=>{try{await api("/api/admin/sales-agent/leads/"+el.dataset.status,{method:"PATCH",body:JSON.stringify({status:el.value})});toast("Estado actualizado.");load()}catch(e){toast(e.message)}});
 document.querySelectorAll("[data-consent]").forEach(el=>el.onclick=async()=>{if(!confirm("Retirar a autorização deste contacto? O contacto deixará de ser elegível para campanhas."))return;try{await api("/api/admin/sales-agent/leads/"+el.dataset.consent,{method:"PATCH",body:JSON.stringify({consent_status:"opted_out",do_not_contact:true})});toast("Autorização retirada.");load()}catch(e){toast(e.message)}});
 document.querySelectorAll("[data-first-contact]").forEach(el=>el.onclick=async()=>{const row=items.find(x=>String(x.id)===el.dataset.firstContact);if(!row)return;const draft="Olá! Somos da StudioMusic.AI, uma plataforma angolana de criação musical com inteligência artificial. Encontrámos o vosso trabalho e gostaríamos de apresentar a plataforma e conhecer melhor as vossas actividades. Se fizer sentido, podemos enviar informações sobre a plataforma e explicar como autorizar futuras novidades por email. Podem conhecer-nos em https://studiomusic-r63.pages.dev. Obrigado!\\n\\nStudioMusic.AI — Angola para o mundo!";try{await navigator.clipboard.writeText(draft);toast("Mensagem copiada. Abre um dos canais públicos deste contacto e envia-a manualmente.");}catch{window.prompt("Copia a mensagem e envia manualmente pelo canal público:",draft);}});
 document.querySelectorAll("[data-select-first-email]").forEach(el=>el.onchange=()=>{if(el.checked)selectedFirstEmailIds.add(String(el.dataset.selectFirstEmail));else selectedFirstEmailIds.delete(String(el.dataset.selectFirstEmail));const count=selectedFirstEmailIds.size;const button=$("bulkFirstEmail");if(button)button.textContent="Preparar 1.º email para "+count+" seleccionado(s)";});
 const selectAllButton=$("selectAllFirstEmails");if(selectAllButton)selectAllButton.onclick=()=>{items.filter(x=>x.email&&x.consent_status!=="opted_out"&&!x.do_not_contact).forEach(x=>selectedFirstEmailIds.add(String(x.id)));renderLeads(items);};const bulkButton=$("bulkFirstEmail");if(bulkButton)bulkButton.onclick=()=>{const selected=items.filter(x=>selectedFirstEmailIds.has(String(x.id))&&x.email&&x.consent_status!=="opted_out"&&!x.do_not_contact);if(!selected.length){toast("Selecciona contactos com email disponível.");return;}if(selected.length>15){toast("Selecciona no máximo 15 contactos por lote para evitar limites do aplicativo de email.");return;}if(!confirm("Preparar um único email de apresentação para "+selected.length+" contactos? Os destinatários ficarão em BCC (cópia oculta). O email será apenas aberto como rascunho no teu aplicativo; terás de rever e carregar em Enviar. Isto não autoriza campanhas futuras."))return;const bcc=selected.map(x=>x.email.trim()).join(",");const subject="Apresentação StudioMusic.AI";const body="Olá!\\n\\nSomos da StudioMusic.AI, uma plataforma angolana de criação musical com inteligência artificial. Estamos a apresentar a plataforma a profissionais e organizações do sector musical e gostaríamos de partilhar esta informação convosco.\\n\\nSe tiverem interesse em receber futuras novidades ou informações comerciais por email, poderemos enviar um formulário próprio para autorização. Este contacto inicial não vos inscreve em campanhas nem pressupõe consentimento para mensagens futuras.\\n\\nPodem conhecer-nos em https://studiomusic-r63.pages.dev.\\n\\nObrigado,\\nStudioMusic.AI — Angola para o mundo!";window.location.href="mailto:?bcc="+encodeURIComponent(bcc)+"&subject="+encodeURIComponent(subject)+"&body="+encodeURIComponent(body);toast("Rascunho em BCC preparado. Confirma os destinatários e envia manualmente.");};
 document.querySelectorAll("[data-first-email]").forEach(el=>el.onclick=()=>{const row=items.find(x=>String(x.id)===el.dataset.firstEmail);if(!row||!row.email)return;const subject="Apresentação StudioMusic.AI";const body="Olá!\\n\\nSomos da StudioMusic.AI, uma plataforma angolana de criação musical com inteligência artificial. Encontrámos o vosso trabalho e gostaríamos de apresentar brevemente a plataforma e perceber se poderá ser útil para a vossa actividade.\\n\\nSe tiverem interesse em receber futuras novidades ou informações comerciais por email, responderemos com um formulário próprio para autorização. Este primeiro contacto não vos inscreve em campanhas nem pressupõe consentimento para mensagens futuras.\\n\\nPodem conhecer-nos em https://studiomusic-r63.pages.dev.\\n\\nObrigado,\\nStudioMusic.AI — Angola para o mundo!";window.location.href="mailto:"+encodeURIComponent(row.email)+"?subject="+encodeURIComponent(subject)+"&body="+encodeURIComponent(body);toast("A abrir o teu aplicativo de email para reveres e enviares manualmente.");});
 const bulkCountButton=$("bulkFirstEmail");if(bulkCountButton)bulkCountButton.textContent="Preparar 1.º email para "+selectedFirstEmailIds.size+" seleccionado(s)";
 document.querySelectorAll("[data-consent-request]").forEach(el=>el.onclick=async()=>{if(!confirm("Criar um link individual para o próprio contacto confirmar a autorização? O link não será enviado automaticamente."))return;el.disabled=true;try{const r=await api("/api/admin/sales-agent/leads/"+el.dataset.consentRequest+"/consent-request",{method:"POST"});const draft="Olá! Somos da StudioMusic.AI. Gostaríamos de lhe apresentar a nossa plataforma e, caso tenha interesse, convidá-lo(a) a autorizar a recepção de novidades e informações comerciais por email. A autorização é voluntária e pode ser retirada a qualquer momento. Formulário: "+r.consent_url+"\n\nStudioMusic.AI — Angola para o mundo!";try{await navigator.clipboard.writeText(draft);toast("Link e mensagem copiados. Envia manualmente ao contacto.");}catch{window.prompt("Copia esta mensagem e envia manualmente:",draft);}await load()}catch(e){toast(e.message);el.disabled=false}});

 document.querySelectorAll("[data-legal-review]").forEach(el=>el.onclick=()=>runLegalReview(el.dataset.legalReview,el));
 document.querySelectorAll("[data-enrich]").forEach(el=>el.onclick=async()=>{if(!confirm("Pesquisar apenas o website público deste contacto para encontrar email, telefone, WhatsApp e perfis sociais? Nenhuma mensagem será enviada e o consentimento não será alterado."))return;el.disabled=true;el.textContent="A pesquisar...";try{const r=await api("/api/admin/sales-agent/leads/"+el.dataset.enrich+"/enrich",{method:"POST"});toast(r.message||"Pesquisa concluída.");await load()}catch(e){toast(e.message);el.disabled=false;el.textContent="Pesquisar contactos"}});
}
function renderCampaigns(items){$("campaignsTable").innerHTML=items.length?items.map(x=>'<tr><td><strong>'+esc(x.name)+'</strong><br><span class="muted">'+esc(x.subject)+'</span></td><td>'+esc(x.market)+'</td><td>'+esc(x.language)+'</td><td><span class="pill '+esc(x.status)+'">'+esc(x.status)+'</span></td><td>'+Number(x.sent_count||0)+'</td><td>'+(x.status==="draft"?'<button data-approve="'+x.id+'">Aprovar</button>':x.status==="approved"?'<button data-send="'+x.id+'">Enviar campanha</button>':"—")+'</td></tr>').join(""):"<tr><td colspan='6'>Ainda não existem campanhas.</td></tr>";
 document.querySelectorAll("[data-approve]").forEach(b=>b.onclick=async()=>{if(!confirm("Aprovar esta campanha? A aprovação não envia emails."))return;try{await api("/api/admin/sales-agent/campaigns/"+b.dataset.approve+"/approve",{method:"POST"});toast("Campanha aprovada.");load()}catch(e){toast(e.message)}});
 document.querySelectorAll("[data-send]").forEach(b=>b.onclick=async()=>{if(!confirm("Enviar agora esta campanha apenas aos contactos elegíveis que autorizaram receber emails? Esta acção não pode ser anulada."))return;try{b.disabled=true;const r=await api("/api/admin/sales-agent/campaigns/"+b.dataset.send+"/send",{method:"POST"});toast("Fornecedor: "+(r.provider||"email")+". Aceites: "+r.sent+"; falhas: "+r.failed+"; incertos: "+(r.uncertain||0)+".");load()}catch(e){toast(e.message);b.disabled=false}});
}
$("leadForm").onsubmit=async ev=>{ev.preventDefault();const data=Object.fromEntries(new FormData(ev.currentTarget));try{await api("/api/admin/sales-agent/leads",{method:"POST",body:JSON.stringify(data)});ev.currentTarget.reset();toast("Contacto guardado.");load()}catch(e){toast(e.message)}};
$("campaignForm").onsubmit=async ev=>{ev.preventDefault();const data=Object.fromEntries(new FormData(ev.currentTarget));try{await api("/api/admin/sales-agent/campaigns",{method:"POST",body:JSON.stringify(data)});ev.currentTarget.reset();toast("Campanha guardada como rascunho.");load()}catch(e){toast(e.message)}};
$("deleteApprovedProspectsBtn").onclick=async()=>{
 if(!confirm("Apagar TODAS as oportunidades aprovadas e os contactos criados pela IA? Contactos com consentimento registado ou histórico de entregas serão preservados. Esta operação não pode ser anulada."))return;
 const button=$("deleteApprovedProspectsBtn");button.disabled=true;
 try{const r=await api("/api/admin/sales-agent/prospecting/approved",{method:"POST"});toast("Oportunidades removidas: "+Number(r.deleted_prospects||0)+"; contactos CRM apagados: "+Number(r.deleted_contacts||0)+"; preservados por auditoria: "+Number(r.skipped||0)+".");await load();}
 catch(e){toast(e.message)}finally{button.disabled=false}
};
$("clearEventsBtn").onclick=async()=>{
 if(!confirm("Limpar o histórico operacional recente? Serão preservados os registos de consentimento, emails, entregas e auditoria de campanhas."))return;
 const button=$("clearEventsBtn");button.disabled=true;
 try{const r=await api("/api/admin/sales-agent/events",{method:"DELETE"});const feed=await api("/api/admin/sales-agent/events");$("events").innerHTML=feed.events.length?feed.events.map(x=>'<div class="event"><strong>'+esc(x.event_type)+'</strong> · '+esc(x.lead_name||x.campaign_name||"Sistema")+' · '+esc(x.details)+' <span class="muted">'+esc(date(x.created_at))+'</span></div>').join(""):"<p class='muted'>Ainda não existem actividades.</p>";toast("Histórico limpo: "+Number(r.deleted||0)+" eventos removidos. Auditoria preservada.");}
 catch(e){toast(e.message)}finally{button.disabled=false}
};
$("legalReviewFilter").onchange=()=>load().catch(e=>toast(e.message));
$("deliveryFilter").onchange=()=>loadDeliveries().catch(e=>toast(e.message));
$("refreshBtn").onclick=()=>load().catch(e=>toast(e.message));$("leadSearch").oninput=()=>load().catch(e=>toast(e.message));
load().catch(e=>{toast(e.message);if(/autenticação|token|credenciais/i.test(e.message))location.replace("admin.html")});
