// ============================================================
// StudioMusic.AI - LOGIN.JS
// Login único para utilizadores e administradores
// ============================================================

"use strict";

// ============================================================
// CONFIGURAÇÃO
// ============================================================

const API_BASE_URL = "https://studiomusic.onrender.com";

const LOGIN_ENDPOINT = `${API_BASE_URL}/auth/login`;
const PROFILE_ENDPOINT = `${API_BASE_URL}/auth/me`;

const USER_PAGE = "studio.html";
const ADMIN_PAGE = "admin.html";

// Destino permitido para o fluxo de publicação da Africa Music.
// Não aceitar URLs externas vindas do parâmetro next.
const requestedNext = new URLSearchParams(window.location.search).get("next");
const allowedNext = new Set(["artist-dashboard.html", "studio-generator", "planos.html", "studio.html"]);
const safeNext = allowedNext.has(requestedNext) ? requestedNext : null;

// Preservar o percurso de origem ao oferecer criação de conta.
const registerLink = document.querySelector(".register-link a");
if (registerLink && safeNext) {
    registerLink.href = "register.html?next=" + encodeURIComponent(safeNext);
}


// ============================================================
// ELEMENTOS
// ============================================================

const loginForm = document.getElementById("loginForm");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const rememberMe = document.getElementById("rememberMe");
const loginButton = document.getElementById("loginButton");
const togglePasswordButton = document.getElementById("togglePassword");
const googleLoginButton = document.getElementById("googleLoginButton");
const loginMessage = document.getElementById("loginMessage");


// ============================================================
// MENSAGENS
// ============================================================

function showMessage(message, type = "error") {

    if (!loginMessage) return;

    loginMessage.textContent = message;
    loginMessage.className = `message show ${type}`;
}


function hideMessage() {

    if (!loginMessage) return;

    loginMessage.textContent = "";
    loginMessage.className = "message";
}

async function startGoogleAccountLink(button) {
    const email = emailInput?.value.trim();
    const password = passwordInput?.value;
    if (!email || !password) {
        showMessage("Introduz o email da conta StudioMusic.AI e a palavra-passe actual antes de associar o Google.");
        emailInput?.focus();
        return;
    }

    button.disabled = true;
    button.textContent = "A preparar associação...";
    try {
        const response = await fetch(`${API_BASE_URL}/auth/google/link/start`, {
            method: "POST",
            credentials: "include",
            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json"
            },
            body: JSON.stringify({ email, password })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.authorization_url) {
            throw new Error(data.detail || "Não foi possível iniciar a associação Google.");
        }
        window.location.assign(data.authorization_url);
    } catch (error) {
        showMessage(error.message || "Falha ao iniciar a associação Google.");
        button.disabled = false;
        button.textContent = "Associar esta conta Google";
    }
}

function showGoogleLinkAction() {
    if (!loginMessage) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "google-button";
    button.style.marginTop = "12px";
    button.textContent = "Associar esta conta Google";
    button.addEventListener("click", () => startGoogleAccountLink(button));
    loginMessage.appendChild(document.createElement("br"));
    loginMessage.appendChild(button);
}


// ============================================================
// MOSTRAR / OCULTAR PASSWORD
// ============================================================

if (togglePasswordButton && passwordInput) {

    togglePasswordButton.addEventListener("click", () => {

        const isPassword =
            passwordInput.type === "password";

        passwordInput.type =
            isPassword ? "text" : "password";

        const icon =
            togglePasswordButton.querySelector(".material-icons");

        if (icon) {

            icon.textContent =
                isPassword
                    ? "visibility_off"
                    : "visibility";
        }

    });
}


// ============================================================
// BOTÃO LOADING
// ============================================================

function setLoading(isLoading) {

    if (!loginButton) return;

    loginButton.disabled = isLoading;

    const buttonText =
        loginButton.querySelector(".button-text");

    const buttonIcon =
        loginButton.querySelector(".button-icon");

    if (isLoading) {

        if (buttonText) {
            buttonText.textContent = "A iniciar sessão...";
        }

        if (buttonIcon) {
            buttonIcon.textContent = "hourglass_empty";
        }

    } else {

        if (buttonText) {
            buttonText.textContent = "Iniciar sessão";
        }

        if (buttonIcon) {
            buttonIcon.textContent = "arrow_forward";
        }

    }
}


// ============================================================
// VALIDAR FORMULÁRIO
// ============================================================

function validateForm() {

    if (!emailInput || !passwordInput) {
        showMessage("Formulário de login incompleto.");
        return false;
    }

    const email = emailInput.value.trim();
    const password = passwordInput.value;

    if (!email) {

        showMessage("Introduz o teu endereço de e-mail.");
        emailInput.focus();

        return false;
    }

    if (!emailInput.validity.valid) {

        showMessage("Introduz um endereço de e-mail válido.");
        emailInput.focus();

        return false;
    }

    if (!password) {

        showMessage("Introduz a tua palavra-passe.");
        passwordInput.focus();

        return false;
    }

    return true;
}


// ============================================================
// LIMPAR SESSÃO ANTIGA
// ============================================================

function clearSession() {

    localStorage.removeItem("access_token");
    localStorage.removeItem("token");
    localStorage.removeItem("user");

    sessionStorage.removeItem("access_token");
    sessionStorage.removeItem("token");
    sessionStorage.removeItem("user");
}


// ============================================================
// GUARDAR SESSÃO
// ============================================================

function saveSession(token, user) {

    if (!token) {
        throw new Error("Token de autenticação não recebido.");
    }

    clearSession();

    // Mantemos localStorage para compatibilidade
    // com o app.js e as outras páginas existentes.

    localStorage.setItem("access_token", token);
    localStorage.setItem("token", token);

    if (user) {

        localStorage.setItem(
            "user",
            JSON.stringify(user)
        );
    }
}


// ============================================================
// CONSULTAR UTILIZADOR AUTENTICADO
// ============================================================

async function getAuthenticatedUser(token) {

    const response = await fetch(PROFILE_ENDPOINT, {

        method: "GET",

        headers: {
            "Authorization": `Bearer ${token}`,
            "Accept": "application/json"
        },

        cache: "no-store"
    });

    if (!response.ok) {

        throw new Error(
            "Não foi possível confirmar os dados da conta."
        );
    }

    const data = await response.json();

    // Compatibilidade com respostas:
    // { user: {...} }
    // ou diretamente {...}

    const user = data.user || data;

    if (!user || typeof user !== "object" || !user.id) {

        throw new Error(
            "O servidor devolveu dados de utilizador inválidos."
        );
    }

    return user;
}


// ============================================================
// IDENTIFICAR ADMINISTRADOR
// ============================================================

function isAdministrator(user) {
    const role = String(user?.role || user?.account_type || user?.user_type || "").toLowerCase();
    return (
        user?.is_admin === true ||
        user?.is_admin === 1 ||
        user?.is_admin === "1" ||
        user?.is_admin === "true" ||
        role === "admin" ||
        role === "administrator" ||
        role === "administrador"
    );
}


// ============================================================
// LOGIN
// ============================================================

async function loginUser(event) {

    event.preventDefault();

    hideMessage();

    if (!validateForm()) {
        return;
    }

    const email = emailInput.value.trim();
    const password = passwordInput.value;

    setLoading(true);

    try {

        // ====================================================
        // ENVIAR CREDENCIAIS
        // ====================================================

        const response = await fetch(LOGIN_ENDPOINT, {

            method: "POST",

            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json"
            },

            body: JSON.stringify({
                email,
                password
            })
        });

        const responseText = await response.text();

        let data = {};

        try {

            data = responseText
                ? JSON.parse(responseText)
                : {};

        } catch {

            throw new Error(
                "O servidor devolveu uma resposta inválida."
            );
        }

        // ====================================================
        // TRATAR ERROS
        // ====================================================

        if (!response.ok) {

            let errorMessage =
                data.detail ||
                data.message ||
                data.error ||
                "Não foi possível iniciar sessão.";

            if (Array.isArray(errorMessage)) {

                errorMessage = errorMessage
                    .map(item => item.msg || JSON.stringify(item))
                    .join(" ");
            }

            if (response.status === 401) {

                errorMessage =
                    "E-mail ou palavra-passe incorretos.";

            } else if (response.status === 403) {

                errorMessage =
                    "Esta conta não tem autorização para entrar.";

            } else if (response.status === 404) {

                errorMessage =
                    "A rota de login não foi encontrada.";

            } else if (response.status === 422) {

                errorMessage =
                    "Os dados enviados são inválidos.";

            } else if (response.status >= 500) {

                errorMessage =
                    "Erro interno do servidor.";
            }

            throw new Error(errorMessage);
        }

        // ====================================================
        // OBTER TOKEN
        // ====================================================

        const token =
            data.access_token ||
            data.token ||
            data.accessToken;

        if (!token) {

            throw new Error(
                "O servidor não devolveu o token de autenticação."
            );
        }

        // ====================================================
        // CONFIRMAR IDENTIDADE NO BACKEND
        // ====================================================

        const user = await getAuthenticatedUser(token);

        // ====================================================
        // GUARDAR SESSÃO
        // ====================================================

        saveSession(token, user);

        // ====================================================
        // DEFINIR DESTINO
        // ====================================================

        // A função administrativa tem sempre prioridade sobre o destino
        // opcional de publicação enviado pelo Africa Music.
        const destination = safeNext === "artist-dashboard.html"
            ? "artist-dashboard.html"
            : (isAdministrator(user)
                ? ADMIN_PAGE
                : (safeNext === "studio-generator"
                    ? "studio-generator"
                    : (safeNext === "planos.html" ? "planos.html" : USER_PAGE)));

        // ====================================================
        // MENSAGEM DE SUCESSO
        // ====================================================

        if (safeNext) {

            showMessage(
                safeNext === "planos.html" ? "Sessão iniciada! A regressar aos planos..." : "Sessão iniciada! A abrir a área de publicação...",
                "success"
            );

        } else if (isAdministrator(user)) {

            showMessage(
                "Administrador autenticado! A abrir o painel...",
                "success"
            );

        } else {

            showMessage(
                "Sessão iniciada com sucesso! A entrar...",
                "success"
            );
        }

        // ====================================================
        // REDIRECIONAR
        // ====================================================

        setTimeout(() => {

            if (isAdministrator(user) && safeNext !== "artist-dashboard.html" && window.top !== window.self) {
                window.top.location.replace(destination);
            } else {
                window.location.replace(destination);
            }

        }, 700);

    } catch (error) {

        console.error("Erro no login:", error);

        showMessage(
            error.message ||
            "Ocorreu um erro ao iniciar sessão."
        );

    } finally {

        setLoading(false);
    }
}


// ============================================================
// FORMULÁRIO
// ============================================================

if (loginForm) {

    loginForm.addEventListener(
        "submit",
        loginUser
    );
}


// ============================================================
// LIMPAR ERROS
// ============================================================

if (emailInput) {

    emailInput.addEventListener(
        "input",
        hideMessage
    );
}

if (passwordInput) {

    passwordInput.addEventListener(
        "input",
        hideMessage
    );
}


// ============================================================
// GOOGLE OAUTH
// ============================================================

function startGoogleLogin() {
    const params = new URLSearchParams();
    if (safeNext) params.set("next", safeNext);
    window.location.href = `${API_BASE_URL}/auth/google?${params.toString()}`;
}

async function finishGoogleLoginFromCallback() {
    const callbackParams = new URLSearchParams(window.location.search);
    const status = callbackParams.get("google");
    if (!status) return;

    if (status !== "success" && status !== "linked") {
        const messages = {
            account_exists: "Este email já tem uma conta. Introduz abaixo a palavra-passe dessa conta para associares o Google com segurança.",
            link_email_mismatch: "O email verificado pelo Google não corresponde ao email da conta StudioMusic.AI. Escolhe a mesma conta Google.",
            google_already_linked: "Esta conta Google já está associada a outra conta StudioMusic.AI.",
            terms_required: "Para criar uma conta com Google, volta à página de registo e aceita os Termos de utilização e a Política de privacidade.",
            inactive: "Esta conta está desactivada. Contacta o suporte.",
            error: "Não foi possível autenticar com Google. Tenta novamente."
        };
        showMessage(messages[status] || messages.error, "error");
        if (status === "account_exists") showGoogleLinkAction();
        return;
    }
    if (status === "linked") {
        showMessage("Conta Google associada com sucesso! A iniciar sessão...", "success");
    }

    const fragment = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const ticket = fragment.get("google_ticket");
    window.history.replaceState({}, document.title, window.location.pathname + window.location.search);
    if (!ticket) {
        showMessage("Não foi recebido o código seguro de sessão Google. Tenta novamente.", "error");
        return;
    }

    setLoading(true);
    try {
        const response = await fetch(`${API_BASE_URL}/auth/google/session`, {
            method: "POST",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify({ ticket })
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !(data.access_token || data.token)) {
            throw new Error(data.detail || "Não foi possível concluir o login Google.");
        }
        const token = data.access_token || data.token;
        const user = await getAuthenticatedUser(token);
        saveSession(token, user);
        const destination = safeNext === "artist-dashboard.html"
            ? "artist-dashboard.html"
            : (isAdministrator(user)
                ? ADMIN_PAGE
                : (safeNext === "studio-generator"
                    ? "studio-generator"
                    : (safeNext === "planos.html" ? "planos.html" : USER_PAGE)));
        window.location.replace(destination);
    } catch (error) {
        showMessage(error.message || "Falha ao concluir o login Google.", "error");
    } finally {
        setLoading(false);
    }
}

if (googleLoginButton) {
    googleLoginButton.addEventListener("click", startGoogleLogin);
}
finishGoogleLoginFromCallback();
