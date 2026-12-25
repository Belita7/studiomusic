// ============================================================
// StudioMusic.AI - PLANOS.JS
// ============================================================

"use strict";

const API_BASE_URL = "https://studiomusic.onrender.com";
const PLANS_ENDPOINT = `${API_BASE_URL}/api/plans`;
const MY_SUB_ENDPOINT = `${API_BASE_URL}/api/subscriptions/me`;
const PAYMENTS_ENDPOINT = `${API_BASE_URL}/api/payments`;
const PAYMENT_OPTIONS_ENDPOINT = `${API_BASE_URL}/api/payments/p2p/options`;
let configuredPaymentMethods = [];
let allConfiguredPaymentMethods = [];

const plansGrid = document.getElementById("plansGrid");
const subStatusText = document.getElementById("subStatusText");
const plansMessage = document.getElementById("plansMessage");
const logoutButton = document.getElementById("logoutButton");
const hamburgerBtn = document.getElementById("hamburgerBtn");
const navMenu = document.getElementById("navMenu");

// Modal Elements
const paymentModal = document.getElementById("paymentModal");
const closeModal = document.getElementById("closeModal");
const modalPlanName = document.getElementById("modalPlanName");
const paymentMethodSelect = document.getElementById("paymentMethod");
const transactionRefInput = document.getElementById("transactionRef");
const confirmPaymentBtn = document.getElementById("confirmPaymentBtn");

let selectedPlanId = null;

// Taxa de referência USD/AOA publicada diariamente. O cache evita
// chamadas repetidas e é renovado automaticamente após 24 horas.
const USD_AOA_RATE_URL = "https://theratesapi.com/api/latest?base=USD&symbols=AOA";
const USD_AOA_CACHE_KEY = "studiomusic_usd_aoa_rate_v1";
const USD_AOA_CACHE_TTL = 24 * 60 * 60 * 1000;
let usdToAoaRate = null;
let usdToAoaRateDate = null;

async function loadUsdAoaRate() {
    let cached = null;
    try {
        cached = JSON.parse(localStorage.getItem(USD_AOA_CACHE_KEY) || "null");
        if (cached && Number.isFinite(Number(cached.rate)) && Date.now() - Number(cached.savedAt) < USD_AOA_CACHE_TTL) {
            usdToAoaRate = Number(cached.rate);
            usdToAoaRateDate = cached.date || null;
            return;
        }
    } catch (_) {
        cached = null;
    }

    try {
        const response = await fetch(USD_AOA_RATE_URL, { cache: "no-store" });
        if (!response.ok) throw new Error("Falha ao obter taxa cambial.");
        const data = await response.json();
        const rate = Number(data?.rates?.AOA);
        if (!Number.isFinite(rate) || rate <= 0 || data?.base !== "USD") {
            throw new Error("Taxa USD/AOA inválida.");
        }
        usdToAoaRate = rate;
        usdToAoaRateDate = data.date || null;
        try {
            localStorage.setItem(USD_AOA_CACHE_KEY, JSON.stringify({
                rate,
                date: usdToAoaRateDate,
                savedAt: Date.now()
            }));
        } catch (_) {
            // A taxa continua disponível nesta sessão mesmo se o browser
            // não permitir guardar o cache local.
        }
    } catch (error) {
        console.warn("Taxa cambial USD/AOA indisponível:", error);
        // Se a rede falhar, utilizar a última taxa guardada, identificando
        // a data da cotação para não apresentar um valor inventado.
        if (cached && Number.isFinite(Number(cached.rate))) {
            usdToAoaRate = Number(cached.rate);
            usdToAoaRateDate = cached.date || null;
        } else {
            usdToAoaRate = null;
            usdToAoaRateDate = null;
        }
    }
}

function getPlanUsdEquivalent(plan) {
    const amount = Number(plan.price || 0);
    const currency = String(plan.currency || "AOA").toUpperCase();
    if (!amount || !Number.isFinite(amount) || !usdToAoaRate) return "";
    let usd = null;
    if (currency === "AOA") usd = amount / usdToAoaRate;
    else if (currency === "USD") usd = amount;
    else return "";
    const formattedUsd = usd.toLocaleString("pt-PT", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
    return `<div class="plan-price-usd">≈ ${formattedUsd} USD</div>`;
}

function renderExchangeRateInfo() {
    let info = document.getElementById("usdAoaRateInfo");
    if (!info) {
        info = document.createElement("p");
        info.id = "usdAoaRateInfo";
        info.className = "exchange-rate-info";
        plansGrid?.insertAdjacentElement("beforebegin", info);
    }
    if (!info) return;
    info.textContent = usdToAoaRate
        ? `Câmbio de referência do dia: 1 USD ≈ ${usdToAoaRate.toLocaleString("pt-PT", { maximumFractionDigits: 2 })} AOA${usdToAoaRateDate ? ` · cotação: ${usdToAoaRateDate}` : ""}. Valores em USD são estimativas; o preço cobrado continua na moeda do plano.`
        : "Taxa USD/AOA temporariamente indisponível. Os preços dos planos continuam apresentados na moeda original.";
}

// Obter token
function getToken() {
    return localStorage.getItem("access_token") || localStorage.getItem("token") || sessionStorage.getItem("access_token") || sessionStorage.getItem("token");
}

function clearStoredSession() {
    ["access_token", "accessToken", "token", "auth_token", "authToken", "jwt", "jwt_token", "user"].forEach(key => {
        localStorage.removeItem(key);
        sessionStorage.removeItem(key);
    });
}

async function validateSession(token) {
    if (!token) return false;
    try {
        const response = await fetch(`${API_BASE_URL}/auth/me`, {
            headers: { "Authorization": `Bearer ${token}` },
            cache: "no-store"
        });
        if (response.status === 401 || response.status === 403) return false;
        if (!response.ok) return null;
        const data = await response.json();
        return Boolean(data?.user?.id || data?.id);
    } catch {
        // Uma falha de rede não significa que a sessão expirou.
        return null;
    }
}

function updateAuthNavigation(isAuthenticated) {
    if (logoutButton) logoutButton.hidden = !isAuthenticated;
    const loginLink = document.getElementById("plansLoginLink");
    const registerLink = document.getElementById("plansRegisterLink");
    if (loginLink) loginLink.hidden = isAuthenticated;
    if (registerLink) registerLink.hidden = isAuthenticated;
}

async function requireValidSession() {
    const token = getToken();
    if (!token) return false;
    const valid = await validateSession(token);
    if (valid === false) clearStoredSession();
    updateAuthNavigation(valid === true);
    return valid === true;
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[char]));
}

function renderPaymentMethodHelp() {
    let help = document.getElementById("paymentMethodHelp");
    if (!help && paymentMethodSelect) {
        help = document.createElement("p");
        help.id = "paymentMethodHelp";
        help.className = "field-help";
        paymentMethodSelect.insertAdjacentElement("afterend", help);
    }
    const method = configuredPaymentMethods.find(item => item.id === paymentMethodSelect?.value);
    if (help) help.textContent = method ? [method.details, method.currency ? `Moeda: ${method.currency}` : "", method.aoa_per_usdc ? `Taxa: ${method.aoa_per_usdc} AOA/USDC` : "", method.aoa_per_usd ? `Taxa: ${method.aoa_per_usd} AOA/USD` : "", method.network ? `Rede: ${method.network}` : "", method.wallet_address ? `Carteira: ${method.wallet_address}` : ""].filter(Boolean).join(" | ") : "";
}

// Mensagens
function showMessage(text, type = "error") {
    if (!plansMessage) return;
    plansMessage.textContent = text;
    plansMessage.className = `message show ${type}`;
}

// Menu Hambúrguer
if (hamburgerBtn && navMenu) {
    hamburgerBtn.addEventListener("click", () => navMenu.classList.toggle("show"));
}

if (logoutButton) {
    logoutButton.hidden = !getToken();
    logoutButton.addEventListener("click", () => {
        ["access_token", "accessToken", "token", "auth_token", "authToken", "jwt", "jwt_token", "user"].forEach(key => { localStorage.removeItem(key); sessionStorage.removeItem(key); });
        window.location.href = "login.html";
    });
}

if (paymentMethodSelect) paymentMethodSelect.addEventListener("change", renderPaymentMethodHelp);

// Fechar modal
if (closeModal) {
    closeModal.addEventListener("click", () => paymentModal.style.display = "none");
}

// ============================================================
// CARREGAR DADOS E PLANOS
// ============================================================
async function initPage() {
    // A taxa cambial é apenas informativa: consultar em paralelo e
    // nunca atrasar a apresentação dos planos se o serviço externo demorar.
    loadUsdAoaRate().then(renderExchangeRateInfo);
    renderExchangeRateInfo();

    const token = getToken();
    updateAuthNavigation(false);
    if (subStatusText) {
        subStatusText.textContent = token
            ? "A confirmar a tua sessão..."
            : "Consulta os planos livremente. Inicia sessão apenas quando quiseres subscrever.";
    }

    try {
        // Os planos são públicos: nunca exigir autenticação para os consultar.
        const plansRes = await fetch(PLANS_ENDPOINT);
        if (!plansRes.ok) throw new Error(`Falha ao carregar planos (HTTP ${plansRes.status}).`);
        const plansData = await plansRes.json();
        if (!plansData.success || !Array.isArray(plansData.plans)) {
            throw new Error("A resposta dos planos é inválida.");
        }
        renderPlans(plansData.plans);

        // Confirmar a sessão no servidor antes de mostrar controlos autenticados.
        if (!token) return;
        const sessionState = await validateSession(token);
        if (sessionState !== true) {
            if (sessionState === false) {
                clearStoredSession();
                if (subStatusText) subStatusText.textContent = "Consulta os planos livremente. Inicia sessão para subscrever.";
                showMessage("A sessão expirou. Inicia sessão novamente para subscrever.", "info");
            } else {
                if (subStatusText) subStatusText.textContent = "Não foi possível confirmar a sessão. Podes consultar os planos; tenta novamente para subscrever.";
                showMessage("Não foi possível verificar a sessão devido a um problema de ligação. Não terminámos a tua sessão.", "info");
            }
            updateAuthNavigation(false);
            return;
        }
        updateAuthNavigation(true);
        if (subStatusText) subStatusText.textContent = "Sessão iniciada. A consultar a tua subscrição...";

        // Nunca permitir o envio com opções estáticas ou desactualizadas do HTML.
        configuredPaymentMethods = [];
        if (confirmPaymentBtn) confirmPaymentBtn.disabled = true;
        if (paymentMethodSelect) {
            paymentMethodSelect.innerHTML = '<option value="">A carregar métodos de pagamento...</option>';
        }

        try {
            const methodsRes = await fetch(PAYMENT_OPTIONS_ENDPOINT, {
                headers: { "Authorization": `Bearer ${token}` }
            });
            if (!methodsRes.ok) {
                throw new Error(`Não foi possível carregar métodos de pagamento (HTTP ${methodsRes.status}).`);
            }

            const methodsData = await methodsRes.json();
             allConfiguredPaymentMethods = Array.isArray(methodsData.methods) ? methodsData.methods : [];
            configuredPaymentMethods = [...allConfiguredPaymentMethods];

            if (paymentMethodSelect) {
                paymentMethodSelect.innerHTML = configuredPaymentMethods.length
                    ? '<option value="">Seleccione um método de pagamento</option>' + configuredPaymentMethods.map(method =>
                        `<option value="${escapeHTML(method.id)}">${escapeHTML(method.label)}</option>`
                    ).join("")
                    : '<option value="">Nenhum método P2P disponível</option>';
                renderPaymentMethodHelp();
            }

            if (confirmPaymentBtn) confirmPaymentBtn.disabled = configuredPaymentMethods.length === 0;
            if (!configuredPaymentMethods.length) {
                showMessage("Não há métodos de pagamento disponíveis neste momento.", "info");
            }
        } catch (methodsError) {
            console.warn("Não foi possível obter métodos P2P.", methodsError);
            configuredPaymentMethods = [];
            allConfiguredPaymentMethods = [];
            if (paymentMethodSelect) {
                paymentMethodSelect.innerHTML = '<option value="">Métodos de pagamento indisponíveis</option>';
            }
            if (confirmPaymentBtn) confirmPaymentBtn.disabled = true;
            showMessage("Não foi possível carregar os métodos de pagamento. Tenta novamente mais tarde.", "error");
        }

        const subRes = await fetch(MY_SUB_ENDPOINT, {
            headers: { "Authorization": `Bearer ${token}` }
        });
        if (!subRes.ok) throw new Error(`Falha ao consultar assinatura (HTTP ${subRes.status}).`);
        const subData = await subRes.json();

        if (subData.has_subscription && subData.subscription) {
            const sub = subData.subscription;
            subStatusText.textContent = `Plano ativo: ${sub.plan_name || sub.plan?.name || "Plano"}${sub.expires_at ? ` (Expira a: ${new Date(sub.expires_at).toLocaleDateString("pt-PT")})` : ""}`;
        } else {
            const defaultPlan = subData.default_plan ? subData.default_plan.name : "Gratuito";
            subStatusText.textContent = `Estás atualmente no plano ${defaultPlan}.`;
        }
    } catch (error) {
        console.error("Erro ao carregar dados:", error);
        showMessage("Não foi possível carregar os planos.");
    }
}

function renderPlans(plans) {
    plansGrid.innerHTML = "";

    plans.forEach(plan => {
        const isFree = Number(plan.price) === 0;
        const card = document.createElement("div");
        card.className = `plan-card ${plan.code === 'starter' ? 'featured' : ''}`;

        card.innerHTML = `
            <div>
                <h3 class="plan-title">${escapeHTML(plan.name)}</h3>
                <div class="plan-price-main">
                    <strong>${Number(plan.price || 0).toLocaleString("pt-PT")} ${escapeHTML(plan.currency || "AOA")}</strong>
                </div>
                ${getPlanUsdEquivalent(plan)}
                <div class="plan-duration">${Number(plan.duration_days || 0)} dias</div>
                <p class="plan-desc">${escapeHTML(plan.description || "Sem descrição")}</p>
                <ul class="plan-features">
                    <li><span class="material-icons">check_circle</span> Duração máx. de música: ${plan.max_song_duration}s</li>
                    <li><span class="material-icons">check_circle</span> Inclui ${plan.monthly_song_limit} músicas por período de 30 dias</li>
                </ul>
            </div>
            <button class="btn-submit select-plan-btn" data-id="${Number(plan.id)}" data-name="${escapeHTML(plan.name)}" data-price="${Number(plan.price)}" data-currency="${escapeHTML(plan.currency || "AOA")}">
                ${isFree ? 'Plano Atual / Gratuito' : 'Submeter Subscrição'}
            </button>
        `;

        plansGrid.appendChild(card);
    });

    // Eventos de clique nos botões de subscrição
    document.querySelectorAll(".select-plan-btn").forEach(btn => {
        btn.addEventListener("click", async (e) => {
            const button = e.currentTarget;
            const price = parseFloat(button.dataset.price);
            if (price === 0) {
                showMessage("O plano gratuito já está disponível por defeito.", "success");
                return;
            }

            if (!(await requireValidSession())) {
                showMessage("Cria uma conta ou inicia sessão para continuar com a subscrição.", "info");
                window.location.href = "login.html?next=" + encodeURIComponent("planos.html");
                return;
            }

            selectedPlanId = button.dataset.id;
            const currency = String(button.dataset.currency || "AOA").toUpperCase();

            // Mostrar apenas métodos aceites para a moeda deste plano.
            configuredPaymentMethods = allConfiguredPaymentMethods.filter(method => {
                if (currency === "USD") return method.id === "unifi_transfer";
                if (currency === "AOA") {
                    if (method.id === "unifi_transfer") return Number(method.aoa_per_usd) > 0;
                    return ["bank_transfer", "multicaixa_express", "usdc"].includes(method.id);
                }
                return String(method.currency || "").toUpperCase() === currency;
            });

            if (paymentMethodSelect) {
                paymentMethodSelect.innerHTML = configuredPaymentMethods.length
                    ? '<option value="">Seleccione um método de pagamento</option>' + configuredPaymentMethods.map(method =>
                        `<option value="${escapeHTML(method.id)}">${escapeHTML(method.label)}</option>`
                    ).join("")
                    : '<option value="">Nenhum método compatível com esta moeda</option>';
                renderPaymentMethodHelp();
            }
            if (confirmPaymentBtn) confirmPaymentBtn.disabled = configuredPaymentMethods.length === 0;

            modalPlanName.textContent = `Plano: ${button.dataset.name} (${price.toLocaleString("pt-PT")} ${currency})`;
            paymentModal.style.display = "flex";
        });
    });
}

// Submeter Pagamento
if (confirmPaymentBtn) {
    confirmPaymentBtn.addEventListener("click", async () => {
        let token = getToken();
        const paymentMethod = paymentMethodSelect?.value;
        const transactionReference = transactionRefInput?.value.trim() || "";
        if (!token || !selectedPlanId || !paymentMethod || !configuredPaymentMethods.some(method => method.id === paymentMethod)) {
            showMessage("Selecciona um plano e um método de pagamento configurado.", "error");
            return;
        }
        if (!(await requireValidSession())) {
            showMessage("A sessão não é válida. Inicia sessão para enviar um pedido de subscrição.", "info");
            window.location.href = "login.html?next=" + encodeURIComponent("planos.html");
            return;
        }
        token = getToken();

        confirmPaymentBtn.disabled = true;
        confirmPaymentBtn.textContent = "A processar...";

        try {
            const response = await fetch(PAYMENTS_ENDPOINT, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`
                },
                body: JSON.stringify({
                    plan_id: parseInt(selectedPlanId),
                    payment_method: paymentMethod,
                    transaction_reference: transactionReference || null
                })
            });

            const data = await response.json();

            if (!response.ok || data.success === false) {
                throw new Error(data.detail || data.message || "Erro ao criar pedido de pagamento.");
            }

            paymentModal.style.display = "none";
            let paymentInfo = `Pedido #${data.payment_id || "—"} criado. Estado: pendente. Valor de referência: ${data.amount ?? "—"} ${data.currency || "AOA"}.`;
            if (data.crypto_amount) {
                paymentInfo += ` Envia ${data.crypto_amount} USDC na rede ${data.network} para a carteira ${data.wallet_address}.`;
            }
            if (data.transfer_amount_usd) {
                paymentInfo += ` Envia ${data.transfer_amount_usd} USD através da UniFi.${data.aoa_per_usd ? ` Taxa usada: ${data.aoa_per_usd} AOA/USD.` : ""}`;
            }
            paymentInfo += " A subscrição só será activada depois da confirmação do recebimento.";
            showMessage(paymentInfo, "success");

            // Recarregar o estado da subscrição após a resposta do servidor.
            await initPage();

        } catch (error) {
            showMessage(error.message, "error");
        } finally {
            confirmPaymentBtn.disabled = !getToken() || configuredPaymentMethods.length === 0;
            confirmPaymentBtn.textContent = "Submeter Pedido de Pagamento";
        }
    });
}

document.addEventListener("DOMContentLoaded", initPage);


