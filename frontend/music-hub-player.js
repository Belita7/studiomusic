"use strict";
(() => {
 const API="https://studiomusic.onrender.com";
 const frame=document.getElementById("hubContent"),audio=document.getElementById("hgpAudio");
 const $=id=>document.getElementById(id);
 let queue=[],index=-1,current=null,shuffle=false,repeat="all";
 const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const mediaUrl=v=>v?(v.startsWith("/")?API+v:v):"";
 const title=t=>t?.title||"Sem título",artist=t=>t?.artist_name||t?.owner_name||"Artista independente";
 const time=s=>Number.isFinite(s)?Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0"):"0:00";
 function render(){
  $("hgpTitle").textContent=current?title(current):"Africa Music";
  $("hgpArtist").textContent=current?artist(current):"Escolhe uma música para começar";
  $("hgpCover").src=current?(current.album_cover_url||current.cover_url||current.avatar_url||"studiomusic-icon.svg"):"studiomusic-icon.svg";
  $("hgpPlay").innerHTML='<span class="material-icons">'+(!audio.paused?"pause":"play_arrow")+'</span>';
  $("hgpCurrent").textContent=time(audio.currentTime||0);$("hgpDuration").textContent=time(audio.duration||0);
  $("hgpProgress").value=audio.duration?Math.round(audio.currentTime/audio.duration*1000):0;
  $("hgpShuffle").classList.toggle("active",shuffle);
  $("hgpRepeat").classList.toggle("active",repeat==="all");$("hgpRepeatOne").classList.toggle("active",repeat==="one");
  renderQueue();
 }
 function renderQueue(){
  const host=$("hgpQueue");
  host.innerHTML=queue.map((t,i)=>'<button type="button" data-queue-index="'+i+'" class="'+(i===index?'current':'')+'">'+(i+1)+'. '+esc(title(t))+' — '+esc(artist(t))+'</button>').join("")||'<span>Fila vazia</span>';
 }
 function setMediaSession(){
  if(!("mediaSession" in navigator)||!current)return;
  try{
   navigator.mediaSession.metadata=new MediaMetadata({title:title(current),artist:artist(current),album:current.album_title||"Africa Music",artwork:[{src:$("hgpCover").src,sizes:"512x512",type:"image/jpeg"}]});
   navigator.mediaSession.playbackState=audio.paused?"paused":"playing";
   const handlers={play:()=>audio.play(),pause:()=>audio.pause(),previoustrack:()=>step(-1),nexttrack:()=>step(1),seekbackward:d=>audio.currentTime=Math.max(0,audio.currentTime-(d.seekOffset||10)),seekforward:d=>audio.currentTime=Math.min(audio.duration||Infinity,audio.currentTime+(d.seekOffset||10)),seekto:d=>{if(Number.isFinite(d.seekTime))audio.currentTime=d.seekTime;}};
   for(const [name,fn] of Object.entries(handlers)){try{navigator.mediaSession.setActionHandler(name,fn);}catch(_){}}
  }catch(_){}
 }
 function playAt(i){
  if(!queue.length)return;
  index=(i+queue.length)%queue.length;current=queue[index];
  const src=mediaUrl(current.audio_url||current.stream_url);
  if(!src)return;
  audio.src=src;audio.load();
  audio.play().then(()=>{render();setMediaSession();}).catch(()=>{render();});
  render();setMediaSession();
 }
 function step(direction){
  if(!queue.length)return;
  if(shuffle&&queue.length>1){let next=index;while(next===index)next=Math.floor(Math.random()*queue.length);playAt(next);return;}
  if(direction<0&&index<=0){if(repeat==="all")playAt(queue.length-1);return;}
  if(direction>0&&index>=queue.length-1){if(repeat==="all")playAt(0);else{audio.pause();audio.currentTime=0;render();}return;}
  playAt(index+direction);
 }
 function receive(data){
  if(!data||data.type!=="africa-music:play")return;
  const incoming=Array.isArray(data.tracks)?data.tracks:[data.track];
  if(!data.track)return;
  if(incoming.length){queue=incoming.slice();const found=queue.findIndex(t=>String(t.id)===String(data.track.id));index=found;}
  else{queue=[data.track];index=0;}
  current=data.track;
  const foundIndex=queue.findIndex(t=>String(t.id)===String(data.track.id));
  if(foundIndex>=0)index=foundIndex;
  playAt(index>=0?index:0);
 }
 window.addEventListener("message",event=>{
  if(event.source!==frame.contentWindow||event.origin!==location.origin)return;
  receive(event.data);
 });
 $("hgpPlay").addEventListener("click",()=>{if(!current)return;if(audio.paused)audio.play().catch(()=>{});else audio.pause();render();setMediaSession();});
 $("hgpPrev").addEventListener("click",()=>step(-1));$("hgpNext").addEventListener("click",()=>step(1));
 $("hgpShuffle").addEventListener("click",()=>{shuffle=!shuffle;render();});
 $("hgpRepeat").addEventListener("click",()=>{repeat=repeat==="all"?"off":"all";if(repeat==="all")$("hgpRepeatOne").classList.remove("active");render();});
 $("hgpRepeatOne").addEventListener("click",()=>{repeat=repeat==="one"?"off":"one";if(repeat==="one")$("hgpRepeat").classList.remove("active");render();});
 $("hgpBack").addEventListener("click",()=>audio.currentTime=Math.max(0,audio.currentTime-10));
 $("hgpForward").addEventListener("click",()=>audio.currentTime=Math.min(audio.duration||Infinity,audio.currentTime+10));
 $("hgpProgress").addEventListener("input",e=>{if(audio.duration)audio.currentTime=audio.duration*Number(e.target.value)/1000;});
 $("hgpVolume").addEventListener("input",e=>audio.volume=Number(e.target.value));
 $("hgpQueueToggle").addEventListener("click",()=>$("hgpQueue").classList.toggle("open"));
 $("hgpQueue").addEventListener("click",e=>{const b=e.target.closest("[data-queue-index]");if(b)playAt(Number(b.dataset.queueIndex));});
 audio.volume=.8;

 // Mostrar Entrar ou Sair conforme a sessão real do utilizador.
 const authLink=document.getElementById("hubAuthLink");
 const clearAuthSession=()=>{
  ["access_token","token","user"].forEach(key=>{
   localStorage.removeItem(key);
   sessionStorage.removeItem(key);
  });
 };
 async function refreshAuthLink(){
  if(!authLink)return;
  const token=localStorage.getItem("access_token")||localStorage.getItem("token")||sessionStorage.getItem("access_token")||sessionStorage.getItem("token");
  if(!token){
   authLink.textContent="Entrar";
   authLink.href="login.html?next=artist-dashboard.html";
   authLink.onclick=null;
   return;
  }
  try{
   const response=await fetch(API+"/auth/me",{headers:{Authorization:"Bearer "+token,Accept:"application/json"},cache:"no-store"});
   if(!response.ok)throw new Error("Sessão inválida");
   const payload=await response.json();
   const user=payload.user||payload;
   if(!user||typeof user!=="object"||!user.id)throw new Error("Sessão inválida");
   authLink.textContent="Sair";
   authLink.href="#logout";
   authLink.onclick=event=>{
    event.preventDefault();
    clearAuthSession();
    authLink.textContent="Entrar";
    authLink.href="login.html?next=artist-dashboard.html";
    authLink.onclick=null;
    frame.src="music-hub-content.html";
   };
  }catch(_){
   clearAuthSession();
   authLink.textContent="Entrar";
   authLink.href="login.html?next=artist-dashboard.html";
   authLink.onclick=null;
  }
 }
 refreshAuthLink();
 window.addEventListener("storage",event=>{
  if(["access_token","token","user"].includes(event.key))refreshAuthLink();
 });

 // O botão Publicar respeita a sessão já iniciada e o tipo de conta.
 const publishLink=document.querySelector(".hub-shell-header .publish");
 publishLink?.addEventListener("click",async event=>{
  event.preventDefault();
  const token=localStorage.getItem("access_token")||localStorage.getItem("token");
  if(!token){
   frame.src="login.html?next=artist-dashboard.html";
   return;
  }
  publishLink.setAttribute("aria-busy","true");
  try{
   const response=await fetch(API+"/auth/me",{headers:{Authorization:"Bearer "+token,Accept:"application/json"},cache:"no-store"});
   if(response.status===401||response.status===403){
    frame.src="login.html?next=artist-dashboard.html";
    return;
   }
   if(!response.ok)throw new Error("Não foi possível confirmar a sessão. Tenta novamente.");
   const payload=await response.json();
   const user=payload.user||payload;
   const role=String(user.role||user.account_type||user.user_type||"").toLowerCase();
   const admin=user.is_admin===true||user.is_admin===1||user.is_admin==="1"||user.is_admin==="true"||["admin","administrator","administrador"].includes(role);
   // Publicar música abre a área de artista para qualquer conta autenticada,
   // incluindo administradores. O painel admin continua separado no menu próprio.
   frame.src="artist-dashboard.html";
  }catch(error){
   alert(error.message||"Não foi possível verificar a tua sessão.");
  }finally{
   publishLink.removeAttribute("aria-busy");
  }
 });
 ["timeupdate","loadedmetadata","durationchange","play","pause","volumechange"].forEach(name=>audio.addEventListener(name,()=>{render();if(name==="play"||name==="pause")setMediaSession();}));
 audio.addEventListener("ended",()=>{if(repeat==="one"){audio.currentTime=0;audio.play().catch(()=>{});}else step(1);});
 document.addEventListener("visibilitychange",()=>{if(!document.hidden&&current)setMediaSession();});
 render();
})();