// Receives phone notifications for the app while its page is closed, and opens the app when one is tapped.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data.json(); } catch (err) { d = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "حلبة الكيمياء", {
    body: d.body || "", dir: "rtl", lang: "ar",
    icon: "/static/img/app-192.png", badge: "/static/img/app-badge.png",
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((open) =>
    open.length ? open[0].focus() : self.clients.openWindow("/")));
});
