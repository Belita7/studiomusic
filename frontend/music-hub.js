"use strict";
const HUB_API = "https://studiomusic.onrender.com";
let hubTracks = [];
let hubPromotions = [];
let selectedGenre = "todos";
let activeAudio = null;
let activeButton = null;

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

function stopActiveAudio() {
  if (activeAudio) {
    activeAudio.pause();
    activeAudio.currentTime = 0;
  }
  if (activeButton) {
    activeButton.innerHTML = '<span class="material-icons">play_arrow</span>';
    activeButton.setAttribute("aria-label", "Reproduzir música");
  }
  activeAudio = null;
  activeButton = null;
}

function playTrack(track, button) {
  const src = audioUrl(track);
  if (!src) return;
  if (activeButton === button && activeAudio && !activeAudio.paused) {
    activeAudio.pause();
    button.innerHTML = '<span class="material-icons">play_arrow</span>';
    button.setAttribute("aria-label", "Reproduzir música");
    return;
  }
  stopActiveAudio();
  const audio = new Audio(src);
  audio.preload = "none";
  activeAudio = audio;
  activeButton = button;
  button.innerHTML = '<span class="material-icons">pause</span>';
  button.setAttribute("aria-label", "Pausar música");
  audio.play().then(() => {
    if (window.StudioMusicAnalytics && track.source !== "artist") {
      window.StudioMusicAnalytics.track("play_start", "hub", "/music-hub.html", trackId(track));
    }
  }).catch(() => {
    stopActiveAudio();
    window.alert("Não foi possível reproduzir esta música. Tenta novamente.");
  });
  audio.addEventListener("ended", stopActiveAudio);
  audio.addEventListener("pause", () => {
    if (activeAudio === audio && audio.currentTime > 0 && !audio.ended && activeButton) {
      activeButton.innerHTML = '<span class="material-icons">play_arrow</span>';
      activeButton.setAttribute("aria-label", "Reproduzir música");
    }
  });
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
    const first = songs.find(t => t.cover_url || t.album_cover_url || t.cover) || songs[0];
    const cover = first.cover_url || first.album_cover_url || first.cover || "studiomusic-icon.svg";
    const albums = new Map();
    songs.forEach(song => {
      const albumName = song.album_title || song.album || "Lançamentos";
      if (!albums.has(albumName)) albums.set(albumName, []);
      albums.get(albumName).push(song);
    });
    const albumMarkup = [...albums.entries()].map(([albumName, albumSongs]) => {
      const albumTrack = albumSongs.find(t => t.cover_url || t.album_cover_url || t.cover) || albumSongs[0];
      const albumCover = albumTrack.cover_url || albumTrack.album_cover_url || albumTrack.cover || cover;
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
    return '<article class="artist-column"><header class="artist-heading"><h3>' + (artistId ? '<a class="artist-profile-link" href="artist-profile.html?id=' + Number(artistId) + '">' + hubEsc(artist) + '</a>' : hubEsc(artist)) + (artistSponsored ? ' <small class="sponsored-tag">PATROCINADO</small>' : '') + '</h3><span>' + songs.length + ' faixa(s)</span></header><img class="artist-main-cover" src="' + hubEsc(cover) + '" alt="Capa de ' + hubEsc(artist) + '" loading="lazy">' + albumMarkup + '</article>';
  }).join("");
}

async function loadHubCatalog() {
  const host = hubEl("hubArtists");
  host.innerHTML = '<p class="hub-loading">A carregar catálogo musical...</p>';
  try {
    const [catalogResponse, artistResponse] = await Promise.all([
      fetch(HUB_API + "/api/music-hub/catalog?limit=300", {cache:"no-store"}),
      fetch(HUB_API + "/api/music-hub/artist-tracks?limit=300", {cache:"no-store"})
    ]);
    if (!catalogResponse.ok) throw new Error("Não foi possível carregar o catálogo.");
    const data = await catalogResponse.json();
    const artistData = artistResponse.ok ? await artistResponse.json() : {tracks:[]};
    const studioTracks = Array.isArray(data.tracks) ? data.tracks : [];
    const publicArtistTracks = (artistData.tracks || []).map(track => ({
      ...track,
      id: -Number(track.id),
      artist_id: Number(track.user_id),
      owner_name: track.artist_name,
      cover_url: track.album_cover_url || track.artist_cover_url || "",
      audio_url: "/api/music-hub/artist-audio/" + Number(track.id),
      download_url: "/api/music-hub/artist-download/" + Number(track.id),
      download_allowed: track.download_policy === "free",
      source: "artist"
    }));
    hubTracks = studioTracks.concat(publicArtistTracks);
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
