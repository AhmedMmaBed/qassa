import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { closest, gather, MODULES, OUTSIDE, type NavItem } from './moduleList'

const page = (path: string, show = true): NavItem => ({ path, label: path, icon: 'x', show })

test('every page of the menus has a place in a shop', () => {
  const app = readFileSync(new URL('./App.tsx', import.meta.url), 'utf8')
  const listed = [...app.slice(app.indexOf('function TenantApp')).matchAll(/\{ path: '([^']+)'/g)].map((m) => m[1])
  const placed = [...OUTSIDE, ...MODULES.flatMap(([, , paths]) => paths)]
  expect(listed.length).toBeGreaterThan(40)
  expect([...new Set(listed)].filter((p) => !placed.includes(p))).toEqual([])
  expect(new Set(placed).size).toBe(placed.length)
})

test('only what the person may open, and where it opens', () => {
  const branch: [string, NavItem[]][] = [['', [page('/pos'), page('/invoices'), page('/customers'), page('/cash', false)]]]
  const company: [string, NavItem[]][] = [['', [page('/customers'), page('/settings')]]]
  const one = gather(branch, [], false)
  expect(one.modules.map((m) => [m.id, m.pages.map((p) => [p.path, p.at])])).toEqual([['sales', [['/invoices', undefined]]], ['customers', [['/customers', undefined]]]])
  const both = gather(company, branch, true)
  expect(both.till?.at).toBe('branch')
  expect(both.modules.flatMap((m) => m.pages.map((p) => [p.path, p.at]))).toEqual([['/invoices', 'branch'], ['/customers', undefined], ['/settings', 'company']])
})

test('the closest page is the one marked', () => {
  const { modules } = gather([['', [page('/reports'), page('/reports/retail'), page('/products')]]], [], false)
  expect(closest(modules, '/reports/retail').page?.path).toBe('/reports/retail')
  expect(closest(modules, '/products/7').module?.id).toBe('stock')
  expect(closest(modules, '/home')).toEqual({})
})
