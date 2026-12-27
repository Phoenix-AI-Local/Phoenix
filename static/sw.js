// Minimal pass-through PWA Service Worker for Phoenix AI (never caches live API/SSE streams)
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  // Always hit live local Phoenix server; never intercept POST/SSE streams
  if (event.request.method !== "GET") return;
  event.respondWith(fetch(event.request));
});
