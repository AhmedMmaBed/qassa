import { expect, test } from 'vitest'
import { close, MOST, visit, type Loc, type Tabs } from './tabs'

const at = (pathname: string, search = '', state: unknown = null, key = pathname + search): Loc => ({ pathname, search, hash: '', state, key })
const none: Tabs = { list: [], at: '' }
const open = (t: Tabs, ...paths: string[]) => paths.reduce((a, p) => visit(a, p, at(p), false), t)
const paths = (t: Tabs) => t.list.map((x) => x.path)

test('a page opens once and comes back as it was left', () => {
  let t = open(none, '/products', '/purchasing')
  const seven = at('/products/7')
  t = visit(visit(t, '/products', seven, false), '/purchasing', at('/purchasing'), true)
  t = visit(t, '/products', at('/products/7', '', null, 'other'), false)
  expect(paths(t)).toEqual(['/products', '/purchasing'])
  expect(t.list[0]).toMatchObject({ visits: 3, gen: 0, company: false })
  expect(t.list[1].company).toBe(true)
  const loc = t.list[0].loc
  expect(visit(t, '/products', loc, false)).toBe(t)
})

test('a page sent something to show starts afresh, unless it is already on the screen', () => {
  let t = open(none, '/labels', '/quotations', '/products')
  t = visit(t, '/labels', at('/labels', '?ids=3:1'), false)
  expect(t.list[0].gen).toBe(1)
  t = visit(t, '/labels', at('/labels', '?ids=4:1'), false)
  expect(t.list[0].gen).toBe(1)
  t = visit(t, '/quotations', at('/quotations', '', { open: 5 }, 'x'), false)
  expect(t.list[1].gen).toBe(1)
})

test('the home page is not one of them, and the oldest makes room', () => {
  const many = Array.from({ length: MOST }, (_, i) => `/p${i}`)
  let t = visit(open(none, ...many), '', at('/home'), false)
  expect(t.at).toBe('')
  expect(t.list).toHaveLength(MOST)
  t = open(t, '/p0', '/new')
  expect(paths(t)).toEqual(['/p0', ...many.slice(2), '/new'])
})

test('closing goes to the neighbour, and only when it was being looked at', () => {
  const t = open(none, '/a', '/b', '/c')
  expect(close(t, '/a')).toMatchObject({ next: undefined, tabs: { at: '/c' } })
  expect(close(t, '/c').next?.path).toBe('/b')
  expect(close(open(t, '/a'), '/a').next?.path).toBe('/b')
  expect(close(open(none, '/a'), '/a')).toEqual({ tabs: none, next: undefined })
})
