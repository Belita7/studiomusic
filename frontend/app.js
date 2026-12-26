"use strict";

/* ============================================================
   CONFIGURAÇÃO
   ============================================================ */

const API_BASE_URL = "https://studiomusic.onrender.com";
const MAX_PROMPT_LENGTH = 1024;
const MAX_LYRICS_LENGTH = 5000;

let allSongs = [];
let communitySongs = [];
let favoriteSongIds = new Set();

const FAVORITES_API = `${API_BASE_URL}/api/music/favorites`;


/* ============================================================
   ELEMENTOS DO DOM
   ============================================================ */

let promptInput;
let styleInput;
let titleInput;
let durationInput;
let modelInput;
let instrumentalInput;
let promptCounter;

let sidebar;
let menuOverlay;
let menuButton;
let pageTitle;

let generationStatus;
let statusTitle;
let statusMessage;

let generateBtn;
let referenceAudioInput = null;
let voiceSampleInput = null;
let voiceAuthorizationCheckbox = null;

let audioPlayerContainer;
let playerTitle;
let playerSubtitle;
let audioPlayer;
let downloadBtn;

let songsList;
let favoritesList;
let historyList;
let songSearch;

let toast;
let toastIcon;
let toastMessage;

let apiStatusDot;
let apiStatusText;

let userMenuButton;
let userDropdown;
let userNameElement;
let logoutButton;

let communitySongsList;
let communitySearch;
let refreshCommunityBtn;

let lyricsInput = null;
let lyricsCounter = null;
let clearLyricsBtn = null;

let selectedVoiceFile = null;
let voicePreviewUrl = null;
let activePlayback = null;


/* ============================================================
   INICIALIZAÇÃO
   ============================================================ */

document.addEventListener("DOMContentLoaded", () => {
    initializeElements();
    initializeEvents();
    initializeGlobalPlayer();

    updatePromptCounter();

    // Deep-link support for separate frontend pages (e.g. pagamentos.html).
    const requestedPage = new URLSearchParams(window.location.search).get("page");
    const allowedPages = new Set(["criar", "musicas", "favoritos", "comunidade", "historico", "pagamentos"]);
    showPage(allowedPages.has(requestedPage) ? requestedPage : "criar");

    loadCurrentUser();
});


/* ============================================================
   INICIALIZAR ELEMENTOS
   ============================================================ */

function initializeElements() {
    promptInput = document.getElementById("prompt");
    styleInput = document.getElementById("style");
    titleInput = document.getElementById("title");
    durationInput = document.getElementById("duration");
    modelInput = document.getElementById("model");
    instrumentalInput = document.getElementById("instrumental");
    promptCounter = document.getElementById("promptCounter");

    sidebar = document.getElementById("sidebar");
    menuOverlay = document.getElementById("menuOverlay");
    menuButton = document.getElementById("menuButton");
    pageTitle = document.getElementById("pageTitle");

    generationStatus = document.getElementById("generationStatus");
    statusTitle = document.getElementById("statusTitle");
    statusMessage = document.getElementById("statusMessage");

    generateBtn = document.getElementById("generateBtn");

    // O campo de referência musical é estático no index.html.
    referenceAudioInput = document.getElementById("referenceAudioInput");
    const referenceAudioFileName = document.getElementById("referenceAudioFileName");
    if (referenceAudioInput && referenceAudioFileName && referenceAudioInput.dataset.initialized !== "true") {
        referenceAudioInput.dataset.initialized = "true";
        referenceAudioInput.addEventListener("change", () => {
            const file = referenceAudioInput.files && referenceAudioInput.files[0];
            referenceAudioFileName.textContent = file
                ? "Áudio selecionado: " + file.name
                : "Nenhum áudio de referência selecionado.";
        });
    }

    // A amostra vocal continua separada da referência musical.
    let audioUploadsGrid = document.getElementById("audioUploadsGrid");
    if (!audioUploadsGrid && generateBtn && generateBtn.parentElement) {
        audioUploadsGrid = document.createElement("div");
        audioUploadsGrid.id = "audioUploadsGrid";
        audioUploadsGrid.className = "audio-uploads-grid";
        generateBtn.parentElement.parentElement.insertBefore(audioUploadsGrid, generateBtn.parentElement);
    }

    voiceSampleInput = document.getElementById("voiceSampleInput");
    if (!voiceSampleInput && audioUploadsGrid) {
        const voiceWrap = document.createElement("div");
        voiceWrap.id = "voiceSampleUploadWrapper";
        voiceWrap.className = "audio-upload-card";
        const voiceLabel = document.createElement("label");
        voiceLabel.htmlFor = "voiceSampleInput";
        voiceLabel.textContent = "Amostra vocal (opcional)";
        const voiceHelp = document.createElement("p");
        voiceHelp.className = "field-help";
        voiceHelp.textContent = "MP3 ou M4A, entre 15 e 30 segundos, menos de 10 MB.";
        voiceSampleInput = document.createElement("input");
        voiceSampleInput.type = "file";
        voiceSampleInput.id = "voiceSampleInput";
        voiceSampleInput.accept = ".mp3,.m4a,audio/mpeg,audio/mp4";
        voiceAuthorizationCheckbox = document.createElement("input");
        voiceAuthorizationCheckbox.type = "checkbox";
        voiceAuthorizationCheckbox.id = "voiceSampleAuthorized";
        const authorizationLabel = document.createElement("label");
        authorizationLabel.htmlFor = "voiceSampleAuthorized";
        authorizationLabel.textContent = "Confirmo que tenho autorização para utilizar esta voz.";
        const authorizationRow = document.createElement("div");
        authorizationRow.className = "audio-authorization";
        authorizationRow.append(voiceAuthorizationCheckbox, authorizationLabel);
        voiceWrap.append(voiceLabel, voiceHelp, voiceSampleInput, authorizationRow);
        audioUploadsGrid.appendChild(voiceWrap);
    }

    audioPlayerContainer = document.getElementById("audioPlayerContainer");
    playerTitle = document.getElementById("playerTitle");
    playerSubtitle = document.getElementById("playerSubtitle");
    audioPlayer = document.getElementById("audioPlayer");
    downloadBtn = document.getElementById("downloadBtn");

    songsList = document.getElementById("songsList");
    favoritesList = document.getElementById("favoritesList");
    historyList = document.getElementById("historyList");
    songSearch = document.getElementById("songSearch");

    toast = document.getElementById("toast");
    toastIcon = document.getElementById("toastIcon");
    toastMessage = document.getElementById("toastMessage");

    apiStatusDot = document.getElementById("apiStatusDot");
    apiStatusText = document.getElementById("apiStatusText");

    userMenuButton = document.getElementById("userMenuButton");
    userDropdown = document.getElementById("userDropdown");
    userNameElement = document.querySelector(".user-name");
    logoutButton = document.querySelector(".logout-item");

    communitySongsList = document.getElementById("communitySongsList");
    communitySearch = document.getElementById("communitySearch");
    refreshCommunityBtn = document.getElementById("refreshCommunityBtn");

    lyricsInput = document.getElementById("lyricsInput");
    lyricsCounter = document.getElementById("lyricsCounter");
    clearLyricsBtn = document.getElementById("clearLyricsBtn");
}


/* ============================================================
   EVENTOS
   ============================================================ */

function initializeEvents() {
    if (promptInput) {
        promptInput.addEventListener("input", updatePromptCounter);
    }

    if (generateBtn) {
        generateBtn.addEventListener("click", generateMusic);
    }

    if (songSearch) {
        songSearch.addEventListener("input", searchSongs);
    }

    if (menuOverlay) {
        menuOverlay.addEventListener("click", closeSidebar);
    }

    if (downloadBtn) {
        downloadBtn.addEventListener("click", handleDownload);
    }

    // Delegação de eventos: evita onclick inline com títulos/URLs que contenham
    // apóstrofos ou caracteres especiais e mantém o download funcional após renderizar.
    if (songsList) {
        songsList.addEventListener("click", event => {
            const button = event.target.closest(".song-download-btn");
            if (!button || !songsList.contains(button)) return;
            event.preventDefault();
            void downloadAudio(
                encodeURIComponent(button.dataset.audioUrl || ""),
                encodeURIComponent(button.dataset.songTitle || "StudioMusic"),
                button.dataset.songId || null
            );
        });
    }

    if (audioPlayer) {
        audioPlayer.addEventListener("play", () => {
            const current = activePlayback;
            if (!current) return;
            addToHistory(current.title, current.url, current.coverUrl || "");
            if (current.songId) {
                void saveSongToHistory(current.songId).then(saved => {
                    if (saved && document.getElementById("page-historico")?.classList.contains("active")) {
                        void loadHistory();
                    }
                });
            }
        });
    }

    /*
       CORREÇÃO:
       A pesquisa da comunidade chama a função sem argumentos.
       A função obtém a lista guardada em communitySongs.
    */
    if (communitySearch) {
        communitySearch.addEventListener("input", () => {
            renderCommunitySongs();
        });
    }

    if (refreshCommunityBtn) {
        refreshCommunityBtn.addEventListener("click", loadCommunitySongs);
    }

    const p2pCreateButton = document.getElementById("p2pCreate");
    if (p2pCreateButton) p2pCreateButton.addEventListener("click", createP2PPayment);
    const p2pMethodSelect = document.getElementById("p2pMethod");
    if (p2pMethodSelect) p2pMethodSelect.addEventListener("change", renderP2PMethodDetails);

    const notificationsButton = document.getElementById("notificationsButton");
    const notificationsPanel = document.getElementById("notificationsPanel");
    if (notificationsButton && notificationsPanel) {
        notificationsButton.addEventListener("click", event => {
            event.stopPropagation();
            notificationsPanel.classList.toggle("hidden");
            notificationsButton.setAttribute("aria-expanded", String(!notificationsPanel.classList.contains("hidden")));
            if (!notificationsPanel.classList.contains("hidden")) void loadNotifications();
        });
        document.getElementById("markAllNotificationsRead")?.addEventListener("click", async () => {
            const token = localStorage.getItem("access_token");
            if (!token) return;
            try {
                const response = await fetch(`${API_BASE_URL}/api/notifications/read-all`, {
                    method: "PATCH",
                    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }
                });
                if (!response.ok) throw new Error("Não foi possível actualizar as notificações.");
                await loadNotifications();
            } catch (error) { console.error(error); }
        });
        document.getElementById("notificationsList")?.addEventListener("click", async event => {
            const deleteButton = event.target.closest("[data-delete-notification]");
            const item = event.target.closest("[data-notification-id]");
            if (!item) return;
            const token = localStorage.getItem("access_token");
            if (!token) return;
            const notificationId = Number(item.dataset.notificationId);
            try {
                if (deleteButton) {
                    deleteButton.disabled = true;
                    const response = await fetch(`${API_BASE_URL}/api/notifications/${notificationId}`, {
                        method: "DELETE",
                        headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }
                    });
                    if (!response.ok) throw new Error("Não foi possível apagar esta notificação.");
                    await loadNotifications();
                    return;
                }
                if (item.dataset.read === "true") return;
                const response = await fetch(`${API_BASE_URL}/api/notifications/${notificationId}/read`, {
                    method: "PATCH",
                    headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }
                });
                if (response.ok) await loadNotifications();
            } catch (error) {
                console.error(error);
                if (deleteButton) deleteButton.disabled = false;
            }
        });
        document.addEventListener("click", event => {
            if (!notificationsPanel.contains(event.target) && !notificationsButton.contains(event.target)) {
                notificationsPanel.classList.add("hidden");
                notificationsButton.setAttribute("aria-expanded", "false");
            }
        });
    }

    if (userMenuButton && userDropdown) {
        userMenuButton.addEventListener("click", event => {
            event.stopPropagation();

            userDropdown.classList.toggle("hidden");

            userMenuButton.setAttribute(
                "aria-expanded",
                String(!userDropdown.classList.contains("hidden"))
            );
        });
    }

    if (logoutButton) {
        logoutButton.addEventListener("click", event => {
            event.preventDefault();
            logout();
        });
    }

    document.addEventListener("click", event => {
        if (
            userDropdown &&
            !userDropdown.classList.contains("hidden") &&
            !userDropdown.contains(event.target) &&
            !userMenuButton?.contains(event.target)
        ) {
            userDropdown.classList.add("hidden");

            if (userMenuButton) {
                userMenuButton.setAttribute("aria-expanded", "false");
            }
        }
    });

    initializeVoiceUpload();
    initializeLyricsField();
    if (instrumentalInput) {
        const updateMusicType = () => {
            const instrumental = instrumentalInput.checked;
            const label = document.getElementById("musicTypeLabel");
            if (label) label.textContent = instrumental ? "Instrumental (sem voz)" : "Música completa (com voz)";
            const lyricsGroup = lyricsInput?.closest(".lyrics-group");
            if (lyricsGroup) lyricsGroup.hidden = instrumental;
            const voiceGroup = document.querySelector(".voice-upload-section");
            if (voiceGroup) voiceGroup.hidden = instrumental;
        };
        instrumentalInput.addEventListener("change", updateMusicType);
        updateMusicType();
    }
}


/* ============================================================
   UTILIZADOR AUTENTICADO
   ============================================================ */

async function loadCurrentUser() {
    const token = localStorage.getItem("access_token");

    if (!token) {
        window.location.href = "login.html";
        return;
    }

    try {
        const response = await fetch(`${API_BASE_URL}/auth/me`, {
            method: "GET",
            headers: {
                "Authorization": `Bearer ${token}`,
                "Accept": "application/json"
            }
        });

        if (response.status === 401) {
            logout();
            return;
        }

        if (!response.ok) {
            throw new Error(`Erro HTTP ${response.status}`);
        }

        const data = await response.json();
        const user = data.user || data;
        setAPIStatus("online", "Servidor ligado");

        const username =
            user.username ||
            user.name ||
            user.nome ||
            user.email ||
            "Utilizador";

        if (userNameElement) {
            userNameElement.textContent = username;
        }

        localStorage.setItem("user", JSON.stringify(user));
        await loadModelAccess(token, user);
        void loadNotifications();
        if (!window.__studioNotificationsPolling) {
            window.__studioNotificationsPolling = true;
            window.setInterval(() => {
                if (localStorage.getItem("access_token")) void loadNotifications();
            }, 60000);
        }

    } catch (error) {
        console.error("Erro ao carregar utilizador:", error);
        setAPIStatus("offline", "Servidor indisponível");

        if (userNameElement) {
            userNameElement.textContent = "Utilizador";
        }
    }
}


function notificationEscape(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
}

async function loadNotifications() {
    const list = document.getElementById("notificationsList");
    const badge = document.getElementById("notificationBadge");
    const token = localStorage.getItem("access_token");
    if (!list || !token) return;

    try {
        const response = await fetch(`${API_BASE_URL}/api/notifications`, {
            headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        const items = Array.isArray(data.notifications) ? data.notifications : [];
        const unread = Number(data.unread_count || 0);

        if (badge) {
            badge.textContent = unread > 99 ? "99+" : String(unread);
            badge.classList.toggle("hidden", unread < 1);
        }

        if (!items.length) {
            list.innerHTML = '<p class="notifications-empty">Ainda não tens notificações.</p>';
            return;
        }

        list.innerHTML = items.map(item => {
            const isRead = Boolean(item.read_at);
            const date = item.created_at ? new Date(item.created_at).toLocaleString("pt-PT") : "";
            return `
                <article class="notification-item ${isRead ? "is-read" : "is-unread"}"
                         data-notification-id="${Number(item.id)}" data-read="${isRead}">
                    <div class="notification-item-content">
                        <span class="notification-item-title">${notificationEscape(item.title)}</span>
                        <span class="notification-item-message">${notificationEscape(item.message)}</span>
                        <span class="notification-item-date">${notificationEscape(date)}</span>
                    </div>
                    <button type="button" class="notification-delete-button"
                            data-delete-notification aria-label="Apagar notificação" title="Apagar notificação">
                        <span class="material-icons">delete_outline</span>
                    </button>
                </article>`;
        }).join("");
    } catch (error) {
        console.error("Erro ao carregar notificações:", error);
        list.innerHTML = '<p class="notifications-empty">Não foi possível carregar as notificações.</p>';
    }
}

async function loadModelAccess(token, user = {}) {
    if (!modelInput) return;
    const modelHelp = document.getElementById("modelHelp");
    const premiumOption = modelInput.querySelector('option[value="mureka-9.5"]');
    if (premiumOption) premiumOption.disabled = true;
    modelInput.value = "mureka-7.6";

    // O backend identifica o administrador através do campo is_admin.
    // A interface também deve disponibilizar os dois modelos à conta admin.
    if (user.is_admin === true) {
        if (premiumOption) premiumOption.disabled = false;
        if (modelHelp) {
            modelHelp.textContent = "Acesso de administrador: Mureka 7.6 e Mureka 9.5 disponíveis.";
        }
        return;
    }

    try {
        const response = await fetch(`${API_BASE_URL}/api/subscriptions/me`, {
            method: "GET",
            headers: {
                "Authorization": `Bearer ${token}`,
                "Accept": "application/json"
            }
        });
        if (!response.ok) throw new Error(`Erro HTTP ${response.status}`);
        const data = await response.json();
        const planCode = String(data.subscription?.plan_code || "").toLowerCase();
        const isPremium = data.has_subscription === true && planCode === "premium";

        if (premiumOption) premiumOption.disabled = !isPremium;
        if (modelHelp) {
            modelHelp.textContent = isPremium
                ? "O teu plano Premium permite escolher entre Mureka 7.6 e Mureka 9.5."
                : "O Mureka 7.6 está disponível no teu plano. O Mureka 9.5 é exclusivo do Premium.";
        }
    } catch (error) {
        console.warn("Não foi possível confirmar o acesso ao modelo Premium:", error);
        if (modelHelp) {
            modelHelp.textContent = "Não foi possível confirmar o plano. Por segurança, apenas o Mureka 7.6 está disponível.";
        }
    }
}


/* ============================================================
   TERMINAR SESSÃO
   ============================================================ */

function logout() {
    localStorage.removeItem("access_token");
    localStorage.removeItem("user");

    sessionStorage.removeItem("access_token");
    sessionStorage.removeItem("user");

    window.location.href = "login.html";
}


/* ============================================================
   MENU LATERAL
   ============================================================ */

function toggleSidebar() {
    if (!sidebar || !menuOverlay) {
        return;
    }

    const isOpen = sidebar.classList.contains("open");

    if (isOpen) {
        closeSidebar();
    } else {
        sidebar.classList.add("open");
        menuOverlay.classList.add("active");

        if (menuButton) {
            menuButton.setAttribute("aria-expanded", "true");
        }
    }
}


function closeSidebar() {
    if (sidebar) {
        sidebar.classList.remove("open");
    }

    if (menuOverlay) {
        menuOverlay.classList.remove("active");
    }

    if (menuButton) {
        menuButton.setAttribute("aria-expanded", "false");
    }
}


/* ============================================================
   NAVEGAÇÃO ENTRE PÁGINAS
   ============================================================ */

function showPage(page) {
    const pages = document.querySelectorAll(".page");
    const navItems = document.querySelectorAll(".nav-item");

    pages.forEach(element => element.classList.remove("active"));
    navItems.forEach(element => element.classList.remove("active"));

    const selectedPage = document.getElementById(`page-${page}`);

    if (!selectedPage) {
        console.warn(`Página não encontrada: page-${page}`);
        return;
    }

    selectedPage.classList.add("active");

    const selectedNav = document.querySelector(
        `.nav-item[data-page="${page}"]`
    );

    if (selectedNav) {
        selectedNav.classList.add("active");
    }

    const titles = {
        criar: "Criar música",
        musicas: "Minhas músicas",
        favoritos: "Favoritos",
        comunidade: "Comunidade",
        historico: "Histórico",
        pagamentos: "Pagamentos"
    };

    if (pageTitle) {
        pageTitle.textContent = titles[page] || "StudioMusic.AI";
    }

    closeSidebar();

    switch (page) {
        case "musicas":
            loadSongs();
            break;

        case "favoritos":
            loadFavorites();
            break;

        case "comunidade":
            // A comunidade permanece num iframe carregado; não reiniciar o player.
            break;

        case "historico":
            loadHistory();
            break;

        case "pagamentos":
            loadP2PPaymentPage();
            break;
    }
}


/* ============================================================
   CONTADOR DO PROMPT
   ============================================================ */

function updatePromptCounter() {
    if (!promptInput || !promptCounter) {
        return;
    }

    const length = promptInput.value.length;

    promptCounter.textContent = `${length} / ${MAX_PROMPT_LENGTH}`;

    promptCounter.classList.toggle(
        "limit",
        length >= MAX_PROMPT_LENGTH
    );
}


/* ============================================================
   NOTIFICAÇÕES TOAST
   ============================================================ */

function showToast(message, type = "info") {
    if (!toast || !toastMessage) {
        console.log(`[${type}] ${message}`);
        return;
    }

    toastMessage.textContent = message;

    if (toastIcon) {
        const icons = {
            success: "check_circle",
            error: "error",
            warning: "warning",
            info: "info"
        };

        toastIcon.textContent = icons[type] || icons.info;
    }

    toast.classList.remove("success", "error", "warning", "info");
    toast.classList.add(type, "show");

    setTimeout(() => {
        toast.classList.remove("show");
    }, 4000);
}


/* ============================================================
   ESTADO DE GERAÇÃO
   ============================================================ */

function showGenerationStatus(title, message, visible = true) {
    if (!generationStatus) {
        return;
    }

    if (statusTitle) {
        statusTitle.textContent = title;
    }

    if (statusMessage) {
        statusMessage.textContent = message;
        statusMessage.style.whiteSpace = "pre-line";
    }

    generationStatus.classList.toggle("hidden", !visible);
}


function hideGenerationStatus() {
    if (generationStatus) {
        generationStatus.classList.add("hidden");
    }
}


function setGenerateButtonLoading(loading) {
    if (!generateBtn) {
        return;
    }

    generateBtn.disabled = loading;

    generateBtn.innerHTML = loading
        ? `<span class="material-icons">autorenew</span> Gerando música...`
        : `<span class="material-icons">auto_awesome</span> Gerar música`;
}


/* ============================================================
   GERAR MÚSICA
   ============================================================ */

async function generateMusic() {
    const prompt = promptInput?.value.trim() || "";
    const style = styleInput?.value.trim() || "";
    const title = titleInput?.value.trim() || "";
    const durationValue = durationInput?.value || "";
    const instrumental = instrumentalInput?.checked || false;
    const lyrics = instrumental ? "" : getLyrics();
    const referenceInput = referenceAudioInput ||
        document.getElementById("sourceAudioInput") ||
        document.getElementById("audioReference");
    const referenceFile = referenceInput && referenceInput.files && referenceInput.files[0];

    if (!promptInput) {
        showToast("Campo de descrição da música não encontrado.", "error");
        return;
    }
    if (!prompt && !referenceFile) {
        showToast("Escreve uma descrição ou seleciona um áudio de referência musical.", "warning");
        promptInput.focus();
        return;
    }
    if (referenceFile && !instrumental && !lyrics) {
        showToast("Para criar uma música com voz a partir de um áudio de referência, também precisas de fornecer a letra.", "warning");
        return;
    }
    if (referenceFile && prompt) {
        showToast("Atenção: a Mureka 7.6 dará prioridade ao áudio de referência; a descrição e o estilo escritos não serão combinados.", "warning");
    }
    if (!referenceFile && (prompt.length + (style ? style.length + 2 : 0)) > MAX_PROMPT_LENGTH) {
        showToast(`A descrição e o estilo juntos não podem ultrapassar ${MAX_PROMPT_LENGTH} caracteres (limite da Mureka).`, "warning");
        return;
    }
    if (lyrics.length > MAX_LYRICS_LENGTH) {
        showToast(`A letra não pode ultrapassar ${MAX_LYRICS_LENGTH} caracteres.`, "warning");
        return;
    }

    const duration = durationValue ? Number(durationValue) : null;
    if (duration !== null && (!Number.isFinite(duration) || duration <= 0 || !Number.isInteger(duration))) {
        showToast("A duração indicada deve ser um número inteiro de segundos válido.", "warning");
        return;
    }

    const token = localStorage.getItem("access_token");
    if (!token) {
        showToast("A tua sessão expirou. Inicia sessão novamente.", "error");
        window.location.href = "login.html";
        return;
    }

    setGenerateButtonLoading(true);
    hidePlayer();
    showGenerationStatus("A enviar pedido...", "A preparar a geração da tua música.", true);

    try {
        // If the page contains an audio-reference input, upload the actual file
        // to the backend first; the backend forwards it to Mureka and returns
        // the provider reference ID used by the generation request.
        let sourceReferenceId = null;
        if (referenceFile) {
            const uploadForm = new FormData();
            uploadForm.append("file", referenceFile);
            uploadForm.append("purpose", instrumental ? "instrumental" : "reference");
            const uploadResponse = await fetch(`${API_BASE_URL}/api/music/upload-source`, {
                method: "POST",
                headers: { "Authorization": `Bearer ${token}`, "Accept": "application/json" },
                body: uploadForm
            });
            const uploadData = await parseResponse(uploadResponse);
            if (!uploadResponse.ok || !uploadData?.reference_id) {
                throw new Error(getErrorMessage(uploadData, "Não foi possível enviar o áudio de referência para a Mureka."));
            }
            sourceReferenceId = uploadData.reference_id;
        }

        let vocalId = null;
        const voiceFile = voiceSampleInput?.files?.[0];
        if (voiceFile && instrumental) {
            throw new Error("A amostra vocal só pode ser usada numa geração com voz, não numa música instrumental.");
        }
        if (voiceFile) {
            if (!voiceAuthorizationCheckbox?.checked) {
                throw new Error("Confirma que tens autorização para utilizar a voz da amostra.");
            }
            const voiceForm = new FormData();
            voiceForm.append("file", voiceFile);
            voiceForm.append("authorized", "true");
            const voiceResponse = await fetch(`${API_BASE_URL}/api/music/clone-voice`, {
                method: "POST",
                headers: { "Authorization": `Bearer ${token}`, "Accept": "application/json" },
                body: voiceForm
            });
            const voiceData = await parseResponse(voiceResponse);
            if (!voiceResponse.ok || !voiceData?.vocal_id) {
                throw new Error(getErrorMessage(voiceData, "Não foi possível criar o perfil vocal na Mureka."));
            }
            vocalId = voiceData.vocal_id;
        }

        const response = await fetch(`${API_BASE_URL}/api/music/generate`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": `Bearer ${token}`
            },
            body: JSON.stringify({ prompt, style, title: title || null, duration, model: modelInput?.value || "mureka-7.6", instrumental, lyrics, source_reference_id: sourceReferenceId, vocal_id: vocalId })
        });
        const data = await parseResponse(response);

        if (!response.ok) {
            throw new Error(getErrorMessage(data, `Erro HTTP ${response.status}`));
        }
        if (data?.success === false) {
            throw new Error(getErrorMessage(data, "A API não conseguiu aceitar o pedido."));
        }
        if (data?.notice) {
            showToast(data.notice, "warning");
        }

        if (data?.mock === true) {
            const diagnostics = data.diagnostics || {};
            const diagnosticLines = [
                data.message || "Teste simulado concluído. Nenhum áudio foi gerado e nenhum crédito foi descontado.",
                "",
                "DIAGNÓSTICO DO PEDIDO",
                `Modelo: ${data.model || "não informado"}`,
                `Endpoint preparado: ${data.endpoint || "não informado"}`,
                `Descrição recebida: ${Number(diagnostics.prompt_characters || 0)} caracteres`,
                `Estilo recebido: ${Number(diagnostics.style_characters || 0)} caracteres`,
                `Prompt combinado: ${Number(diagnostics.combined_prompt_characters || 0)} caracteres`,
                `Letra recebida: ${Number(diagnostics.lyrics_characters || 0)} caracteres`,
                `Áudio de referência: ${diagnostics.has_reference_audio ? "sim" : "não"}`,
                `Vocal ID: ${diagnostics.has_vocal_id ? "sim" : "não"}`,
                `Instrumental: ${diagnostics.instrumental ? "sim" : "não"}`,
                `Campos preparados: ${Array.isArray(diagnostics.payload_fields) ? diagnostics.payload_fields.join(", ") : "não informados"}`
            ];
            showGenerationStatus("Teste técnico concluído", diagnosticLines.join("\n"), true);
            showToast("Teste técnico concluído sem custos de geração.", "success");
            console.info("StudioMusic.AI mock diagnostics:", diagnostics);
            return;
        }

        const songId = data.song_id || data.id;
        if (!songId) {
            throw new Error(data.message || "O servidor aceitou o pedido, mas não devolveu o ID da música.");
        }

        showGenerationStatus(
            "A música está a ser criada...",
            "O pedido foi aceite. Isto pode demorar alguns minutos; não feches esta página.",
            true
        );

        const completedSong = await waitForMusicGeneration(songId, token);
        const audioUrl = completedSong.audio_url || completedSong.audioUrl || completedSong.url ||
            completedSong.file_url || completedSong.fileUrl || completedSong.clips?.[0]?.audio_url || "";

        if (!audioUrl) {
            throw new Error("A geração terminou, mas o servidor ainda não disponibilizou o áudio.");
        }

        const generatedTitle = completedSong.title || title || "Minha música StudioMusic.AI";
        const finalAudioUrl = resolveAudioUrl(audioUrl);
        showGenerationStatus("Música criada com sucesso!", "A tua música está pronta para reprodução.", true);
        showToast("Música criada com sucesso!", "success");
        showPlayer(generatedTitle, finalAudioUrl, completedSong.duration || duration);
        activePlayback = {
            songId: Number(completedSong.id || songId) || null,
            title: generatedTitle,
            url: finalAudioUrl,
            coverUrl: completedSong.cover_url || completedSong.coverUrl || ""
        };
        void loadSongs(true);
    } catch (error) {
        console.error("Erro ao gerar música:", error);
        const message = error instanceof TypeError && error.message === "Failed to fetch"
            ? "Não foi possível contactar o backend. Verifica o CORS_ALLOWED_ORIGINS no Render e confirma se o serviço está Live."
            : (error.message || "Não foi possível gerar a música.");
        showGenerationStatus("Erro ao gerar música", message, true);
        showToast(message, "error");
    } finally {
        setGenerateButtonLoading(false);
    }
}

async function waitForMusicGeneration(songId, token) {
    const pollIntervalMs = 5000;
    const maxWaitMs = 12 * 60 * 1000;
    const startedAt = Date.now();

    while (Date.now() - startedAt < maxWaitMs) {
        await new Promise(resolve => setTimeout(resolve, pollIntervalMs));
        const response = await fetch(`${API_BASE_URL}/api/music/${encodeURIComponent(songId)}/status`, {
            method: "GET",
            cache: "no-store",
            headers: {
                "Accept": "application/json",
                "Authorization": `Bearer ${token}`
            }
        });
        const data = await parseResponse(response);
        if (!response.ok) {
            throw new Error(getErrorMessage(data, `Não foi possível consultar a geração (HTTP ${response.status}).`));
        }

        const state = String(data.generation_status || data.status || "pending").toLowerCase();
        if (["completed", "complete", "succeeded", "success"].includes(state)) {
            return data;
        }
        if (["failed", "error", "cancelled", "canceled"].includes(state)) {
            throw new Error(data.generation_error || data.error || data.message || "A geração da música falhou no serviço de música.");
        }
        showGenerationStatus(
            "A música está a ser criada...",
            "A geração continua em processamento. Aguarda, por favor.",
            true
        );
    }
    throw new Error("A geração está a demorar mais do que o esperado. A música pode continuar a ser processada; consulta Minhas músicas mais tarde.");
}
/* ============================================================
   PLAYER
   ============================================================ */

function showPlayer(title, url, duration = "") {
    if (!audioPlayerContainer || !audioPlayer) {
        return;
    }

    const finalUrl = resolveAudioUrl(url);

    if (!finalUrl) {
        showToast("O endereço do áudio não é válido.", "error");
        return;
    }

    if (playerTitle) {
        playerTitle.textContent = title || "Música StudioMusic.AI";
    }

    if (playerSubtitle) {
        playerSubtitle.textContent = duration
            ? `Duração: ${duration} segundos`
            : "Música gerada pelo StudioMusic.AI";
    }

    audioPlayer.src = finalUrl;
    audioPlayer.load();

    if (downloadBtn) {
        downloadBtn.dataset.url = finalUrl;
        downloadBtn.dataset.filename =
            sanitizeFilename(title) || "StudioMusic.mp3";
    }

    audioPlayerContainer.classList.remove("hidden");

    if (typeof updateGlobalPlayerUI === "function") updateGlobalPlayerUI();

    setTimeout(() => {
        audioPlayerContainer.scrollIntoView({
            behavior: "smooth",
            block: "center"
        });
    }, 100);
}


function hidePlayer() {
    if (audioPlayerContainer) {
        audioPlayerContainer.classList.add("hidden");
    }

    if (audioPlayer) {
        audioPlayer.pause();
        audioPlayer.removeAttribute("src");
        audioPlayer.load();
    }
}


/* ============================================================
   RESOLVER URL DO ÁUDIO
   ============================================================ */

function resolveAudioUrl(url) {
    if (!url) {
        return "";
    }

    const value = String(url).trim();

    if (!value) {
        return "";
    }

    if (
        value.startsWith("http://") ||
        value.startsWith("https://") ||
        value.startsWith("blob:")
    ) {
        return value;
    }

    if (value.startsWith("/")) {
        return `${API_BASE_URL}${value}`;
    }

    return `${API_BASE_URL}/${value}`;
}


/* ============================================================
   RESPOSTAS DA API
   ============================================================ */

async function parseResponse(response) {
    const contentType = response.headers.get("content-type") || "";

    if (contentType.includes("application/json")) {
        return await response.json();
    }

    const text = await response.text();

    return {
        message: text
    };
}


function getErrorMessage(data, fallback = "Ocorreu um erro.") {
    const detail = data?.detail ?? data?.message ?? data?.error;

    if (typeof detail === "string" && detail.trim()) {
        return detail;
    }

    if (detail !== undefined && detail !== null) {
        try {
            return JSON.stringify(detail);
        } catch {
            // Usar a mensagem padrão.
        }
    }

    return fallback;
}


/* ============================================================
   DOWNLOAD DO PLAYER
   ============================================================ */

async function handleDownload(event) {
    event?.preventDefault();

    // O player global e o player clássico usam exactamente o mesmo fluxo
    // de download utilizado nos cartões de Minhas músicas.
    const url = activePlayback?.url || downloadBtn?.dataset.url || audioPlayer?.currentSrc || audioPlayer?.src || "";
    if (!url) {
        showToast("Primeiro reproduz ou selecciona uma música para descarregar.", "warning");
        return;
    }

    const title = activePlayback?.title || playerTitle?.textContent || "Música StudioMusic.AI";
    const rawSongId = activePlayback?.songId || audioPlayer?.dataset?.songId || null;
    const songId = Number(rawSongId);
    const validSongId = Number.isSafeInteger(songId) && songId > 0 ? songId : null;

    await downloadAudio(
        encodeURIComponent(url),
        encodeURIComponent(title),
        validSongId
    );
}


/* ============================================================
   MINHAS MÚSICAS — CARREGAR DO BACKEND
   ============================================================ */

async function loadSongs(silent = false) {
    const container = document.getElementById("songsList");

    if (!container) {
        console.error("Minhas músicas: songsList não encontrado.");
        return;
    }

    const token = localStorage.getItem("access_token");

    if (!token) {
        container.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">lock</span>
                <h3>Sessão não iniciada</h3>
                <p>Inicia sessão para visualizar as tuas músicas.</p>
            </div>
        `;
        return;
    }

    // Carregar favoritos em paralelo sem atrasar a apresentação das músicas.
    const favoritesPromise = loadFavorites();

    if (!silent) {
        container.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">hourglass_empty</span>
                <p>A carregar as tuas músicas...</p>
            </div>
        `;
    }

    try {
        const response = await fetch(`${API_BASE_URL}/api/music`, {
            method: "GET",
            cache: "no-store",
            headers: {
                Authorization: `Bearer ${token}`,
                Accept: "application/json"
            }
        });

        const data = await parseResponse(response);

        if (!response.ok) {
            throw new Error(
                getErrorMessage(data, `Erro HTTP ${response.status}`)
            );
        }

        let songs = [];

        if (Array.isArray(data)) {
            songs = data;
        } else if (Array.isArray(data?.songs)) {
            songs = data.songs;
        } else if (Array.isArray(data?.music)) {
            songs = data.music;
        } else if (Array.isArray(data?.data)) {
            songs = data.data;
        }

        allSongs = songs;
        renderSongs(allSongs);
        void favoritesPromise;

    } catch (error) {
        console.error("Erro ao carregar Minhas músicas:", error);

        if (!silent || !container.querySelector(".song-card")) {
            container.innerHTML = `
                <div class="empty-state">
                    <span class="material-icons">error_outline</span>
                    <h3>Erro ao carregar músicas</h3>
                    <p>${escapeHtml(error.message || "Verifica a ligação ao servidor.")}</p>
                    <button
                        type="button"
                        class="btn-primary"
                        onclick="loadSongs()"
                    >
                        Tentar novamente
                    </button>
                </div>
            `;
        }
    }
}


/* ============================================================
   MINHAS MÚSICAS — APRESENTAR
   ============================================================ */

function renderSongs(songs) {
    const container = document.getElementById("songsList");

    if (!container || !Array.isArray(songs)) {
        return;
    }

    if (songs.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">library_music</span>
                <h3>Ainda não tens músicas</h3>
                <p>As músicas que criares aparecerão aqui.</p>
            </div>
        `;
        return;
    }

    container.innerHTML = songs.map(createSongCard).join("");

    updateFavoriteButtons();
}


/* ============================================================
   CARTÃO DE MÚSICA
   ============================================================ */

function createSongCard(song) {
    const songId = Number(song.id ?? song.song_id);
    const validSongId = Number.isSafeInteger(songId) && songId > 0;

    const title = song.title || song.name || "Minha música StudioMusic.AI";

    const audioUrl =
        song.audio_url ||
        song.audioUrl ||
        song.url ||
        song.file_url ||
        song.fileUrl ||
        "";

    const coverUrl = song.cover_url || song.coverUrl || "";
    const duration = song.duration || "";
    const createdAt = song.created_at || song.createdAt || "";

    const isPublic =
        song.is_public === true ||
        song.is_public === 1 ||
        song.is_public === "1";

    const isCompleted =
        String(song.status || "").toLowerCase() === "completed";

    const isFavorite = validSongId && favoriteSongIds.has(songId);

    const coverMarkup = coverUrl
        ? `
            <img
                class="song-cover"
                src="${escapeAttribute(resolveAudioUrl(coverUrl))}"
                alt="Capa de ${escapeAttribute(title)}"
                loading="lazy"
                decoding="async"
                onerror="this.style.display='none';this.nextElementSibling.style.display='flex';"
            >
            <span class="material-icons song-cover-fallback" style="display:none">
                music_note
            </span>
        `
        : `
            <span class="material-icons song-cover-fallback">music_note</span>
        `;

    return `
        <div class="song-card" data-song-id="${validSongId ? songId : ""}">
            <div class="song-card-icon">
                ${coverMarkup}
            </div>

            <div class="song-card-info">
                <h3>${escapeHtml(title)}</h3>

                ${duration ? `<p>${escapeHtml(String(duration))} segundos</p>` : ""}

                ${createdAt ? `<small>${formatDate(createdAt)}</small>` : ""}

                ${
                    isPublic
                        ? `<small class="song-public-status">
                            <span class="material-icons" style="font-size:14px;vertical-align:middle">public</span>
                            Publicada na Comunidade
                           </small>`
                        : ""
                }
            </div>

            <div class="song-card-actions">
                ${
                    audioUrl
                        ? `
                            <button
                                type="button"
                                class="icon-button"
                                title="Reproduzir"
                                aria-label="Reproduzir música"
                                onclick="playSong('${encodeURIComponent(audioUrl)}','${encodeURIComponent(title)}','${encodeURIComponent(coverUrl)}',${validSongId ? songId : "null"})"
                            >
                                <span class="material-icons">play_arrow</span>
                            </button>

                            <button
                                type="button"
                                class="icon-button song-download-btn"
                                title="Baixar"
                                aria-label="Baixar música"
                                data-audio-url="${escapeAttribute(audioUrl)}"
                                data-song-title="${escapeAttribute(title)}"
                                data-song-id="${validSongId ? songId : ""}"
                            >
                                <span class="material-icons">download</span>
                            </button>
                        `
                        : ""
                }

                ${
                    validSongId
                        ? `
                            <button
                                type="button"
                                class="icon-button favorite-button"
                                data-favorite-id="${songId}"
                                onclick="toggleFavorite(${songId}, this)"
                                title="${isFavorite ? "Remover dos favoritos" : "Adicionar aos favoritos"}"
                                aria-label="${isFavorite ? "Remover dos favoritos" : "Adicionar aos favoritos"}"
                            >
                                <span class="material-icons">${isFavorite ? "favorite" : "favorite_border"}</span>
                            </button>
                        `
                        : ""
                }

                ${
                    validSongId && isCompleted
                        ? `
                            <button
                                type="button"
                                class="icon-button publish-button"
                                data-publish-song-id="${songId}"
                                onclick="toggleSongPublication(${songId}, this)"
                                title="${isPublic ? "Retirar da Comunidade" : "Publicar na Comunidade"}"
                                aria-label="${isPublic ? "Retirar da Comunidade" : "Publicar na Comunidade"}"
                            >
                                <span class="material-icons">${isPublic ? "public_off" : "public"}</span>
                            </button>
                        `
                        : ""
                }

                ${
                    validSongId
                        ? `
                            <button
                                type="button"
                                class="icon-button delete-button"
                                title="Eliminar música"
                                aria-label="Eliminar música"
                                onclick="deleteSong(${songId})"
                            >
                                <span class="material-icons">delete</span>
                            </button>
                        `
                        : ""
                }
            </div>
        </div>
    `;
}


/* ============================================================
   APAGAR MÚSICA
   ============================================================ */

async function deleteSong(songId) {
    const id = Number(songId);

    if (!Number.isSafeInteger(id) || id <= 0) {
        showToast("ID da música não encontrado.", "error");
        return;
    }

    const song = allSongs.find(
        item => Number(item.id ?? item.song_id) === id
    );

    const songTitle = song?.title || song?.name || "esta música";

    if (!window.confirm(
        `Tens a certeza de que desejas eliminar "${songTitle}"?\n\nEsta ação não pode ser desfeita.`
    )) {
        return;
    }

    try {
        showToast("A eliminar a música...", "info");

        const token = localStorage.getItem("access_token");

        const response = await fetch(`${API_BASE_URL}/api/music/${id}`, {
            method: "DELETE",
            headers: token ? { Authorization: `Bearer ${token}` } : {}
        });

        const data = await parseResponse(response);

        if (!response.ok || data?.success === false) {
            throw new Error(
                getErrorMessage(data, `Erro HTTP ${response.status}`)
            );
        }

        allSongs = allSongs.filter(
            item => Number(item.id ?? item.song_id) !== id
        );

        favoriteSongIds.delete(id);

        renderSongs(allSongs);

        if (
            song &&
            audioPlayer &&
            playerTitle &&
            playerTitle.textContent === songTitle
        ) {
            hidePlayer();
        }

        await loadFavorites();

        showToast(data.message || "Música eliminada com sucesso.", "success");

    } catch (error) {
        console.error("Erro ao eliminar música:", error);
        showToast(error.message || "Não foi possível eliminar a música.", "error");
    }
}


/* ============================================================
   REPRODUZIR MÚSICA
   ============================================================ */

async function playSong(encodedUrl, encodedTitle, encodedCover = "", songId = null) {
    const url = decodeURIComponent(encodedUrl);
    const title = decodeURIComponent(encodedTitle);
    const coverUrl = encodedCover ? decodeURIComponent(encodedCover) : "";
    const finalUrl = resolveAudioUrl(url);
    const numericId = Number(songId) > 0 ? Number(songId) : null;

    globalPlaybackQueue = allSongs.filter(song => getPlayableSongUrl(song));
    globalQueueIndex = globalPlaybackQueue.findIndex(song =>
        numericId && Number(song.id ?? song.song_id) === numericId
    );
    if (globalQueueIndex < 0) {
        globalPlaybackQueue = [{
            id: numericId,
            title,
            audio_url: finalUrl,
            cover_url: coverUrl,
            artist: getCurrentArtistName()
        }];
        globalQueueIndex = 0;
    }

    activePlayback = { songId: numericId, title, url: finalUrl, coverUrl };
    showPlayer(title, finalUrl);
    if (audioPlayer) audioPlayer.play().catch(() => console.log("Autoplay bloqueado pelo navegador."));
}


/* ============================================================
   PESQUISAR MINHAS MÚSICAS
   ============================================================ */

function searchSongs() {
    if (!songSearch) {
        return;
    }

    const query = songSearch.value.trim().toLowerCase();

    if (!query) {
        renderSongs(allSongs);
        return;
    }

    const filtered = allSongs.filter(song => {
        const title = String(song.title || song.name || "").toLowerCase();
        const prompt = String(song.prompt || "").toLowerCase();

        return title.includes(query) || prompt.includes(query);
    });

    renderSongs(filtered);
}


/* ============================================================
   ARMAZENAMENTO LOCAL POR UTILIZADOR
   ============================================================ */

function getUserStorageKey(type) {
    let user = {};

    try {
        user = JSON.parse(localStorage.getItem("user") || "{}");
    } catch {
        user = {};
    }

    const identity =
        user.id ??
        user.user_id ??
        user.email ??
        user.username ??
        user.name;

    if (!identity) {
        return null;
    }

    return `studiomusic_${type}_${String(identity).toLowerCase()}`;
}


/* ============================================================
   FAVORITOS — PEDIDOS À API
   ============================================================ */

function getFavoriteHeaders() {
    const token = localStorage.getItem("access_token");

    if (!token) {
        throw new Error("Inicia sessão para gerir os favoritos.");
    }

    return {
        Authorization: `Bearer ${token}`,
        Accept: "application/json"
    };
}


async function favoriteRequest(url, options = {}) {
    const headers = {
        ...getFavoriteHeaders(),
        ...(options.headers || {})
    };

    const response = await fetch(url, {
        ...options,
        headers
    });

    let data = null;

    if (response.status !== 204) {
        data = await parseResponse(response);
    }

    if (!response.ok) {
        throw new Error(
            getErrorMessage(data, `Erro HTTP ${response.status}`)
        );
    }

    return data;
}


function getFavoriteSongId(item) {
    if (!item || typeof item !== "object") {
        return null;
    }

    const id =
        item.song_id ??
        item.music_id ??
        item.song?.id ??
        item.music?.id ??
        item.id;

    const number = Number(id);

    return Number.isSafeInteger(number) && number > 0
        ? number
        : null;
}


function updateFavoriteButtons() {
    document.querySelectorAll(".favorite-button").forEach(button => {
        const songId = Number(button.dataset.favoriteId);
        const icon = button.querySelector(".material-icons");

        if (!icon || !Number.isSafeInteger(songId)) {
            return;
        }

        const isFavorite = favoriteSongIds.has(songId);

        icon.textContent = isFavorite ? "favorite" : "favorite_border";
        button.classList.toggle("is-favorite", isFavorite);

        button.title = isFavorite
            ? "Remover dos favoritos"
            : "Adicionar aos favoritos";

        button.setAttribute("aria-label", button.title);
    });
}


/* ============================================================
   ADICIONAR OU REMOVER FAVORITO
   ============================================================ */

async function toggleFavorite(songId, button = null) {
    const id = Number(songId);

    if (!Number.isSafeInteger(id) || id <= 0) {
        showToast("Não foi possível identificar esta música.", "error");
        return;
    }

    if (button) {
        button.disabled = true;
    }

    try {
        const data = await favoriteRequest(FAVORITES_API, {
            method: "GET"
        });

        const list = Array.isArray(data)
            ? data
            : data?.favorites || data?.songs || data?.data || [];

        favoriteSongIds = new Set(
            list.map(getFavoriteSongId).filter(value => value !== null)
        );

        const alreadyFavorite = favoriteSongIds.has(id);

        if (alreadyFavorite) {
            await favoriteRequest(
                `${API_BASE_URL}/api/music/${id}/favorite`,
                { method: "DELETE" }
            );

            favoriteSongIds.delete(id);
            showToast("Música removida dos favoritos.", "success");
        } else {
            await favoriteRequest(
                `${API_BASE_URL}/api/music/${id}/favorite`,
                { method: "POST" }
            );

            favoriteSongIds.add(id);
            showToast("Música adicionada aos favoritos.", "success");
        }

        updateFavoriteButtons();
        await loadFavorites();

    } catch (error) {
        console.error("Erro ao alterar favorito:", error);

        showToast(
            error.message || "Não foi possível atualizar os favoritos.",
            "error"
        );

    } finally {
        if (button) {
            button.disabled = false;
        }
    }
}


/* ============================================================
   CARREGAR FAVORITOS
   ============================================================ */

async function loadFavorites() {
    if (!favoritesList) {
        /*
           Mesmo quando a secção Favoritos não está visível,
           atualizar os IDs permite pintar os ícones nas músicas.
        */
        try {
            const data = await favoriteRequest(FAVORITES_API, {
                method: "GET"
            });

            const list = Array.isArray(data)
                ? data
                : data?.favorites || data?.songs || data?.data || [];

            favoriteSongIds = new Set(
                list.map(getFavoriteSongId).filter(id => id !== null)
            );

            updateFavoriteButtons();
        } catch (error) {
            console.warn("Não foi possível atualizar os IDs favoritos:", error);
        }

        return;
    }

    try {
        const data = await favoriteRequest(FAVORITES_API, {
            method: "GET"
        });

        let favorites = [];

        if (Array.isArray(data)) {
            favorites = data;
        } else if (Array.isArray(data?.favorites)) {
            favorites = data.favorites;
        } else if (Array.isArray(data?.songs)) {
            favorites = data.songs;
        } else if (Array.isArray(data?.data)) {
            favorites = data.data;
        }

        favoriteSongIds = new Set(
            favorites.map(getFavoriteSongId).filter(id => id !== null)
        );

        updateFavoriteButtons();

        if (favorites.length === 0) {
            favoritesList.innerHTML = `
                <div class="empty-state">
                    <span class="material-icons">favorite_border</span>
                    <h3>Nenhuma música favorita</h3>
                    <p>As músicas que adicionares aos favoritos aparecerão aqui.</p>
                </div>
            `;
            return;
        }

        favoritesList.innerHTML = favorites.map(item => {
            const song = item.song || item.music || item;

            const id = getFavoriteSongId(item) ??
                getFavoriteSongId(song);

            const title =
                song.title ||
                song.name ||
                item.title ||
                "Música sem título";

            const audioUrl =
                song.audio_url ||
                song.audioUrl ||
                song.url ||
                item.audio_url ||
                item.url ||
                "";

            const coverUrl =
                song.cover_url ||
                song.coverUrl ||
                item.cover_url ||
                "";

            return `
                <div class="song-card">
                    <div class="song-card-icon">
                        <span class="material-icons">favorite</span>
                    </div>

                    <div class="song-card-info">
                        <h3>${escapeHtml(title)}</h3>
                    </div>

                    <div class="song-card-actions">
                        ${
                            audioUrl
                                ? `
                                    <button
                                        type="button"
                                        class="icon-button"
                                        title="Reproduzir"
                                        onclick="playSong('${encodeURIComponent(audioUrl)}','${encodeURIComponent(title)}','${encodeURIComponent(coverUrl)}',${id ?? "null"})"
                                    >
                                        <span class="material-icons">play_arrow</span>
                                    </button>
                                `
                                : ""
                        }

                        ${
                            id
                                ? `
                                    <button
                                        type="button"
                                        class="icon-button favorite-button"
                                        data-favorite-id="${id}"
                                        onclick="toggleFavorite(${id}, this)"
                                        title="Remover dos favoritos"
                                    >
                                        <span class="material-icons">favorite</span>
                                    </button>
                                `
                                : ""
                        }
                    </div>
                </div>
            `;
        }).join("");

        updateFavoriteButtons();

    } catch (error) {
        console.error("Erro ao carregar favoritos:", error);

        favoritesList.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">error_outline</span>
                <h3>Não foi possível carregar os favoritos</h3>
                <p>${escapeHtml(error.message || "Verifica a ligação ao servidor.")}</p>
            </div>
        `;
    }
}


/* ============================================================
   PUBLICAR OU RETIRAR MÚSICA DA COMUNIDADE
   ============================================================ */

async function toggleSongPublication(songId, button = null) {
    const id = Number(songId);

    if (!Number.isSafeInteger(id) || id <= 0) {
        showToast("ID da música inválido.", "error");
        return;
    }

    const song = allSongs.find(
        item => Number(item.id ?? item.song_id) === id
    );

    if (!song) {
        showToast("Música não encontrada na tua biblioteca.", "error");
        return;
    }

    const isPublic =
        song.is_public === true ||
        song.is_public === 1 ||
        song.is_public === "1";

    const title = song.title || song.name || "esta música";

    const confirmed = window.confirm(
        isPublic
            ? `Desejas retirar "${title}" da Comunidade?`
            : `Desejas publicar "${title}" na Comunidade?`
    );

    if (!confirmed) {
        return;
    }

    const token = localStorage.getItem("access_token");

    if (!token) {
        showToast("A tua sessão expirou. Inicia sessão novamente.", "error");
        return;
    }

    if (button) {
        button.disabled = true;
    }

    try {
        const response = await fetch(
            `${API_BASE_URL}/api/community/${id}/publish`,
            {
                method: isPublic ? "DELETE" : "POST",
                headers: {
                    Authorization: `Bearer ${token}`,
                    Accept: "application/json"
                }
            }
        );

        const data = await parseResponse(response);

        if (!response.ok || data?.success === false) {
            throw new Error(
                getErrorMessage(data, `Erro HTTP ${response.status}`)
            );
        }

        song.is_public = !isPublic;

        const query = songSearch?.value.trim().toLowerCase() || "";

        const visibleSongs = query
            ? allSongs.filter(item => {
                const itemTitle = String(item.title || item.name || "").toLowerCase();
                const prompt = String(item.prompt || "").toLowerCase();

                return itemTitle.includes(query) || prompt.includes(query);
            })
            : allSongs;

        renderSongs(visibleSongs);

        const communityPage = document.getElementById("page-comunidade");

        if (communityPage?.classList.contains("active")) {
            await loadCommunitySongs();
        }

        showToast(
            isPublic
                ? "Música retirada da Comunidade."
                : "Música publicada na Comunidade.",
            "success"
        );

    } catch (error) {
        console.error("Erro ao alterar publicação:", error);

        showToast(
            error.message || "Não foi possível atualizar a publicação.",
            "error"
        );

    } finally {
        if (button) {
            button.disabled = false;
        }
    }
}


/* ============================================================
   COMUNIDADE — CARREGAR MÚSICAS PUBLICADAS
   ============================================================ */

async function loadCommunitySongs() {
    const container = document.getElementById("communitySongsList");

    if (!container) {
        console.error("Comunidade: elemento communitySongsList não encontrado.");
        return;
    }

    container.innerHTML = `
        <div class="empty-state">
            <span class="material-icons">hourglass_empty</span>
            <p>A carregar músicas da comunidade...</p>
        </div>
    `;

    try {
        const response = await fetch(`${API_BASE_URL}/api/community`, {
            method: "GET",
            cache: "no-store",
            headers: {
                Accept: "application/json"
            }
        });

        const data = await parseResponse(response);

        if (!response.ok) {
            throw new Error(
                getErrorMessage(data, `Erro HTTP ${response.status}`)
            );
        }

        if (Array.isArray(data)) {
            communitySongs = data;
        } else if (Array.isArray(data?.songs)) {
            communitySongs = data.songs;
        } else if (Array.isArray(data?.music)) {
            communitySongs = data.music;
        } else if (Array.isArray(data?.data)) {
            communitySongs = data.data;
        } else if (Array.isArray(data?.items)) {
            communitySongs = data.items;
        } else {
            communitySongs = [];
        }

        renderCommunitySongs();

    } catch (error) {
        console.error("Erro ao carregar comunidade:", error);

        container.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">error_outline</span>
                <h3>Erro ao carregar comunidade</h3>
                <p>${escapeHtml(error.message || "Não foi possível obter as músicas publicadas.")}</p>
                <button
                    type="button"
                    onclick="loadCommunitySongs()"
                    class="btn-primary"
                >
                    Tentar novamente
                </button>
            </div>
        `;
    }
}


/* ============================================================
   COMUNIDADE — PESQUISAR E APRESENTAR
   ============================================================ */

function renderCommunitySongs() {
    const container = document.getElementById("communitySongsList");

    if (!container) {
        console.error("Comunidade: communitySongsList não encontrado.");
        return;
    }

    const query = communitySearch?.value.trim().toLowerCase() || "";

    const filteredSongs = communitySongs.filter(song => {
        const title = String(song.title || song.name || "").toLowerCase();

        const artist = String(
            song.owner_name ||
            song.artist_name ||
            song.user_name ||
            song.username ||
            ""
        ).toLowerCase();

        const prompt = String(song.prompt || "").toLowerCase();

        return (
            title.includes(query) ||
            artist.includes(query) ||
            prompt.includes(query)
        );
    });

    if (filteredSongs.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">library_music</span>
                <h3>${query ? "Nenhum resultado encontrado" : "Nenhuma música publicada"}</h3>
                <p>
                    ${
                        query
                            ? "Tenta pesquisar por outro título ou artista."
                            : "As músicas públicas aparecerão aqui."
                    }
                </p>
            </div>
        `;
        return;
    }

    container.innerHTML = "";

    filteredSongs.forEach(song => {
        const songId = Number(song.id ?? song.song_id);

        const title = String(song.title || song.name || "Música sem título");

        const artist = String(
            song.owner_name ||
            song.artist_name ||
            song.user_name ||
            song.username ||
            "Artista"
        );

        const audioUrl = resolveAudioUrl(
            song.audio_url ||
            song.audioUrl ||
            song.url ||
            song.file_url ||
            song.fileUrl ||
            ""
        );

        const coverUrl = resolveAudioUrl(
            song.cover_url ||
            song.coverUrl ||
            ""
        );

        const card = document.createElement("div");

        card.className = "song-card community-song-card";

        const coverHTML = coverUrl
            ? `
                <img
                    src="${escapeAttribute(coverUrl)}"
                    alt="Capa da música"
                    loading="lazy"
                    onerror="this.style.display='none'"
                >
            `
            : `<span class="material-icons">music_note</span>`;

        card.innerHTML = `
            <div class="song-cover">
                ${coverHTML}
            </div>

            <div class="song-info">
                <h3 class="song-title">${escapeHtml(title)}</h3>

                <p class="song-artist">
                    <span class="material-icons">person</span>
                    ${escapeHtml(artist)}
                </p>

                <div class="song-actions">
                    <button
                        type="button"
                        class="icon-button community-play-btn"
                        title="Reproduzir música"
                        aria-label="Reproduzir música"
                        ${!audioUrl ? "disabled" : ""}
                    >
                        <span class="material-icons">play_arrow</span>
                    </button>

                    <button
                        type="button"
                        class="icon-button community-download-btn"
                        title="Descarregar música"
                        aria-label="Descarregar música"
                        ${!audioUrl ? "disabled" : ""}
                    >
                        <span class="material-icons">download</span>
                    </button>
                </div>
            </div>
        `;

        const playButton = card.querySelector(".community-play-btn");

        if (playButton && audioUrl) {
            playButton.addEventListener("click", () => {
                playSong(
                    encodeURIComponent(audioUrl),
                    encodeURIComponent(title),
                    encodeURIComponent(coverUrl),
                    Number.isSafeInteger(songId) && songId > 0
                        ? songId
                        : null
                );
            });
        }

        const downloadButton = card.querySelector(".community-download-btn");

        if (downloadButton && audioUrl) {
            downloadButton.addEventListener("click", () => {
                downloadAudio(encodeURIComponent(audioUrl), encodeURIComponent(title), songId);
            });
        }

        container.appendChild(card);
    });

    console.log(
        `Comunidade: ${filteredSongs.length} músicas apresentadas.`
    );
}


/* ============================================================
   DOWNLOAD DE ÁUDIO
   ============================================================ */

async function downloadAudio(encodedUrl, encodedTitle = "StudioMusic", songId = null) {
    let finalUrl = "";
    let title = "StudioMusic";

    try {
        // Os botões de Minhas músicas enviam valores codificados pelo HTML.
        // Aceita também valores já descodificados para evitar falhas por dupla codificação.
        try { finalUrl = decodeURIComponent(String(encodedUrl || "")); }
        catch (_) { finalUrl = String(encodedUrl || ""); }
        try { title = decodeURIComponent(String(encodedTitle || "StudioMusic")); }
        catch (_) { title = String(encodedTitle || "StudioMusic"); }

        finalUrl = resolveAudioUrl(finalUrl);
        if (!finalUrl) throw new Error("O endereço do áudio desta música não está disponível.");

        const numericSongId = Number(songId);
        const hasSongId = Number.isSafeInteger(numericSongId) && numericSongId > 0;
        const token = localStorage.getItem("access_token");
        if (hasSongId && !token) throw new Error("A tua sessão expirou. Inicia sessão novamente para descarregar esta música.");

        const downloadUrl = hasSongId
            ? `${API_BASE_URL}/api/music/${numericSongId}/download`
            : finalUrl;

        const response = await fetch(downloadUrl, {
            method: "GET",
            headers: hasSongId ? { Authorization: `Bearer ${token}` } : {},
            cache: "no-store"
        });

        if (!response.ok) {
            let detail = "";
            try {
                const data = await response.clone().json();
                detail = data.detail || data.message || "";
            } catch (_) {}
            throw new Error(detail || `Não foi possível descarregar a música (HTTP ${response.status}).`);
        }

        const contentType = (response.headers.get("content-type") || "").toLowerCase();
        if (contentType.includes("application/json") || contentType.includes("text/html")) {
            throw new Error("O servidor respondeu, mas não enviou um ficheiro de áudio.");
        }

        const blob = await response.blob();
        if (!blob.size) throw new Error("O ficheiro de áudio recebido está vazio.");

        const safeTitle = sanitizeFilename(title) || "StudioMusic";
        const disposition = response.headers.get("content-disposition") || "";
        const nameMatch = disposition.match(/filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i);
        let serverFilename = "";
        if (nameMatch) {
            try { serverFilename = decodeURIComponent(nameMatch[1] || nameMatch[2] || ""); }
            catch (_) { serverFilename = nameMatch[2] || ""; }
        }

        const extensionSource = serverFilename || new URL(finalUrl, window.location.href).pathname;
        const extensionMatch = extensionSource.match(/\.(mp3|wav|m4a|ogg|flac)(?:$|[?#])/i);
        const extension = extensionMatch ? extensionMatch[1].toLowerCase() : "mp3";
        const filename = safeTitle.toLowerCase().endsWith(`.${extension}`)
            ? safeTitle
            : `${safeTitle}.${extension}`;

        const blobUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = blobUrl;
        link.download = filename;
        link.style.display = "none";
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(blobUrl), 30000);
        showToast("Download iniciado: " + filename, "success");
    } catch (error) {
        console.error("Erro ao descarregar música de Minhas músicas:", error);
        showToast(error.message || "Não foi possível descarregar esta música. Tenta novamente.", "error");
    }
}

/* ============================================================
   MINHA VOZ — SELECIONAR E PRÉ-VISUALIZAR ÁUDIO
   ============================================================ */

function initializeVoiceUpload() {
    const input = document.getElementById("voiceAudioInput");
    const selectButton = document.getElementById("selectVoiceBtn");
    const removeButton = document.getElementById("removeVoiceBtn");
    const info = document.getElementById("voiceAudioInfo");
    const filename = document.getElementById("voiceFileName");
    const preview = document.getElementById("voiceAudioPreview");

    if (!input || !selectButton || input.dataset.initialized === "true") {
        return;
    }

    input.dataset.initialized = "true";

    selectButton.addEventListener("click", () => input.click());

    input.addEventListener("change", () => {
        const file = input.files?.[0];

        if (!file) {
            return;
        }

        if (!/\.(mp3|wav|m4a|webm)$/i.test(file.name)) {
            showToast(
                "Formato inválido. Seleciona MP3, WAV, M4A ou WebM.",
                "warning"
            );
            input.value = "";
            return;
        }

        if (file.size > 20 * 1024 * 1024) {
            showToast("O áudio não pode ultrapassar 20 MB.", "warning");
            input.value = "";
            return;
        }

        if (voicePreviewUrl) {
            URL.revokeObjectURL(voicePreviewUrl);
            voicePreviewUrl = null;
        }

        selectedVoiceFile = file;
        voicePreviewUrl = URL.createObjectURL(file);

        if (filename) {
            filename.textContent = file.name;
        }

        if (preview) {
            preview.src = voicePreviewUrl;
            preview.load();
        }

        if (info) {
            info.classList.remove("hidden");
        }

        showToast("Áudio carregado para pré-visualização.", "success");
    });

    if (removeButton) {
        removeButton.addEventListener("click", () => {
            selectedVoiceFile = null;
            input.value = "";

            if (preview) {
                preview.pause();
                preview.removeAttribute("src");
                preview.load();
            }

            if (voicePreviewUrl) {
                URL.revokeObjectURL(voicePreviewUrl);
                voicePreviewUrl = null;
            }

            if (info) {
                info.classList.add("hidden");
            }

            if (filename) {
                filename.textContent = "";
            }

            showToast("Áudio removido.", "info");
        });
    }
}


/* ============================================================
   HISTÓRICO — GUARDAR NO BACKEND
   ============================================================ */

async function saveSongToHistory(songId) {
    const id = Number(songId);
    const token = localStorage.getItem("access_token");

    if (!Number.isSafeInteger(id) || id <= 0 || !token) {
        console.warn("Histórico: ID da música ou token inválido.", {
            songId,
            hasToken: Boolean(token)
        });
        return false;
    }

    try {
        const response = await fetch(
            `${API_BASE_URL}/api/music/${id}/history`,
            {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${token}`,
                    Accept: "application/json"
                }
            }
        );

        const data = await parseResponse(response);

        if (!response.ok) {
            console.error(
                "Erro ao guardar histórico no backend:",
                response.status,
                data
            );
            return false;
        }

        console.log("Histórico guardado no banco de dados:", id, data);
        return true;

    } catch (error) {
        console.error("Erro de ligação ao guardar histórico:", error);
        return false;
    }
}


/* ============================================================
   HISTÓRICO LOCAL
   ============================================================ */

function getHistory() {
    const key = getUserStorageKey("history");

    if (!key) {
        return [];
    }

    try {
        return JSON.parse(localStorage.getItem(key) || "[]");
    } catch (error) {
        console.error("Erro no histórico:", error);
        return [];
    }
}


function saveHistory(history) {
    const key = getUserStorageKey("history");

    if (!key) {
        showToast("Não foi possível identificar o utilizador.", "error");
        return;
    }

    localStorage.setItem(key, JSON.stringify(history));
}


function addToHistory(title, url, coverUrl = "") {
    if (!title || !url) {
        return;
    }

    let history = getHistory();

    if (
        history.length > 0 &&
        history[0].title === title &&
        history[0].url === url
    ) {
        if (coverUrl && !history[0].cover_url) {
            history[0].cover_url = coverUrl;
            saveHistory(history);
        }
        return;
    }

    history.unshift({
        title,
        url,
        cover_url: coverUrl,
        playedAt: new Date().toISOString()
    });

    history = history.slice(0, 50);

    saveHistory(history);
}


async function loadHistory() {
    if (!historyList) return;
    historyList.innerHTML = `<div class="empty-state"><span class="material-icons">hourglass_empty</span><p>A carregar o histórico...</p></div>`;
    const token = localStorage.getItem("access_token");
    let history = [];

    if (token) {
        try {
            const response = await fetch(`${API_BASE_URL}/api/music/history`, {
                method: "GET",
                headers: { Authorization: `Bearer ${token}`, Accept: "application/json" }
            });
            const data = await parseResponse(response);
            if (!response.ok) throw new Error(getErrorMessage(data, `Erro HTTP ${response.status}`));
            const rows = Array.isArray(data) ? data : (data?.history || data?.songs || []);
            history = rows.map(song => ({
                id: song.id ?? song.song_id ?? null,
                title: song.title || song.name || "Música StudioMusic.AI",
                url: song.audio_url || song.audioUrl || song.url || song.file_url || song.fileUrl || "",
                cover_url: song.cover_url || song.coverUrl || "",
                playedAt: song.played_at || song.playedAt || song.created_at || ""
            }));
        } catch (error) {
            console.error("Erro ao carregar histórico do servidor:", error);
        }
    }

    if (!history.length) history = getHistory();
    if (!history.length) {
        historyList.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">history</span>
                <h3>Histórico vazio</h3>
                <p>As músicas reproduzidas aparecerão aqui.</p>
            </div>`;
        return;
    }

    historyList.innerHTML = history.map(item => {
        const titleText = item.title || "Música StudioMusic.AI";
        const title = escapeHtml(titleText);
        const url = item.url || "";
        const coverUrl = item.cover_url || "";
        const songId = Number(item.id ?? item.song_id);
        const validSongId = Number.isSafeInteger(songId) && songId > 0;
        const playedAt = item.playedAt || item.played_at || item.created_at || "";
        return `
            <div class="song-card" data-song-id="${validSongId ? songId : ""}">
                <div class="song-card-icon"><span class="material-icons">history</span></div>
                <div class="song-card-info">
                    <h3>${title}</h3>
                    ${playedAt ? `<small>${formatDate(playedAt)}</small>` : ""}
                </div>
                <div class="song-card-actions">
                    ${url ? `
                        <button type="button" class="icon-button" title="Reproduzir"
                            onclick="playSong('${encodeURIComponent(url)}','${encodeURIComponent(titleText)}','${encodeURIComponent(coverUrl)}',${validSongId ? songId : "null"})">
                            <span class="material-icons">play_arrow</span>
                        </button>` : ""}
                </div>
            </div>`;
    }).join("");
}


/* ============================================================
   HEALTH CHECK DA API
   ============================================================ */

async function checkAPI() {
    setAPIStatus("checking", "Verificando...");

    try {
        const response = await fetch(`${API_BASE_URL}/api/health`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        console.log("API Health:", data);

        if (data.stability_configured === false) {
            setAPIStatus("warning", "API online — IA não configurada");
        } else {
            setAPIStatus("online", "API online");
        }

    } catch (error) {
        console.error("API indisponível:", error);
        setAPIStatus("offline", "API offline");
    }
}


function setAPIStatus(status, text) {
    if (apiStatusText) {
        apiStatusText.textContent = text;
    }

    if (!apiStatusDot) {
        return;
    }

    apiStatusDot.classList.remove(
        "online",
        "offline",
        "warning",
        "checking"
    );

    apiStatusDot.classList.add(status);
}


/* ============================================================
   LETRA DA MÚSICA
   ============================================================ */

function initializeLyricsField() {
    if (!lyricsInput) {
        console.warn("Campo da letra não encontrado no HTML.");
        return;
    }

    /*
       Preservar a letra guardada anteriormente.
       O armazenamento continua local, como na versão original.
    */
    const savedLyrics = localStorage.getItem("studiomusic_lyrics");

    if (savedLyrics !== null) {
        lyricsInput.value = savedLyrics.slice(0, MAX_LYRICS_LENGTH);
    }

    lyricsInput.addEventListener("input", () => {
        if (lyricsInput.value.length > MAX_LYRICS_LENGTH) {
            lyricsInput.value = lyricsInput.value.slice(0, MAX_LYRICS_LENGTH);
        }

        updateLyricsCounter();

        localStorage.setItem(
            "studiomusic_lyrics",
            lyricsInput.value
        );
    });

    if (clearLyricsBtn) {
        clearLyricsBtn.addEventListener("click", () => {
            if (!lyricsInput.value.trim()) {
                return;
            }

            if (!window.confirm("Tens a certeza de que pretendes apagar a letra?")) {
                return;
            }

            lyricsInput.value = "";
            localStorage.removeItem("studiomusic_lyrics");

            updateLyricsCounter();
            lyricsInput.focus();
        });
    }

    updateLyricsCounter();
}


function updateLyricsCounter() {
    if (!lyricsInput || !lyricsCounter) {
        return;
    }

    const total = lyricsInput.value.length;

    lyricsCounter.textContent =
        `${total.toLocaleString("pt-PT")} / ` +
        `${MAX_LYRICS_LENGTH.toLocaleString("pt-PT")} caracteres`;
}


function getLyrics() {
    return lyricsInput ? lyricsInput.value.trim() : "";
}


function resetLyrics() {
    if (lyricsInput) {
        lyricsInput.value = "";
    }

    localStorage.removeItem("studiomusic_lyrics");

    updateLyricsCounter();
}


/* ============================================================
   PROMPT RÁPIDO
   ============================================================ */

function usePrompt(text) {
    const input = document.getElementById("prompt");

    if (!input) {
        return;
    }

    input.value = text;

    updatePromptCounter();
    input.focus();
}


/* ============================================================
   UTILITÁRIOS
   ============================================================ */

function escapeHtml(value) {
    if (value === null || value === undefined) {
        return "";
    }

    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}


function escapeAttribute(value) {
    return escapeHtml(value);
}


function sanitizeFilename(filename) {
    return String(filename || "")
        .replace(/[<>:"/\\|?*]/g, "")
        .replace(/\s+/g, " ")
        .trim()
        .substring(0, 120);
}


function formatDate(dateValue) {
    if (!dateValue) {
        return "";
    }

    const date = new Date(dateValue);

    if (Number.isNaN(date.getTime())) {
        return "";
    }

    return date.toLocaleDateString("pt-PT", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric"
    });
}
/* ============================================================
   STUDIO MUSIC.AI
   HISTÓRICO SQLITE + GOSTOS + SEGUIR AUTORES
   ============================================================ */

let communityInteractionState = {
    likes: new Set(),
    following: new Set(),
    userId: null
};


/* ============================================================
   PEDIDOS AUTENTICADOS
   ============================================================ */

async function communityFetchAuthenticated(path, method = "GET") {
    const token = localStorage.getItem("access_token");

    if (!token) {
        throw new Error("Inicia sessão para utilizar esta funcionalidade.");
    }

    const response = await fetch(`${API_BASE_URL}${path}`, {
        method,
        cache: "no-store",
        headers: {
            Authorization: `Bearer ${token}`,
            Accept: "application/json"
        }
    });

    const data = response.status === 204
        ? {}
        : await parseResponse(response);

    if (!response.ok || data?.success === false) {
        throw new Error(
            getErrorMessage(data, `Erro HTTP ${response.status}`)
        );
    }

    return data;
}


/* ============================================================
   ESTADO DOS GOSTOS E SEGUIDORES
   ============================================================ */

async function refreshCommunityInteractionState() {
    try {
        const state = await communityFetchAuthenticated(
            "/api/community/me/state"
        );

        communityInteractionState = {
            likes: new Set(
                (state.likes || []).map(Number)
            ),
            following: new Set(
                (state.following || []).map(Number)
            ),
            userId: Number(state.user_id)
        };

    } catch (error) {
        console.warn(
            "Não foi possível carregar gostos e seguidores:",
            error
        );

        communityInteractionState = {
            likes: new Set(),
            following: new Set(),
            userId: null
        };
    }
}


/* ============================================================
   CARREGAR COMUNIDADE COM ESTADO DO UTILIZADOR
   ============================================================ */

const originalLoadCommunitySongs = loadCommunitySongs;

loadCommunitySongs = async function () {
    await refreshCommunityInteractionState();

    return originalLoadCommunitySongs();
};

window.loadCommunitySongs = loadCommunitySongs;


/* ============================================================
   COMUNIDADE — APRESENTAR MÚSICAS
   ============================================================ */

renderCommunitySongs = function () {
    const container = document.getElementById(
        "communitySongsList"
    );

    if (!container) {
        return;
    }

    const query = communitySearch?.value.trim().toLowerCase() || "";

    const filteredSongs = communitySongs.filter(song => {
        const searchable = [
            song.title,
            song.name,
            song.owner_name,
            song.artist_name,
            song.user_name,
            song.username,
            song.prompt
        ].join(" ").toLowerCase();

        return searchable.includes(query);
    });

    if (filteredSongs.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">library_music</span>

                <h3>
                    ${
                        query
                            ? "Nenhum resultado encontrado"
                            : "Nenhuma música publicada"
                    }
                </h3>

                <p>
                    ${
                        query
                            ? "Tenta pesquisar por outro título ou artista."
                            : "As músicas públicas aparecerão aqui."
                    }
                </p>
            </div>
        `;

        return;
    }

    container.innerHTML = "";

    filteredSongs.forEach(song => {
        const songId = Number(
            song.id ?? song.song_id
        );

        const authorId = Number(
            song.user_id ??
            song.owner_id ??
            song.author_id
        );

        const validSongId =
            Number.isSafeInteger(songId) &&
            songId > 0;

        const validAuthorId =
            Number.isSafeInteger(authorId) &&
            authorId > 0;

        const isOwnSong =
            validAuthorId &&
            authorId === communityInteractionState.userId;

        const liked = communityInteractionState.likes.has(
            songId
        );

        const following = communityInteractionState.following.has(
            authorId
        );

        const title = String(
            song.title ||
            song.name ||
            "Música sem título"
        );

        const artist = String(
            song.owner_name ||
            song.artist_name ||
            song.user_name ||
            song.username ||
            "Artista"
        );

        const audioUrl = resolveAudioUrl(
            song.audio_url ||
            song.audioUrl ||
            song.url ||
            song.file_url ||
            song.fileUrl ||
            ""
        );

        const coverUrl = resolveAudioUrl(
            song.cover_url ||
            song.coverUrl ||
            ""
        );

        const card = document.createElement("div");

        card.className = "song-card community-song-card";

        card.innerHTML = `
            <div class="song-cover">
                ${
                    coverUrl
                        ? `
                            <img
                                src="${escapeAttribute(coverUrl)}"
                                alt="Capa de ${escapeAttribute(title)}"
                                loading="lazy"
                                onerror="this.style.display='none'"
                            >
                        `
                        : `
                            <span class="material-icons">
                                music_note
                            </span>
                        `
                }
            </div>

            <div class="song-info">
                <h3 class="song-title">
                    ${escapeHtml(title)}
                </h3>

                <p class="song-artist">
                    <span class="material-icons">person</span>
                    ${escapeHtml(artist)}
                </p>

                <div class="song-actions">

                    <button
                        type="button"
                        class="icon-button community-play-btn"
                        title="Reproduzir música"
                        ${!audioUrl ? "disabled" : ""}
                    >
                        <span class="material-icons">
                            play_arrow
                        </span>
                    </button>

                    <button
                        type="button"
                        class="icon-button community-download-btn"
                        title="Descarregar música"
                        ${!audioUrl ? "disabled" : ""}
                    >
                        <span class="material-icons">
                            download
                        </span>
                    </button>

                    ${
                        validSongId
                            ? `
                                <button
                                    type="button"
                                    class="icon-button community-like-btn ${liked ? "is-liked" : ""}"
                                    title="${liked ? "Retirar gosto" : "Gostar"}"
                                    aria-pressed="${liked}"
                                >
                                    <span class="material-icons">
                                        ${
                                            liked
                                                ? "favorite"
                                                : "favorite_border"
                                        }
                                    </span>

                                    <span class="like-count">
                                        ${Number(song.likes_count) || 0}
                                    </span>
                                </button>
                            `
                            : ""
                    }

                    ${
                        validAuthorId && !isOwnSong
                            ? `
                                <button
                                    type="button"
                                    class="community-follow-btn"
                                    aria-pressed="${following}"
                                >
                                    <span class="material-icons">
                                        ${
                                            following
                                                ? "person_remove"
                                                : "person_add"
                                        }
                                    </span>

                                    <span class="follow-label">
                                        ${
                                            following
                                                ? "Deixar de seguir"
                                                : "Seguir"
                                        }
                                    </span>
                                </button>
                            `
                            : ""
                    }

                </div>
            </div>
        `;

        /* REPRODUZIR */

        const playButton = card.querySelector(
            ".community-play-btn"
        );

        if (playButton && audioUrl) {
            playButton.addEventListener("click", () => {
                playSong(
                    encodeURIComponent(audioUrl),
                    encodeURIComponent(title),
                    encodeURIComponent(coverUrl),
                    validSongId ? songId : null
                );
            });
        }

        /* DESCARREGAR */

        const downloadButton = card.querySelector(
            ".community-download-btn"
        );

        if (downloadButton && audioUrl) {
            downloadButton.addEventListener("click", () => {
                downloadAudio(audioUrl, title);
            });
        }

        /* GOSTAR / RETIRAR GOSTO */

        const likeButton = card.querySelector(
            ".community-like-btn"
        );

        if (likeButton) {
            likeButton.addEventListener("click", async () => {
                likeButton.disabled = true;

                try {
                    const alreadyLiked =
                        communityInteractionState.likes.has(songId);

                    const result = await communityFetchAuthenticated(
                        `/api/community/${songId}/like`,
                        alreadyLiked ? "DELETE" : "POST"
                    );

                    if (result.liked) {
                        communityInteractionState.likes.add(songId);
                    } else {
                        communityInteractionState.likes.delete(songId);
                    }

                    song.likes_count = result.likes_count;

                    renderCommunitySongs();

                } catch (error) {
                    console.error("Erro ao gostar:", error);

                    showToast(
                        error.message || "Não foi possível actualizar o gosto.",
                        "error"
                    );

                } finally {
                    likeButton.disabled = false;
                }
            });
        }

        /* SEGUIR / DEIXAR DE SEGUIR */

        const followButton = card.querySelector(
            ".community-follow-btn"
        );

        if (followButton) {
            followButton.addEventListener("click", async () => {
                followButton.disabled = true;

                try {
                    const alreadyFollowing =
                        communityInteractionState.following.has(authorId);

                    const result = await communityFetchAuthenticated(
                        `/api/community/users/${authorId}/follow`,
                        alreadyFollowing ? "DELETE" : "POST"
                    );

                    if (result.following) {
                        communityInteractionState.following.add(authorId);
                    } else {
                        communityInteractionState.following.delete(authorId);
                    }

                    renderCommunitySongs();

                } catch (error) {
                    console.error("Erro ao seguir autor:", error);

                    showToast(
                        error.message || "Não foi possível actualizar a relação.",
                        "error"
                    );

                } finally {
                    followButton.disabled = false;
                }
            });
        }

        container.appendChild(card);
    });
};

window.renderCommunitySongs = renderCommunitySongs;


/* ============================================================
   HISTÓRICO PERMANENTE — SQLITE
   ============================================================ */

loadHistory = async function () {
    if (!historyList) {
        return;
    }

    historyList.innerHTML = `
        <div class="empty-state">
            <span class="material-icons">hourglass_empty</span>
            <p>A carregar histórico...</p>
        </div>
    `;

    try {
        const data = await communityFetchAuthenticated(
            "/api/music/history/list"
        );

        const history = Array.isArray(data)
            ? data
            : (
                data.history ||
                data.songs ||
                data.data ||
                []
            );

        if (history.length === 0) {
            historyList.innerHTML = `
                <div class="empty-state">
                    <span class="material-icons">history</span>
                    <h3>Histórico vazio</h3>
                    <p>
                        As músicas reproduzidas aparecerão aqui.
                    </p>
                </div>
            `;

            return;
        }

        historyList.innerHTML = history.map(item => {
            const id = Number(
                item.id ?? item.song_id
            );

            const validId =
                Number.isSafeInteger(id) &&
                id > 0;

            const title = String(
                item.title ||
                item.name ||
                "Música sem título"
            );

            const url = resolveAudioUrl(
                item.audio_url ||
                item.audioUrl ||
                item.url ||
                ""
            );

            const cover = resolveAudioUrl(
                item.cover_url ||
                item.coverUrl ||
                ""
            );

            const playedAt =
                item.played_at ||
                item.playedAt ||
                item.created_at;

            return `
                <div class="song-card">

                    <div class="song-card-icon">
                        <span class="material-icons">
                            history
                        </span>
                    </div>

                    <div class="song-card-info">
                        <h3>${escapeHtml(title)}</h3>

                        <small>
                            ${formatDate(playedAt)}
                        </small>
                    </div>

                    <div class="song-card-actions">
                        ${
                            url
                                ? `
                                    <button
                                        type="button"
                                        class="icon-button"
                                        title="Reproduzir"
                                        onclick="playSong(
                                            '${encodeURIComponent(url)}',
                                            '${encodeURIComponent(title)}',
                                            '${encodeURIComponent(cover)}',
                                            ${validId ? id : "null"}
                                        )"
                                    >
                                        <span class="material-icons">
                                            play_arrow
                                        </span>
                                    </button>
                                `
                                : ""
                        }
                    </div>

                </div>
            `;
        }).join("");

    } catch (error) {
        console.error(
            "Erro ao carregar histórico SQLite:",
            error
        );

        historyList.innerHTML = `
            <div class="empty-state">
                <span class="material-icons">
                    error_outline
                </span>

                <h3>Erro ao carregar histórico</h3>

                <p>
                    ${escapeHtml(error.message)}
                </p>
            </div>
        `;
    }
};

/* ============================================================
   PESQUISA DA COMUNIDADE
   StudioMusic.AI
   ============================================================ */

async  function iniciarPesquisaComunidade() {
        const campoPesquisa = document.getElementById("communitySearch");

        if (!campoPesquisa) {
            console.warn(
                "Pesquisa da comunidade: campo #communitySearch não encontrado."
            );
            return;
        }

        // Evitar registar o mesmo evento várias vezes.
        if (campoPesquisa.dataset.searchInitialized === "true") {
            return;
        }

        campoPesquisa.dataset.searchInitialized = "true";

        // Pesquisar enquanto o utilizador escreve.
        campoPesquisa.addEventListener("input", function () {
            if (typeof window.renderCommunitySongs === "function") {
                window.renderCommunitySongs();
            } else {
                console.error(
                    "A função renderCommunitySongs() não está disponível."
                );
            }
        });

        // Limpar a pesquisa com a tecla Escape.
        campoPesquisa.addEventListener("keydown", function (event) {
            if (event.key === "Escape") {
                campoPesquisa.value = "";

                if (typeof window.renderCommunitySongs === "function") {
                    window.renderCommunitySongs();
                }
            }
        });

        console.log("Pesquisa da comunidade activada.");
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            iniciarPesquisaComunidade
        );
    } else {
        iniciarPesquisaComunidade();
    };
/* ============================================================
   EXPORTAR FUNÇÕES PARA O HTML
   ============================================================ */

window.toggleSidebar = toggleSidebar;
window.closeSidebar = closeSidebar;
window.showPage = showPage;
window.generateMusic = generateMusic;
window.playSong = playSong;
window.deleteSong = deleteSong;
window.toggleFavorite = toggleFavorite;
window.loadFavorites = loadFavorites;
window.loadHistory = loadHistory;
window.loadSongs = loadSongs;
window.usePrompt = usePrompt;
window.showToast = showToast;
window.checkAPI = checkAPI;
window.logout = logout;

window.toggleSongPublication = toggleSongPublication;
window.loadCommunitySongs = loadCommunitySongs;
window.renderCommunitySongs = renderCommunitySongs;

window.initializeVoiceUpload = initializeVoiceUpload;
window.getLyrics = getLyrics;
window.resetLyrics = resetLyrics;
window.downloadAudio = downloadAudio;



/* ============================================================
   PAGAMENTOS P2P — ADITIVO; NÃO ALTERA O CHECKOUT PADDLE/ BITPAY
   ============================================================ */
let p2pMethods = [];
let p2pPlans = [];

function p2pToken() {
    return localStorage.getItem("access_token") || "";
}
function p2pAuthHeaders(extra = {}) {
    const token = p2pToken();
    return Object.assign({}, extra, token ? {Authorization: `Bearer ${token}`} : {});
}
function p2pEscape(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
    }[char]));
}
function p2pMethodLabel(method) {
    return ({
        bank_transfer:"Transferência bancária",
        unifi_transfer:"Transferência internacional UniFi",
        multicaixa_express:"Multicaixa Express",
        usdc:"USDC",
        card:"Cartão / Paddle"
    })[method] || method || "—";
}
async function loadP2PPaymentPage() {
    const token = p2pToken();
    if (!token) { window.location.href = "login.html"; return; }
    const status = document.getElementById("p2pStatus");
    try {
        const [plansResponse, methodsResponse] = await Promise.all([
            fetch(`${API_BASE_URL}/api/plans`, {headers:p2pAuthHeaders()}),
            fetch(`${API_BASE_URL}/api/payments/p2p/options`, {headers:p2pAuthHeaders()})
        ]);
        if (!plansResponse.ok || !methodsResponse.ok) throw new Error("Não foi possível carregar planos ou métodos.");
        const plansData = await plansResponse.json();
        const methodsData = await methodsResponse.json();
        p2pPlans = plansData.plans || [];
        p2pMethods = methodsData.methods || [];
        const planSelect = document.getElementById("p2pPlan");
        const methodSelect = document.getElementById("p2pMethod");
        if (planSelect) planSelect.innerHTML = '<option value="">Seleccione um plano</option>' + p2pPlans.filter(p=>p.code!=="free" && Number(p.price)>0).map(p=>`<option value="${p.id}">${p2pEscape(p.name)} — ${p2pEscape(p.price)} ${p2pEscape(p.currency||"AOA")}</option>`).join("");
        if (methodSelect) methodSelect.innerHTML = '<option value="">Seleccione um método</option>' + p2pMethods.map(m=>`<option value="${p2pEscape(m.id)}">${p2pEscape(m.label)}</option>`).join("");
        renderP2PMethodDetails();
        await loadP2PMyPayments();
        // Tenta carregar a lista administrativa; só administradores recebem 200.
        await loadP2PAdminPayments();
        if (status) status.textContent = p2pMethods.length ? "" : "Os métodos P2P ainda não foram configurados pelo administrador.";
    } catch (error) {
        if (status) status.textContent = error.message || "Erro ao carregar pagamentos.";
    }
}
function renderP2PMethodDetails() {
    const id = document.getElementById("p2pMethod")?.value;
    const method = p2pMethods.find(m=>m.id===id);
    const details = document.getElementById("p2pMethodDetails");
    const crypto = document.getElementById("p2pUsdcDetails");
    if (details) {
        details.classList.toggle("hidden", !method || id==="usdc");
        details.textContent = method && id!=="usdc" ? `${method.label}\n${method.details || ""}\nMoeda de referência: ${method.currency || ""}` : "";
    }
    if (crypto) {
        crypto.classList.toggle("hidden", !method || id!=="usdc");
        crypto.textContent = method && id==="usdc" ? `Rede: ${method.network}\nCarteira: ${method.wallet_address}\nTaxa configurada: ${method.aoa_per_usdc} AOA por USDC. Verifique a rede e o montante antes de enviar.` : "";
    }
}
async function createP2PPayment() {
    const planId = Number(document.getElementById("p2pPlan")?.value);
    const method = document.getElementById("p2pMethod")?.value;
    const status = document.getElementById("p2pStatus");
    const button = document.getElementById("p2pCreate");
    if (!planId || !method) { if(status)status.textContent="Seleccione um plano e um método."; return; }
    button.disabled=true;
    if(status)status.textContent="A criar pedido...";
    try {
        const response=await fetch(`${API_BASE_URL}/api/payments`,{
            method:"POST",headers:p2pAuthHeaders({"Content-Type":"application/json"}),
            body:JSON.stringify({plan_id:planId,payment_method:method,transaction_reference:document.getElementById("p2pReference")?.value.trim()||null})
        });
        const data=await response.json();
        if(!response.ok)throw new Error(data.detail||"Não foi possível criar o pedido.");
        let message=`Pedido #${data.payment_id} criado. Estado: pendente.\nValor: ${data.amount} ${data.currency}.`;
        if(data.crypto_amount)message+=`\nEnviar ${data.crypto_amount} USDC na rede ${data.network} para ${data.wallet_address}.`;
        if(data.transfer_amount_usd)message+=`\nTransferir ${data.transfer_amount_usd} USD (taxa configurada: ${data.aoa_per_usd} AOA/USD).`;
        message+="\nEnvie o pagamento e submeta o comprovativo abaixo. A ativação só ocorre após verificação.";
        if(status)status.textContent=message;
        await loadP2PMyPayments();
    } catch(error) { if(status)status.textContent=error.message||"Erro ao criar pedido."; }
    finally { button.disabled=false; }
}
async function loadP2PMyPayments() {
    const host=document.getElementById("p2pMyPayments"); if(!host)return;
    try {
        const response=await fetch(`${API_BASE_URL}/api/payments/me`,{headers:p2pAuthHeaders()});
        const data=await response.json();if(!response.ok)throw new Error(data.detail||"Falha ao consultar pagamentos.");
        const rows=data.payments||[];
        if(!rows.length){host.textContent="Ainda não existem pedidos de pagamento.";return;}
        host.innerHTML='<table class="pay-table"><thead><tr><th>Pedido</th><th>Plano</th><th>Método</th><th>Valor</th><th>Estado</th><th>Comprovativo</th></tr></thead><tbody>'+rows.map(p=>{
            const canProof=p.status==="pending" && ["bank_transfer","unifi_transfer","multicaixa_express","usdc"].includes(p.payment_method) && !(p.proof_file && p.payment_proof_hash);
            const paymentStatus=p.status==="pending" && p.proof_file?"A aguardar verificação":p.status;
            return `<tr><td>#${p.id}</td><td>${p2pEscape(p.plan_name||p.plan_code)}</td><td>${p2pEscape(p2pMethodLabel(p.payment_method))}</td><td>${p2pEscape(p.amount)} ${p2pEscape(p.currency||"AOA")}</td><td>${p2pEscape(paymentStatus)}</td><td>${canProof?`<input class="pay-proof-input" type="file" accept=".jpg,.jpeg,.png,.pdf" id="p2p-proof-${p.id}"><button class="secondary-button" onclick="uploadP2PProof(${p.id})">Enviar</button>`:p.proof_file?"Enviado — a aguardar verificação":"—"}</td></tr>`;
        }).join("")+"</tbody></table>";
    } catch(error){host.textContent=error.message||"Erro ao carregar histórico.";}
}
async function uploadP2PProof(paymentId) {
    const input=document.getElementById(`p2p-proof-${paymentId}`);const file=input?.files?.[0];
    if(!file){alert("Seleccione o comprovativo.");return;}
    const form=new FormData();form.append("file",file);
    try{
        const response=await fetch(`${API_BASE_URL}/api/payments/${paymentId}/proof`,{method:"POST",headers:p2pAuthHeaders(),body:form});
        const data=await response.json();if(!response.ok)throw new Error(data.detail||"Falha ao enviar comprovativo.");
        alert(data.verification_message||data.message||"Comprovativo enviado. Aguarda a verificação do recebimento.");await loadP2PMyPayments();
    }catch(error){alert(error.message||"Erro ao enviar comprovativo.");}
}
async function loadP2PAdminPayments() {
    const host=document.getElementById("p2pAdminPayments");if(!host)return;
    try{
        const response=await fetch(`${API_BASE_URL}/api/admin/payments?status=pending`,{headers:p2pAuthHeaders()});
        const data=await response.json();if(!response.ok)throw new Error(data.detail||"Não foi possível carregar pagamentos administrativos.");
        const rows=(data.payments||[]).filter(p=>["bank_transfer","unifi_transfer","multicaixa_express","usdc"].includes(p.payment_method));
        document.getElementById("p2pAdminPanel")?.classList.remove("hidden");
        if(!rows.length){host.textContent="Não há pagamentos P2P pendentes.";return;}
        host.innerHTML='<table class="pay-table"><thead><tr><th>Utilizador</th><th>Plano</th><th>Método</th><th>Valor</th><th>Referência</th><th>Comprovativo / auditoria</th><th>Acção</th></tr></thead><tbody>'+rows.map(p=>`<tr><td>${p2pEscape(p.user_name)}<br><small>${p2pEscape(p.user_email)}</small></td><td>${p2pEscape(p.plan_name)}</td><td>${p2pEscape(p2pMethodLabel(p.payment_method))}</td><td>${p2pEscape(p.amount)} ${p2pEscape(p.currency||"AOA")}</td><td>${p2pEscape(p.transaction_reference||"—")}</td><td>${p.proof_file?`<button class="secondary-button" onclick="downloadP2PProof(${p.id})">Ver comprovativo</button><br><small>Hash: ${p2pEscape(String(p.payment_proof_hash||"sem hash").slice(0,14))}…</small>`:"Não enviado"}</td><td>${p.proof_file&&p.payment_proof_hash?`<button class="primary-button" onclick="reviewP2PPayment(${p.id},'confirmed')">Confirmar</button>`:"A aguardar comprovativo"}<button class="secondary-button" onclick="reviewP2PPayment(${p.id},'rejected')">Rejeitar</button></td></tr>`).join("")+"</tbody></table>";
    }catch(error){host.textContent=error.message||"Erro no painel administrativo.";}
}
async function reviewP2PPayment(paymentId,status) {
    const note=prompt(status==="confirmed"?"Nota obrigatória: confirma que verificaste a entrada do valor no extracto/conta de recebimento:":"Motivo da rejeição (opcional):")||"";
    if(status==="confirmed" && note.trim().length<8){alert("Para confirmar, escreve uma nota de auditoria com pelo menos 8 caracteres e verifica o recebimento real.");return;}
    try{
        const response=await fetch(`${API_BASE_URL}/api/admin/payments/${paymentId}/review`,{method:"PATCH",headers:p2pAuthHeaders({"Content-Type":"application/json"}),body:JSON.stringify({status,admin_note:note})});
        const data=await response.json();if(!response.ok)throw new Error(data.detail||"Falha ao analisar pagamento.");
        alert(data.message||"Pagamento actualizado.");await loadP2PAdminPayments();await loadP2PMyPayments();
    }catch(error){alert(error.message||"Erro ao analisar pagamento.");}
}
async function downloadP2PProof(paymentId) {
    try{
        const response=await fetch(`${API_BASE_URL}/api/admin/payments/${paymentId}/proof`,{headers:p2pAuthHeaders()});
        if(!response.ok){const d=await response.json().catch(()=>({}));throw new Error(d.detail||"Não foi possível abrir o comprovativo.");}
        const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download=`comprovativo-${paymentId}`;document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);
    }catch(error){alert(error.message||"Erro ao descarregar comprovativo.");}
}


/* ============================================================
   PLAYER GLOBAL — CONTROLOS E PLAYLIST
   ============================================================ */
let globalPlaybackQueue = [];
let globalQueueIndex = -1;
let globalRepeatMode = "off";
let globalShuffle = false;

function getCurrentArtistName() {
    try {
        const user = JSON.parse(localStorage.getItem("user") || "{}");
        return user.artist_name || user.artist || user.username || user.name || "Artista StudioMusic";
    } catch { return "Artista StudioMusic"; }
}

function getPlayableSongUrl(song) {
    const raw = song?.audio_url || song?.audioUrl || song?.url || song?.file_url || song?.fileUrl || "";
    return raw ? resolveAudioUrl(raw) : "";
}

function formatPlayerTime(value) {
    if (!Number.isFinite(value) || value < 0) return "0:00";
    const seconds = Math.floor(value);
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function initializeGlobalPlayer() {
    const $ = id => document.getElementById(id);
    const required = ["globalMusicPlayer","globalPlayBtn","globalPrevBtn","globalNextBtn","globalSeek"];
    if (!required.every(id => $(id))) return;

    $("globalPlayBtn").addEventListener("click", () => {
        if (!audioPlayer?.src) return;
        if (audioPlayer.paused) audioPlayer.play().catch(() => showToast("Não foi possível iniciar a reprodução.", "error"));
        else audioPlayer.pause();
    });
    $("globalPrevBtn").addEventListener("click", () => playGlobalQueue(-1));
    $("globalNextBtn").addEventListener("click", () => playGlobalQueue(1));
    $("globalBackBtn").addEventListener("click", () => { if (audioPlayer) audioPlayer.currentTime = Math.max(0, audioPlayer.currentTime - 10); });
    $("globalForwardBtn").addEventListener("click", () => { if (audioPlayer && Number.isFinite(audioPlayer.duration)) audioPlayer.currentTime = Math.min(audioPlayer.duration, audioPlayer.currentTime + 10); });
    $("globalRepeatBtn").addEventListener("click", () => {
        globalRepeatMode = globalRepeatMode === "off" ? "all" : globalRepeatMode === "all" ? "one" : "off";
        updateGlobalRepeatButton();
    });
    $("globalShuffleBtn").addEventListener("click", () => {
        globalShuffle = !globalShuffle;
        $("globalShuffleBtn").classList.toggle("active", globalShuffle);
        showToast(globalShuffle ? "Reprodução aleatória activada." : "Reprodução aleatória desactivada.");
    });
    $("globalQueueBtn").addEventListener("click", () => {
        $("globalQueuePanel").classList.toggle("hidden");
        renderGlobalQueue();
    });
    $("globalQueueClose").addEventListener("click", () => $("globalQueuePanel").classList.add("hidden"));
    $("globalVolume").addEventListener("input", event => { if (audioPlayer) audioPlayer.volume = Number(event.target.value); });
    $("globalSeek").addEventListener("input", event => {
        if (audioPlayer && Number.isFinite(audioPlayer.duration)) audioPlayer.currentTime = audioPlayer.duration * Number(event.target.value) / 1000;
    });
    $("globalDownloadBtn").addEventListener("click", () => handleDownload());

    if (audioPlayer) {
        audioPlayer.addEventListener("play", updateGlobalPlayerUI);
        audioPlayer.addEventListener("pause", updateGlobalPlayerUI);
        audioPlayer.addEventListener("timeupdate", updateGlobalTimeline);
        audioPlayer.addEventListener("loadedmetadata", updateGlobalTimeline);
        audioPlayer.addEventListener("ended", handleGlobalTrackEnded);
    }
    updateGlobalRepeatButton();
}

function updateGlobalPlayerUI() {
    const dock = document.getElementById("globalMusicPlayer");
    if (!dock || !activePlayback) return;
    dock.classList.remove("hidden");
    document.getElementById("globalPlayerTitle").textContent = activePlayback.title || "Música StudioMusic.AI";
    document.getElementById("globalPlayerArtist").textContent = getCurrentArtistName();
    const cover = document.getElementById("globalPlayerCover");
    if (cover) {
        cover.innerHTML = activePlayback.coverUrl
            ? '<img src="' + escapeAttribute(resolveAudioUrl(activePlayback.coverUrl)) + '" alt="">'
            : '<span class="material-icons">music_note</span>';
    }
    const play = document.getElementById("globalPlayBtn");
    if (play) {
        play.innerHTML = '<span class="material-icons">' + (audioPlayer && !audioPlayer.paused ? "pause" : "play_arrow") + '</span>';
        play.title = audioPlayer && !audioPlayer.paused ? "Pausar" : "Reproduzir";
    }
    updateGlobalTimeline();
    renderGlobalQueue();
}

function updateGlobalTimeline() {
    if (!audioPlayer) return;
    const current = document.getElementById("globalCurrentTime");
    const duration = document.getElementById("globalDuration");
    const seek = document.getElementById("globalSeek");
    if (current) current.textContent = formatPlayerTime(audioPlayer.currentTime);
    if (duration) duration.textContent = formatPlayerTime(audioPlayer.duration);
    if (seek) seek.value = Number.isFinite(audioPlayer.duration) && audioPlayer.duration > 0
        ? String(Math.round(audioPlayer.currentTime / audioPlayer.duration * 1000)) : "0";
}

function updateGlobalRepeatButton() {
    const button = document.getElementById("globalRepeatBtn");
    if (!button) return;
    const icon = globalRepeatMode === "one" ? "repeat_one" : "repeat";
    button.innerHTML = '<span class="material-icons">' + icon + '</span>';
    button.classList.toggle("active", globalRepeatMode !== "off");
    button.title = globalRepeatMode === "off" ? "Repetição desligada" : globalRepeatMode === "all" ? "Repetir todas" : "Repetir música actual";
}

function renderGlobalQueue() {
    const list = document.getElementById("globalQueueList");
    if (!list) return;
    if (!globalPlaybackQueue.length) {
        list.innerHTML = '<p class="global-queue-empty">A playlist está vazia.</p>';
        return;
    }
    list.innerHTML = globalPlaybackQueue.map((song, index) => {
        const title = song.title || song.name || "Minha música";
        const artist = song.artist || getCurrentArtistName();
        return '<button type="button" class="global-queue-track ' + (index === globalQueueIndex ? "current" : "") + '" data-queue-index="' + index + '">' +
            '<span class="material-icons">music_note</span><span><strong>' + escapeHtml(title) + '</strong><small>' + escapeHtml(artist) + '</small></span>' +
            (index === globalQueueIndex ? '<span class="material-icons">graphic_eq</span>' : '') + '</button>';
    }).join("");
    list.querySelectorAll("[data-queue-index]").forEach(button => {
        button.addEventListener("click", () => playGlobalQueue(Number(button.dataset.queueIndex), true));
    });
}

function playGlobalQueue(direction, exact = false) {
    if (!globalPlaybackQueue.length) return;
    let nextIndex;
    if (exact) nextIndex = direction;
    else if (globalShuffle && globalPlaybackQueue.length > 1) {
        do { nextIndex = Math.floor(Math.random() * globalPlaybackQueue.length); }
        while (nextIndex === globalQueueIndex);
    } else nextIndex = (globalQueueIndex + direction + globalPlaybackQueue.length) % globalPlaybackQueue.length;

    globalQueueIndex = nextIndex;
    const song = globalPlaybackQueue[nextIndex];
    const url = getPlayableSongUrl(song);
    if (!url) return;
    const title = song.title || song.name || "Minha música StudioMusic.AI";
    const coverUrl = song.cover_url || song.coverUrl || "";
    const songId = Number(song.id ?? song.song_id) || null;
    activePlayback = { songId, title, url, coverUrl };
    showPlayer(title, url, song.duration || "");
    if (audioPlayer) audioPlayer.play().catch(() => showToast("Toque em reproduzir para iniciar a música.", "info"));
    updateGlobalPlayerUI();
}

function handleGlobalTrackEnded() {
    if (globalRepeatMode === "one") {
        if (audioPlayer) { audioPlayer.currentTime = 0; audioPlayer.play().catch(() => {}); }
        return;
    }
    if (!globalPlaybackQueue.length) return;
    if (globalQueueIndex < globalPlaybackQueue.length - 1 || globalRepeatMode === "all" || globalShuffle) {
        playGlobalQueue(globalShuffle ? 1 : 1);
    } else {
        updateGlobalPlayerUI();
    }
}
