"use strict";
const API="https://studiomusic.onrender.com";
const root=document.getElementById("profileRoot");
const params=new URLSearchParams(location.search);
const artistId=Number(params.get("id"));
let currentAudio=null;
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const url=v=>v?(v.startsWith("/")?API+v:v):"";
function play(track,button){
 if(currentAudio){currentAudio.pause();currentAudio=null;}
 const audio=new Audio(url(track.audio_url));currentAudio=audio;
 button.innerHTML='<span class="material-icons">pause</span>';
 audio.play().catch(()=>{button.innerHTML='<span class="material-icons">play_arrow</span>';alert("Não foi possível reproduzir esta música.");});
 audio.addEventListener("ended",()=>{button.innerHTML='<span class="material-icons">play_arrow</span>';currentAudio=null;});
}
async function follow(){
 const token=localStorage.getItem("access_token")||localStorage.getItem("token");
 if(!token){location.href="login.html?next="+encodeURIComponent("artist-profile.html?id="+artistId);return;}
 const button=document.getElementById("followArtist");
 button.disabled=true;
 try{
  const r=await fetch(API+"/api/music-hub/artists/"+artistId+"/follow",{method:"POST",headers:{Authorization:"Bearer "+token}});
  const d=await r.json();if(!r.ok)throw new Error(d.detail||"Não foi possível seguir o artista.");
  document.getElementById("followersCount").textContent=Number(d.followers_count).toLocaleString("pt-PT");
  button.textContent="A seguir";
 }catch(e){alert(e.message);button.disabled=false;}
}
async function load(){
 if(!Number.isInteger(artistId)||artistId<1){root.innerHTML='<p class="profile-error">Perfil de artista inválido.</p>';return;}
 try{
  const response=await fetch(API+"/api/music-hub/artists/"+artistId,{cache:"no-store"});
  const data=await response.json();if(!response.ok)throw new Error(data.detail||"Perfil não encontrado.");
  const p=data.profile,stats=data.stats,tracks=data.tracks||[];
  const avatar=p.avatar_url||"studiomusic-icon.svg",cover=p.cover_url||avatar;
  root.innerHTML='<section class="profile-hero"><img class="profile-cover" src="'+esc(cover)+'" alt=""><div class="profile-info"><img class="profile-avatar" src="'+esc(avatar)+'" alt="Foto de '+esc(p.artist_name)+'"><div><h1>'+esc(p.artist_name)+'</h1><p>'+esc(p.bio||"Artista independente no Africa Music.")+'</p></div><div class="profile-actions"><button id="followArtist" type="button">Seguir artista</button></div></div></section>'+
   '<section class="profile-stats"><div class="profile-stat"><strong>'+Number(stats.tracks_count).toLocaleString("pt-PT")+'</strong>Músicas</div><div class="profile-stat"><strong>'+Number(stats.plays_count).toLocaleString("pt-PT")+'</strong>Reproduções</div><div class="profile-stat"><strong>'+Number(stats.downloads_count).toLocaleString("pt-PT")+'</strong>Downloads</div><div class="profile-stat"><strong id="followersCount">'+Number(p.followers_count).toLocaleString("pt-PT")+'</strong>Seguidores</div></section>'+
   '<h2>Músicas publicadas</h2><section class="profile-songs">'+(tracks.length?tracks.map(t=>'<article class="profile-song"><img src="'+esc(t.album_cover_url||cover)+'" alt=""><div class="profile-song-main"><strong>'+esc(t.title)+'</strong><small>'+esc(t.genre)+' · '+esc(t.album_title||"Single")+'</small></div><button type="button" data-track="'+Number(t.id)+'" aria-label="Reproduzir"><span class="material-icons">play_arrow</span></button>'+(t.download_allowed?'<a href="'+esc(url(t.download_url))+'" aria-label="Descarregar"><span class="material-icons">download</span></a>':'')+'</article>').join(""):'<p class="profile-message">Este artista ainda não tem músicas aprovadas.</p>')+'</section>';
  document.getElementById("followArtist").addEventListener("click",follow);
  root.querySelectorAll("[data-track]").forEach(button=>button.addEventListener("click",()=>{const t=tracks.find(x=>Number(x.id)===Number(button.dataset.track));if(t)play(t,button,tracks,p.artist_name);}));
 }catch(e){root.innerHTML='<p class="profile-error">'+esc(e.message)+'</p>';}
}
load();
