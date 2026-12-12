"use strict";
const HUB_API = "https://studiomusic.onrender.com";
let hubTracks = [];
let hubPromotions = [];
let selectedGenre = "todos";
let activeAudio = null;
let activeButton = null;
let currentTrack = null;

const hubEl = id => document.getElementById(id);
const hubEsc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const normalize = value => String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
const artistOf = track => track.owner_name || track.artist_name || "Artista independente";
const genreOf = track => track.style || track.genre || "Outros";
const trackId = track => Number(track.id);
const apiUrl = value => value && value.startsWith("/") ? HUB_API + value : (value || "");
const audioUrl = track => apiUrl(track.audio_url || track.stream_url || "");

function filteredTracks() {
  const query = normalize(hubEl("hubSearch")?.value || "");
  return hubTracks.filter(track => {
    const text = normalize([track.title, artistOf(track), track.album_title, track.album, genreOf(track)].join(" "));
    const genre = normalize(genreOf(track));
    const genreMatch = selectedGenre === "todos" ||
      (selectedGenre === "outros" ? !["gospel","kizomba","semba","hip-hop","r&b","pop","afrobeat"].some(g => genre.includes(g)) : genre.includes(normalize(selectedGenre)));
    return (!query || text.includes(query)) && genreMatch;
  });
}

function groupByArtist(tracks) {
  const groups = new Map();
  tracks.forEach(track => {
    const name = artistOf(track);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(track);
  });
  return [...groups.entries()].sort((a,b) => a[0].localeCompare(b[0], "pt"));
}

function updatePlayerButtons() {
  document.querySelectorAll("[data-play-id]").forEach(button => {
    const playing = currentTrack && Number(button.dataset.playId) === trackId(currentTrack) && activeAudio && !activeAudio.paused;
    button.innerHTML = '<span class="material-icons">' + (playing ? "pause" : "play_arrow") + '</span>';
    button.setAttribute("aria-label", playing ? "Pausar música" : "Reproduzir música");
  });
}
function formatTime(seconds) {
  if (!Number.isFinite(seconds)) return "0:00";
  return Math.floor(seconds/60)+":"+Math.floor(seconds%60).toString().padStart(2,"0");
}
function updatePlayerDisplay() {
  const player=hubEl("hubPlayer"); if(!player)return;
  player.hidden=!currentTrack; if(!currentTrack)return;
  hubEl("hubPlayerTitle").textContent=currentTrack.title||"Sem título";
  hubEl("hubPlayerArtist").textContent=artistOf(currentTrack);
  const duration=activeAudio?.duration||0, current=activeAudio?.currentTime||0;
  hubEl("hubPlayerTime").textContent=formatTime(current)+" / "+formatTime(duration);
  hubEl("hubPlayerProgress").value=duration?Math.round(current/duration*1000):0;
  hubEl("hubPlayerToggle").innerHTML='<span class="material-icons">'+(activeAudio&&!activeAudio.paused?"pause":"play_arrow")+'</span>';
  updatePlayerButtons();
}
function stopActiveAudio(reset=true) {
  if(activeAudio){activeAudio.pause();if(reset)activeAudio.currentTime=0;}
  activeAudio=null;activeButton=null;updatePlayerDisplay();
}
function playTrack(track, button) {
  const src=audioUrl(track);if(!src)return;
  if(window.parent&&window.parent!==window){
    window.parent.postMessage({type:"africa-music:play",track,tracks:filteredTracks()},"*");
    return;
  }
  if(currentTrack&&trackId(currentTrack)===trackId(track)&&activeAudio){
    if(activeAudio.paused)activeAudio.play().catch(()=>window.alert("Não foi possível reproduzir esta música."));
    else activeAudio.pause();
    updatePlayerDisplay();return;
  }
  if(activeAudio)activeAudio.pause();
  currentTrack=track;activeButton=button||null;activeAudio=hubEl("hubAudio");
  if(!activeAudio)return;
  activeAudio.src=src;activeAudio.load();updatePlayerDisplay();
  activeAudio.play().then(()=>updatePlayerDisplay()).catch(()=>{updatePlayerDisplay();window.alert("Não foi possível reproduzir esta música. Tenta novamente.");});
}
function playAdjacentTrack(direction) {
  if(!currentTrack)return;
  const list=filteredTracks(),index=list.findIndex(item=>trackId(item)===trackId(currentTrack));
  if(list[index+direction])playTrack(list[index+direction],null);
}
function initHubPlayer() {
  const audio=hubEl("hubAudio");if(!audio)return;
  ["timeupdate","loadedmetadata","play","pause"].forEach(name=>audio.addEventListener(name,updatePlayerDisplay));
  audio.addEventListener("ended",()=>playAdjacentTrack(1));
  hubEl("hubPlayerToggle")?.addEventListener("click",()=>{
    if(!activeAudio||!currentTrack)return;
    if(activeAudio.paused)activeAudio.play().catch(()=>window.alert("Não foi possível reproduzir esta música."));
    else activeAudio.pause();
    updatePlayerDisplay();
  });
  hubEl("hubPlayerPrev")?.addEventListener("click",()=>playAdjacentTrack(-1));
  hubEl("hubPlayerNext")?.addEventListener("click",()=>playAdjacentTrack(1));
  hubEl("hubPlayerProgress")?.addEventListener("input",event=>{
    if(activeAudio?.duration)activeAudio.currentTime=activeAudio.duration*Number(event.target.value)/1000;
  });
  updatePlayerDisplay();
}
function downloadMarkup(track) {
  // Só disponibiliza download quando o backend autoriza explicitamente.
  // As músicas internas do StudioMusic.AI permanecem apenas para streaming.
  if (track.download_allowed === true && track.download_url) {
    return '<a class="track-download" href="' + hubEsc(apiUrl(track.download_url)) + '" download aria-label="Descarregar ' + hubEsc(track.title || "música") + '" title="Descarregar gratuitamente"><span class="material-icons">download</span></a>';
  }
  if (track.download_allowed === "paid" || track.download_price) {
    return '<span class="track-download locked" title="Download pago"><span class="material-icons">lock</span></span>';
  }
  return "";
}

function renderArtists() {
  const tracks = filteredTracks();
  const groups = groupByArtist(tracks);
  hubEl("hubCount").textContent = groups.length + " artista(s) · " + tracks.length + " música(s)";
  const host = hubEl("hubArtists");
  if (!groups.length) {
    host.innerHTML = '<p class="hub-empty">Não foram encontrados artistas ou músicas para esta pesquisa.</p>';
    return;
  }
  host.innerHTML = groups.map(([artist, songs]) => {
    const artistSponsored = hubPromotions.some(p => p.kind === 'artist' && normalize(p.target_label) === normalize(artist));
    const first = songs[0];
    const cover = first.album_cover_url || first.cover_url || first.cover || "studiomusic-icon.svg";
    const avatar = songs.find(t => t.avatar_url)?.avatar_url || "";
    const albums = new Map();
    songs.forEach(song => {
      const albumName = song.album_title || song.album || "Lançamentos";
      if (!albums.has(albumName)) albums.set(albumName, []);
      albums.get(albumName).push(song);
    });
    const albumMarkup = [...albums.entries()].map(([albumName, albumSongs]) => {
      const albumTrack = albumSongs.find(t => t.album_cover_url || t.cover_url || t.cover) || albumSongs[0];
      const albumCover = albumTrack.album_cover_url || albumTrack.cover_url || albumTrack.cover || cover;
      return '<section class="artist-album">' +
        '<div class="album-heading"><img src="' + hubEsc(albumCover) + '" alt="Capa do álbum ' + hubEsc(albumName) + '" loading="lazy"><div><h4>' + hubEsc(albumName) + '</h4><span>' + albumSongs.length + ' música(s)</span></div></div>' +
        '<ul class="artist-track-list">' + albumSongs.map(track => {
          const playable = !!audioUrl(track);
          return '<li class="artist-track">' +
            '<button class="track-play" type="button" data-play-id="' + trackId(track) + '" ' + (playable ? '' : 'disabled') + ' aria-label="Reproduzir ' + hubEsc(track.title || "música") + '"><span class="material-icons">play_arrow</span></button>' +
            '<span class="track-title">' + hubEsc(track.title || "Sem título") + '<small>' + hubEsc(genreOf(track)) + '</small></span>' +
            downloadMarkup(track) +
          '</li>';
        }).join("") + '</ul></section>';
    }).join("");
    const artistId = songs.find(t => t.artist_id)?.artist_id;
    return '<article class="artist-column"><header class="artist-heading">' + (avatar ? '<img class="artist-avatar" src="' + hubEsc(avatar) + '" alt="Foto de ' + hubEsc(artist) + '" loading="lazy">' : '') + '<h3>' + (artistId ? '<a class="artist-profile-link" href="artist-profile.html?id=' + Number(artistId) + '">' + hubEsc(artist) + '</a>' : hubEsc(artist)) + (artistSponsored ? ' <small class="sponsored-tag">PATROCINADO</small>' : '') + '</h3><span>' + songs.length + ' faixa(s)</span></header><img class="artist-main-cover" src="' + hubEsc(cover) + '" alt="Capa do álbum de ' + hubEsc(artist) + '" loading="lazy">' + albumMarkup + '</article>';
  }).join("");
}

async function loadHubCatalog() {
  const host = hubEl("hubArtists");
  host.innerHTML = '<p class="hub-loading">A carregar catálogo musical...</p>';
  try {
    // O endpoint catalog já inclui músicas StudioMusic e publicações externas aprovadas.
    // Não consultar artist-tracks em separado: isso duplicava todas as músicas externas.
    const response = await fetch(HUB_API + "/api/music-hub/catalog?limit=300", {cache:"no-store"});
    if (!response.ok) throw new Error("Não foi possível carregar o catálogo.");
    const data = await response.json();
    hubTracks = Array.isArray(data.tracks) ? data.tracks : [];
    renderArtists();
  } catch (error) {
    host.innerHTML = '<p class="hub-empty">' + hubEsc(error.message) + '</p>';
    hubEl("hubCount").textContent = "Catálogo indisponível";
  }
}

hubEl("hubSearch")?.addEventListener("input", renderArtists);
hubEl("hubReload")?.addEventListener("click", loadHubCatalog);
hubEl("hubGenres")?.addEventListener("click", event => {
  const button = event.target.closest("[data-genre]");
  if (!button) return;
  selectedGenre = button.dataset.genre || "todos";
  hubEl("hubGenres").querySelectorAll(".genre-button").forEach(item => item.classList.toggle("active", item === button));
  renderArtists();
});
const publishLink = hubEl("hubPublish");
if (publishLink) {
  publishLink.addEventListener("click", event => {
    const token = localStorage.getItem("access_token") || localStorage.getItem("token");
    if (token) {
      event.preventDefault();
      window.location.href = "artist-dashboard.html";
    }
  });
}

hubEl("hubArtists")?.addEventListener("click", event => {
  const button = event.target.closest("[data-play-id]");
  if (!button) return;
  const track = hubTracks.find(item => trackId(item) === Number(button.dataset.playId));
  if (track) playTrack(track, button);
});

initHubPlayer();
loadHubCatalog();

async function loadSponsored(){
 const section=hubEl("hubSponsored"),host=hubEl("hubSponsoredItems");
 if(!section||!host)return;
 try{
  const data=await fetch(HUB_API+"/api/music-hub/promotions",{cache:"no-store"}).then(r=>r.json());
  const items=data.promotions||[];
  hubPromotions=items;
  renderArtists();
  if(items.length){
   host.innerHTML=items.map(p=>'<a class="hub-sponsored-item" href="#hubArtists"><b>PATROCINADO</b>'+hubEsc(p.target_label||"Conteúdo em destaque")+'</a>').join("");
   section.hidden=false;
  }
 }catch(_){}
}
async function loadHubAds(){
 const host=hubEl("hubAds");if(!host)return;
 try{
  const data=await fetch(HUB_API+"/api/music-hub/ads",{cache:"no-store"}).then(r=>r.json());
  const ads=data.ads||[];
  if(!ads.length)return;
  host.innerHTML=ads.map(a=>'<a class="hub-ad-banner" href="'+hubEsc(a.target_url)+'" target="_blank" rel="noopener noreferrer" data-ad-click="'+Number(a.id)+'"><img src="'+hubEsc(a.image_url)+'" alt="'+hubEsc(a.title)+'" loading="lazy"><strong>'+hubEsc(a.title)+'</strong></a>').join("");
  ads.forEach(a=>fetch(HUB_API+"/api/music-hub/ads/"+Number(a.id)+"/impression",{method:"POST"}).catch(()=>{}));
 }catch(_){}
}
hubEl("hubAds")?.addEventListener("click",event=>{
 const link=event.target.closest("[data-ad-click]");if(!link)return;
 fetch(HUB_API+"/api/music-hub/ads/"+Number(link.dataset.adClick)+"/click",{method:"POST"}).catch(()=>{});
});

loadSponsored();
loadHubAds();
