// Legacy asset-scoped worker: retire only this obsolete registration.
self.addEventListener("install",event=>event.waitUntil(self.skipWaiting()));
self.addEventListener("activate",event=>event.waitUntil(self.registration.unregister()));
