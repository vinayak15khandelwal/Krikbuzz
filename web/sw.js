const version = "krikbuzz-shell-v5";
const files = ["/", "/style.css", "/app.js", "/extras.js", "/mark.svg",
  "/stadium.svg", "/manifest.webmanifest", "/icon192.png", "/icon512.png"];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(version).then(cache => cache.addAll(files)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith("krikbuzz-shell-") && name !== version) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});
self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || !files.includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(version);
    try {
      const response = await fetch(request);
      if (response.ok) {
        await cache.put(url.pathname, response.clone()).catch(() => {});
        return response;
      }
      return await cache.match(url.pathname) || response;
    } catch {
      return await cache.match(url.pathname) || Response.error();
    }
  })());
});
self.addEventListener("push", event => {
  const data = event.data?.json();
  if (data?.type !== "wicket") return;
  event.waitUntil(self.registration.showNotification("Wicket · Krikbuzz Live", {
    body: data.body, icon: "/icon192.png", tag: "krikbuzz-wicket-" + data.seq
  }));
});
self.addEventListener("notificationclick", event => {
  event.notification.close();
  event.waitUntil((async () => {
    const tabs = await self.clients.matchAll({type:"window"});
    const found = tabs.find(tab => new URL(tab.url).pathname === "/");
    return found ? found.focus() : self.clients.openWindow("/");
  })());
});
