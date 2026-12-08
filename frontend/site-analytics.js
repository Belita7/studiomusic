"use strict";
(function () {
    const API = "https://studiomusic.onrender.com";
    function visitorId() {
        let id = localStorage.getItem("sm_visitor_id");
        if (!id) {
            id = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() :
                "v-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
            localStorage.setItem("sm_visitor_id", id);
        }
        return id;
    }
    function track(eventType, source, page, songId) {
        const payload = {
            visitor_id: visitorId(),
            event_type: eventType,
            source: source || document.body.dataset.analyticsSource || "app",
            page: page || location.pathname,
            song_id: songId || null
        };
        return fetch(API + "/api/analytics/event", {
            method: "POST",
            headers: {"Content-Type":"application/json"},
            body: JSON.stringify(payload),
            keepalive: true
        }).catch(() => {});
    }
    window.StudioMusicAnalytics = {track};
    document.addEventListener("DOMContentLoaded", () => {
        track("page_view", document.body.dataset.analyticsSource || "app", location.pathname);
    });
})();