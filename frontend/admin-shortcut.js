"use strict";
(() => {
  const API = "https://studiomusic.onrender.com";
  const token = localStorage.getItem("access_token") || localStorage.getItem("token");
  if (!token) return;

  fetch(API + "/auth/me", {
    headers: { Authorization: "Bearer " + token, Accept: "application/json" },
    cache: "no-store"
  }).then(response => {
    if (!response.ok) return null;
    return response.json();
  }).then(payload => {
    if (!payload) return;
    const user = payload.user || payload;
    const role = String(user.role || user.account_type || user.user_type || "").toLowerCase();
    const admin = user.is_admin === true || user.is_admin === 1 ||
      user.is_admin === "1" || user.is_admin === "true" ||
      ["admin", "administrator", "administrador"].includes(role);
    if (!admin || document.getElementById("studioAdminShortcut")) return;

    const link = document.createElement("a");
    link.id = "studioAdminShortcut";
    link.href = "admin.html";
    link.textContent = "Painel Admin";
    link.setAttribute("aria-label", "Voltar ao painel de administração");
    link.title = "Voltar ao painel de administração";
    link.style.cssText = [
      "position:fixed", "top:12px", "right:14px", "z-index:2147483000",
      "display:flex", "align-items:center", "gap:7px", "padding:10px 14px",
      "border-radius:9px", "background:#ff8a24", "color:#171717",
      "font:700 13px Inter,Arial,sans-serif", "text-decoration:none",
      "box-shadow:0 3px 14px #0007", "border:1px solid #ffb36d"
    ].join(";");
    link.addEventListener("click", event => {
      event.preventDefault();
      window.top.location.href = new URL("admin.html", window.location.href).href;
    });
    document.body.appendChild(link);
  }).catch(error => console.warn("Atalho admin indisponível:", error));
})();
