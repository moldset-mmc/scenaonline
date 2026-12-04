// Only the empty, public viewer is cached. The contact details stay on the device.
const CACHE = "scena-device-shell-v1";
const PAGES = ["/my-card/", "/my-card/?lang=ru"];
function shellRequest(request) {
  const url = new URL(request.url);
  return request.method === "GET" && url.origin === self.location.origin &&
    PAGES.includes(url.pathname + url.search);
}
async function refresh(request, cache) {
  const response = await fetch(request);
  if (!response.ok || !(await response.clone().text()).includes('name="scena-device-shell"')) throw Error("No shell");
  await cache.put(request, response.clone());
  return response;
}
self.addEventListener("install", event => event.waitUntil((async () => {
  const cache = await caches.open(CACHE);
  await Promise.all(PAGES.map(page => refresh(new Request(new URL(page, self.location.origin)), cache)));
  await self.skipWaiting();
})()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
  if (event.request.mode !== "navigate" || !shellRequest(event.request)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try { return await refresh(event.request, cache); }
    catch { return await cache.match(event.request) || Response.error(); }
  })());
});
