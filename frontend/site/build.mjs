/** Builds the public pages (kuw1.com) as plain HTML into site-dist/. Run by `npm run build`, after the app's own build. */
import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { mkdir, readdir, readFile, rm, writeFile } from 'node:fs/promises'
import { basename, dirname, extname, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { build } from 'vite'

const root = resolve(import.meta.dirname, '..'), out = join(root, 'site-dist'), tmp = join(root, 'node_modules/.site')

/* Images, fonts and logos: copied to /site/<name>.<hash>.<ext>, so nginx can let browsers keep them for a year. */
const assets = {}, files = []
for (const dir of ['shots', 'fonts', 'brand', 'falcon', 'drawer']) for (const f of await readdir(join(root, 'site/assets', dir))) {
  if (extname(f) === '.txt') continue   // font licences stay in the repository
  const body = await readFile(join(root, 'site/assets', dir, f)), ext = extname(f)
  const name = `${basename(f, ext)}.${createHash('sha256').update(body).digest('hex').slice(0, 8)}${ext}`
  assets[`${dir}/${f}`] = { url: `/site/${name}` }
  if (ext === '.webp') Object.assign(assets[`${dir}/${f}`], webpSize(body, f))
  files.push([`site/${name}`, body])
}
function webpSize(b, f) {
  const kind = b.toString('latin1', 12, 16)
  if (kind === 'VP8X') return { w: b.readUIntLE(24, 3) + 1, h: b.readUIntLE(27, 3) + 1 }   // with transparency
  if (kind !== 'VP8 ') throw new Error(`${f}: only lossy WebP is expected`)
  return { w: b.readUInt16LE(26) & 0x3fff, h: b.readUInt16LE(28) & 0x3fff }
}

const common = { root, configFile: false, logLevel: 'warn', base: '/', plugins: [react()] }
const client = await build({ ...common, publicDir: false, build: { write: false, modulePreload: false, rollupOptions: { input: join(root, 'site/client.ts') } } })
const parts = [client].flat().flatMap((r) => r.output)
const js = parts.find((f) => f.type === 'chunk').code.trim()
const css = String(parts.find((f) => f.fileName.endsWith('.css')).source).trim().replace(/asset\(([^)]+)\)/g, (_, k) => {
  if (!assets[k]) throw new Error(`site.css: no asset ${k}`)
  return `url(${assets[k].url})`
})

await build({ ...common, publicDir: false, build: { ssr: join(root, 'site/render.ts'), outDir: tmp, emptyOutDir: true, copyPublicDir: false, rollupOptions: { output: { entryFileNames: 'render.mjs' } } } })
const { render } = await import(pathToFileURL(join(tmp, 'render.mjs')).href)
const pages = render({ css, js, sprite: await readFile(join(root, 'public/icons/sprite.svg'), 'utf8'), files: assets })

await rm(out, { recursive: true, force: true })
for (const [name, body] of [...Object.entries(pages), ...files]) {
  await mkdir(dirname(join(out, name)), { recursive: true })
  await writeFile(join(out, name), body)
}
console.log(`site: ${Object.keys(pages).length} pages and text files, ${files.length} assets in site-dist/`)
