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
    link.href = new URL("admin.html", window.location.href).href;
    link.textContent = "Painel Admin";
    link.setAttribute("aria-label", "Voltar ao painel de administração");
    link.title = "Voltar ao painel de administração";
    link.style.cssText = [
      "position:static", "display:inline-flex", "align-items:center",
      "justify-content:center", "flex:0 0 auto", "box-sizing:border-box",
      "margin:4px 6px", "padding:7px 10px", "border-radius:8px",
      "background:#ff8a24", "color:#171717", "font:700 12px Inter,Arial,sans-serif",
      "text-decoration:none", "white-space:nowrap",
      "border:1px solid #ffb36d", "box-shadow:none"
    ].join(";");
    link.addEventListener("click", event => {
      event.preventDefault();
      window.top.location.href = link.href;
    });

    const target = document.querySelector("header nav") ||
      document.querySelector(".sidebar-nav") ||
      document.querySelector(".sidebar-header");
    if (target) {
      target.appendChild(link);
    } else {
      const fallback = document.createElement("div");
      fallback.style.cssText = "display:flex;justify-content:flex-end;padding:6px 10px;";
      fallback.appendChild(link);
      document.body.insertBefore(fallback, document.body.firstChild);
    }
  }).catch(error => console.warn("Atalho admin indisponível:", error));
})();
