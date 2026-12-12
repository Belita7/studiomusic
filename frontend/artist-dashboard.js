"use strict";
const API="https://studiomusic.onrender.com";
const token=localStorage.getItem("access_token")||localStorage.getItem("token");
const auth={"Authorization":"Bearer "+token};
const el=id=>document.getElementById(id);
function status(id,msg,kind=""){el(id).textContent=msg;el(id).className="portal-status "+kind;}
async function api(path,options={}){const response=await fetch(API+path,{...options,headers:{...auth,...(options.headers||{})}});const data=await response.json().catch(()=>({}));if(!response.ok)throw new Error(data.detail||"Ocorreu um erro.");return data;}
const imageUploadState={avatar:false,cover:false};
function previewArtistImage(inputId,previewId){
 const file=el(inputId).files[0],preview=el(previewId);
 if(!file){preview.removeAttribute("src");preview.style.display="none";return;}
 if(!["image/jpeg","image/png","image/webp"].includes(file.type)||file.size>4*1024*1024){
  el(inputId).value="";status("profileStatus","Escolhe uma imagem JPG, PNG ou WebP com no máximo 4 MB.","portal-error");return;
 }
 preview.src=URL.createObjectURL(file);preview.style.display="block";
}
async function uploadArtistImage(kind,file){
 const form=new FormData();form.append("image",file);form.append("kind",kind);
 const result=await api("/api/artist/profile-image",{method:"POST",body:form});
 return result.secure_url;
}
el("artistAvatarFile")?.addEventListener("change",()=>previewArtistImage("artistAvatarFile","artistAvatarPreview"));
el("artistCoverFile")?.addEventListener("change",()=>previewArtistImage("artistCoverFile","artistCoverPreview"));
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
async function load(){if(!token){location.replace("login.html?next=artist-dashboard.html");return;}try{const d=await api("/api/artist/me");const p=d.profile||{};el("artistName").value=p.artist_name||"";el("artistBio").value=p.bio||"";el("artistAvatar").value=p.avatar_url||"";el("artistCover").value=p.cover_url||"";if(p.avatar_url){el("artistAvatarPreview").src=p.avatar_url;el("artistAvatarPreview").style.display="block";}if(p.cover_url){el("artistCoverPreview").src=p.cover_url;el("artistCoverPreview").style.display="block";}el("planInfo").textContent="Plano gratuito: "+d.limits.tracks_used+"/"+d.limits.tracks_max+" músicas utilizadas · máximo 20 MB por ficheiro. Publicações pendentes de aprovação não aparecem no catálogo.";const stats=d.stats||{};const fmt=n=>Number(n||0).toLocaleString("pt-PT");el("statPlays").textContent=fmt(stats.plays_total);el("statDownloads").textContent=fmt(stats.downloads_total);el("statFollowers").textContent=fmt(stats.followers_total);el("statApproved").textContent=fmt(stats.tracks_approved);el("statPending").textContent=fmt(stats.tracks_pending);el("myTracks").innerHTML=d.tracks.length?d.tracks.map(t=>'<div class="portal-track"><div><strong>'+esc(t.title)+'</strong><br><small>'+esc(t.genre)+' · '+esc(t.album_title||"Lançamentos")+'</small><div class="portal-track-metrics"><span>▶ '+fmt(t.play_count)+' reproduções</span><span>↓ '+fmt(t.download_count)+' downloads</span></div></div><small>'+esc(t.status)+" · "+Number(t.file_size/1048576).toFixed(1)+' MB</small></div>').join(""):"Ainda não publicaste músicas.";}catch(e){status("trackStatus",e.message,"portal-error");}}
el("profileForm").addEventListener("submit",async e=>{
 e.preventDefault();const button=el("profileForm").querySelector('button[type="submit"]');button.disabled=true;
 try{
  const avatarFile=el("artistAvatarFile").files[0],coverFile=el("artistCoverFile").files[0];
  if(avatarFile){status("profileStatus","A enviar a fotografia do artista...");el("artistAvatar").value=await uploadArtistImage("avatar",avatarFile);}
  if(coverFile){status("profileStatus","A enviar a capa do artista...");el("artistCover").value=await uploadArtistImage("cover",coverFile);}
  await api("/api/artist/profile",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({artist_name:el("artistName").value,bio:el("artistBio").value,avatar_url:el("artistAvatar").value||null,cover_url:el("artistCover").value||null})});
  el("artistAvatarFile").value="";el("artistCoverFile").value="";
  status("profileStatus","Perfil guardado com sucesso. As imagens foram alojadas no Cloudinary.","portal-success");
 }catch(err){status("profileStatus",err.message,"portal-error");}finally{button.disabled=false;}
});
el("trackForm").addEventListener("submit",async e=>{e.preventDefault();const file=el("trackForm").elements.audio.files[0];if(!file)return;if(file.size>20*1024*1024){status("trackStatus","O ficheiro ultrapassa 20 MB.","portal-error");return;}const cover=el("trackForm").elements.cover_image.files[0];if(cover&&cover.size>4*1024*1024){status("trackStatus","A capa ultrapassa 4 MB.","portal-error");return;}const data=new FormData(el("trackForm"));try{
 if(cover){
  status("trackStatus","A enviar a capa do álbum...");
  const coverUrl=await uploadArtistImage("album-cover",cover);
  data.delete("cover_image");data.append("cover_url",coverUrl);
 }
 status("trackStatus","A enviar a música...");
 const result=await api("/api/artist/tracks",{method:"POST",body:data});
 status("trackStatus",result.message,"portal-success");el("trackForm").reset();await load();
 }catch(err){status("trackStatus",err.message==="Failed to fetch"?"Não foi possível contactar o servidor. Verifica a ligação e tenta novamente.":err.message,"portal-error");}});

const promoState={artist:null,tracks:[],albums:[],prices:[],methods:[]};
function promoPrice(){
 const kind=el("promoKind").value,days=Number(el("promoDuration").value);
 const row=promoState.prices.find(x=>x.kind===kind&&Number(x.duration_days)===days);
 el("promoPrice").textContent=row?"Preço: "+Number(row.price_aoa).toLocaleString("pt-PT")+" AOA":"Preço ainda não definido pelo administrador.";
}
function promoTargets(){
 const kind=el("promoKind").value,select=el("promoTarget");
 let items=[];
 if(kind==="track")items=promoState.tracks.filter(x=>x.status==="approved").map(x=>({id:x.id,label:x.title}));
 if(kind==="album")items=promoState.albums.map(x=>({id:x.id,label:x.album_title}));
 if(kind==="artist"&&promoState.artist)items=[{id:"profile",label:promoState.artist.artist_name}];
 select.innerHTML=items.length?items.map(x=>'<option value="'+esc(x.id)+'">'+esc(x.label)+'</option>').join(""):'<option value="">Sem conteúdos disponíveis</option>';
}
async function renderPromoOrders(){
 try{
  const d=await api("/api/artist/promotions/orders");
  const host=el("promoOrders");
  host.innerHTML=d.orders.length?d.orders.map(o=>'<div class="portal-track"><div><strong>'+esc(o.target_label)+'</strong><br><small>'+esc(o.kind)+' · '+Number(o.duration_days)+' dias · '+Number(o.amount).toLocaleString("pt-PT")+' AOA</small></div><small>'+esc(o.status)+'</small></div>').join(""):'<p class="portal-help">Ainda não tens pedidos de promoção.</p>';
 }catch(e){el("promoOrders").textContent=e.message;}
}
async function initPromotions(){
 if(!token)return;
 try{
  const [artist,prices,methods]=await Promise.all([
   api("/api/artist/me"),fetch(API+"/api/africa/promotions/prices").then(r=>r.json()),
   api("/api/africa/promotions/payment-methods")
  ]);
  promoState.artist=artist.profile;promoState.tracks=artist.tracks||[];promoState.albums=artist.albums||[];
  promoState.prices=prices.prices||[];promoState.methods=methods.methods||[];
  el("promoMethod").innerHTML=promoState.methods.length?promoState.methods.map(m=>'<option value="'+esc(m.id)+'">'+esc(m.label)+'</option>').join(""):'<option value="">Nenhum método configurado</option>';
  promoTargets();promoPrice();await renderPromoOrders();
 }catch(e){status("promoStatus",e.message,"portal-error");}
}
el("promoKind")?.addEventListener("change",promoTargets);
el("promoDuration")?.addEventListener("change",promoPrice);
el("promoKind")?.addEventListener("change",promoPrice);
el("promoForm")?.addEventListener("submit",async e=>{
 e.preventDefault();
 const kind=el("promoKind").value;
 const target=el("promoTarget").value;
 if(!target){status("promoStatus","Não existe conteúdo disponível para promover.","portal-error");return;}
 try{
  status("promoStatus","A criar pedido...");
  const result=await api("/api/artist/promotions/orders",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({kind,target_id:target,duration_days:Number(el("promoDuration").value),payment_method:el("promoMethod").value})});
  const method=promoState.methods.find(m=>m.id===el("promoMethod").value);
  let msg=result.message+" Valor: "+Number(result.amount).toLocaleString("pt-PT")+" AOA.";
  if(method?.details)msg+=" Dados de pagamento: "+method.details;
  if(method?.wallet_address)msg+=" Carteira: "+method.wallet_address+" ("+method.network+").";
  status("promoStatus",msg,"portal-success");await renderPromoOrders();
 }catch(err){status("promoStatus",err.message,"portal-error");}
});

async function loadArtistNotifications(){
 const host=el("artistNotificationList");
 try{
  const data=await api("/api/notifications");
  const items=data.notifications||[];
  const unread=Number(data.unread_count||0);
  const heading=el("artistNotifications").querySelector("h2");
  heading.textContent=unread?"Notificações ("+unread+" por ler)":"Notificações";
  host.innerHTML=items.length?items.map(n=>'<article class="portal-track"><div><strong>'+esc(n.title)+'</strong><p class="portal-help">'+esc(n.message)+'</p><small>'+esc(new Date(n.created_at).toLocaleString("pt-PT"))+(n.read_at?" · Lida":" · Por ler")+'</small></div>'+(n.read_at?'':'<button type="button" class="portal-button" data-notification-read="'+Number(n.id)+'">Marcar como lida</button>')+'</article>').join(""):'<p class="portal-help">Ainda não tens notificações. Avisaremos quando uma música for aprovada ou quando alguém seguir o teu perfil.</p>';
 }catch(error){host.textContent=error.message;}
}
el("artistNotificationList")?.addEventListener("click",async event=>{
 const button=event.target.closest("[data-notification-read]");
 if(!button)return;
 button.disabled=true;
 try{await api("/api/notifications/"+Number(button.dataset.notificationRead)+"/read",{method:"PATCH"});await loadArtistNotifications();}
 catch(error){button.disabled=false;alert(error.message);}
});
el("markNotificationsRead")?.addEventListener("click",async()=>{
 const button=el("markNotificationsRead");button.disabled=true;
 try{await api("/api/notifications/read-all",{method:"PATCH"});await loadArtistNotifications();}
 catch(error){alert(error.message);}
 finally{button.disabled=false;}
});

load();
loadArtistNotifications();
initPromotions();
