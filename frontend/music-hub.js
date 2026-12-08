"use strict";
const HUB_API = "https://studiomusic.onrender.com";
let hubTracks = [];
const hubEl = id => document.getElementById(id);
const hubEsc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function renderHubTracks() {
    const query = (hubEl("hubSearch")?.value || "").trim().toLowerCase();
    const genre = hubEl("hubGenre")?.value || "";
    const filtered = hubTracks.filter(track => {
        const haystack = [track.title, track.owner_name, track.style, track.prompt].join(" ").toLowerCase();
        return (!query || haystack.includes(query)) && (!genre || String(track.style || "") === genre);
    });
    hubEl("hubCount").textContent = filtered.length + " música(s) disponível(is)";
    const host = hubEl("hubTracks");
    if (!filtered.length) {
        host.innerHTML = '<p class="hub-empty">Não foram encontradas músicas para esta pesquisa.</p>';
        return;
    }
    host.innerHTML = filtered.map(track => {
        const cover = track.cover_url || "studiomusic-icon.svg";
        const audio = track.audio_url ? '<audio class="hub-audio" controls controlsList="nodownload" preload="none" data-song-id="' + Number(track.id) + '" src="' + hubEsc(track.audio_url) + '"></audio>' : '<p class="hub-style">Áudio indisponível.</p>';
        return '<article class="hub-card"><img class="hub-cover" src="' + hubEsc(cover) + '" alt="Capa de ' + hubEsc(track.title || "Música") + '" loading="lazy"><div class="hub-card-body"><span class="hub-tag">STUDIOMUSIC.AI</span><h3>' + hubEsc(track.title || "Sem título") + '</h3><p class="hub-artist">' + hubEsc(track.owner_name || "Artista StudioMusic") + '</p><p class="hub-style">' + hubEsc(track.style || "Música") + '</p>' + audio + '</div></article>';
    }).join("");
}
async function loadHubCatalog() {
    const host = hubEl("hubTracks");
    host.innerHTML = '<p class="hub-loading">A carregar músicas públicas...</p>';
    try {
        const response = await fetch(HUB_API + "/api/music-hub/catalog?limit=300");
        if (!response.ok) throw new Error("Não foi possível carregar o catálogo.");
        const data = await response.json();
        hubTracks = Array.isArray(data.tracks) ? data.tracks : [];
        const genres = [...new Set(hubTracks.map(t => String(t.style || "").trim()).filter(Boolean))].sort();
        hubEl("hubGenre").innerHTML = '<option value="">Todos os estilos</option>' + genres.map(g => '<option value="' + hubEsc(g) + '">' + hubEsc(g) + '</option>').join("");
        renderHubTracks();
    } catch (error) {
        host.innerHTML = '<p class="hub-empty">' + hubEsc(error.message) + '</p>';
        hubEl("hubCount").textContent = "Catálogo indisponível";
    }
}
hubEl("hubSearch")?.addEventListener("input", renderHubTracks);
hubEl("hubGenre")?.addEventListener("change", renderHubTracks);
hubEl("hubReload")?.addEventListener("click", loadHubCatalog);
hubEl("hubTracks")?.addEventListener("play", event => {
    const audio = event.target.closest("audio[data-song-id]");
    if (audio && window.StudioMusicAnalytics) {
        window.StudioMusicAnalytics.track("play_start", "hub", "/music-hub.html", Number(audio.dataset.songId));
    }
}, true);
loadHubCatalog();