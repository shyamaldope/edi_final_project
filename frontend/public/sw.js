/*
 * Service-worker "kill switch". This app does NOT use a service worker.
 *
 * Why this file exists: another project that once ran on localhost:5173
 * (a vite-plugin-pwa app) registered "/dev-sw.js" with scope "/". That old
 * worker keeps serving its own cached page here, so this app shows a blank
 * screen (404s for the other app's files, React Refresh preamble error).
 *
 * When the browser checks the old worker for an update it downloads this
 * file, installs it, and this worker removes itself, clears the old caches
 * and reloads the open tabs so they load this app normally.
 */
self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.map((key) => caches.delete(key)));
      await self.registration.unregister();
      const tabs = await self.clients.matchAll({ type: "window" });
      tabs.forEach((tab) => tab.navigate(tab.url));
    })(),
  );
});
