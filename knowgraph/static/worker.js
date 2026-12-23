"use strict";
// Installation only. All study requests go straight to the browser network stack.
// No fetch interception, offline responses, precache, background sync or storage.
self.addEventListener("install", (event) => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
