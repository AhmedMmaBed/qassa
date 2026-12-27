import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'

// The web server answers 404 to any address it does not know, so a page missing from its list opens from the menu but not from a link or a refresh.
test('every page of the app is known to the web server', () => {
  const read = (p: string) => readFileSync(new URL(p, import.meta.url), 'utf8')
  const list = /location ~ \^\/\((login[^)]*)\)/.exec(read('../../deploy/nginx.conf.template'))![1].split('|')
  const pages = [...read('./App.tsx').matchAll(/<Route path="\/([a-z][\w-]*)/g)].map((m) => m[1])
  expect(pages.length).toBeGreaterThan(30)
  expect([...new Set(pages)].filter((p) => !list.includes(p))).toEqual([])
})
