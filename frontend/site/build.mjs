/** Builds the public pages (kuw1.com) as plain HTML into site-dist/. Run by `npm run build`, after the app's own build. */
import react from '@vitejs/plugin-react'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { build } from 'vite'

const root = resolve(import.meta.dirname, '..'), out = join(root, 'site-dist'), tmp = join(root, 'node_modules/.site')
const common = { root, configFile: false, logLevel: 'warn', base: '/_q/', plugins: [react()] }

const client = await build({ ...common, build: { write: false, modulePreload: false, rollupOptions: { input: join(root, 'site/client.ts') } } })
const files = [client].flat().flatMap((r) => r.output)
const js = files.find((f) => f.type === 'chunk').code.trim()
// the approved design file has no font-display; without it phones show no text until the font arrives
const css = String(files.find((f) => f.fileName.endsWith('.css')).source).trim().replaceAll('@font-face{', '@font-face{font-display:swap;')

await build({ ...common, build: { ssr: join(root, 'site/render.ts'), outDir: tmp, emptyOutDir: true, copyPublicDir: false, rollupOptions: { output: { entryFileNames: 'render.mjs' } } } })
const { render } = await import(pathToFileURL(join(tmp, 'render.mjs')).href)
const pages = render({ css, js, sprite: await readFile(join(root, 'public/icons/sprite.svg'), 'utf8') })

await rm(out, { recursive: true, force: true })
for (const [name, body] of Object.entries(pages)) {
  await mkdir(dirname(join(out, name)), { recursive: true })
  await writeFile(join(out, name), body)
}
console.log(`site: ${Object.keys(pages).length} files in site-dist/`)
