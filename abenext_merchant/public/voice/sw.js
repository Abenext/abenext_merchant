self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.clients.claim()));
// Intentionally no fetch caching: authenticated CRM and voice tokens stay network-only.
