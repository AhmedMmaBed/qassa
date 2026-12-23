/* Offline shell for the back-office till (D-013): the app opens without internet. API responses are never cached. */
// Served from the build base (/_q/sw.js); its scope is the app root: / on the platform address, /dashboard/ on a salon's.
const CACHE = 'qassa-shell-v3'
const SHELL = new URL(self.registration.scope).pathname
const APP = SHELL === '/' ? '/login' : SHELL   // on the platform address / is the public site, so the app page is taken from /login
const FILES = new URL('./', location.href).pathname   // /_q/
// nginx marks the app page with this header. Public pages (site, blog, privacy, 404) must never replace the saved app shell.
const isShell = (r) => r.ok && r.headers.get('X-Qassa-Shell') === '1'
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => Promise.all([
    c.add(FILES + 'icons/sprite.svg'),
    fetch(APP, { cache: 'no-store' }).then((r) => { if (!isShell(r)) throw new Error('no app shell'); return c.put(SHELL, r) }),
  ])))
  self.skipWaiting()
})
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()))
})
self.addEventListener('fetch', (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (req.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')
      || /^\/(privacy|delete-account|sitemap-blog\.xml|blog(\/.*)?)$/.test(url.pathname)) return   // plain pages: must not replace the saved app shell
  if (req.mode === 'navigate') {   // newest app when online, last one when not
    e.respondWith(fetch(req).then((r) => { if (isShell(r)) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(SHELL, copy)) } return r })
      .catch(() => caches.match(SHELL)))
    return
  }
  if (url.pathname.startsWith(FILES) && /^(assets|fonts|icons)\//.test(url.pathname.slice(FILES.length))) {   // fingerprinted files: cache first
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); return r })))
  }
})
