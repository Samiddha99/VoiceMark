/* The service worker: shows a notification as a browser alert, also while the portal is closed. Served as /sw.js. */
"use strict";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let notice = {};
  try { notice = event.data.json(); } catch (error) { /* an empty alert still says that something is new */ }
  event.waitUntil(Promise.all([
    self.registration.showNotification(notice.title || "New notification", {
      body: notice.body || "", icon: "/static/img/alert-icon.png", badge: "/static/img/alert-badge.png",
      tag: `notice-${notice.id || "new"}`, data: { url: notice.url || "/notifications/" },
    }),
    // Open pages bring their bell up to date, and do not show this one again
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((pages) => pages.forEach((page) => page.postMessage({ shown: notice.id }))),
  ]));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/notifications/", self.location.origin);
  if (target.origin !== self.location.origin) return;
  event.waitUntil(self.clients.openWindow(target.href));
});
