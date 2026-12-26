/** Local look at the blog, drafts included: npm run blog:dev → http://localhost:4300/blog (rebuilds on every page load). */
import { createServer } from 'node:http'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, extname, join, normalize } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build, OUT } from './build.mjs'

const FONTS = join(dirname(fileURLToPath(import.meta.url)), '../public')
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml', '.xml': 'text/xml', '.png': 'image/png', '.webp': 'image/webp', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.woff2': 'font/woff2' }
createServer((req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, 'http://localhost').pathname))
  const send = (file, status = 200) => { res.writeHead(status, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' }); res.end(readFileSync(file)) }
  if (path.startsWith('/_q/fonts/')) return existsSync(join(FONTS, path.slice(3))) ? send(join(FONTS, path.slice(3))) : res.writeHead(404).end()
  if (!extname(path)) try { build({ drafts: true }) } catch (e) { res.writeHead(500, { 'content-type': 'text/plain; charset=utf-8' }); return res.end(e.message) }
  const file = join(OUT, extname(path) ? path : `${path}/index.html`)
  if (existsSync(file)) return send(file)
  send(join(OUT, 'blog/404.html'), 404)
}).listen(4300, '127.0.0.1', () => console.log('http://localhost:4300/blog'))
