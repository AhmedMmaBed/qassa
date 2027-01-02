// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it, vi } from 'vitest'
import '../i18n'
import i18n from 'i18next'
import Activity from './Activity'

const asked = vi.hoisted(() => [] as string[])
const row = (id: number, record: string) => ({ id, at: '2026-12-31T21:30:00Z', action: 'inventory.order_approved', who: { kind: 'person', name: 'Mona' }, details: [], reason: '', from_record: false, record, branches: [2] })
vi.mock('../api/client', () => ({ api: async (path: string) => {
  asked.push(path)
  if (path === '/history/choices') return { areas: ['sales', 'buying', 'brand_new'], people: [{ id: 7, name: 'Mona' }] }
  return path.includes('before=5') ? { rows: [row(4, 'PO-1')], next: null } : path.includes('who=') ? { rows: [], next: 9 } : { rows: [row(5, 'PO-2')], next: 5 }
} }))
vi.mock('../branch', () => ({ useBranch: () => ({ branch: null, company: true, branches: [{ id: 1, name_ar: 'أ', name_en: 'Main' }, { id: 2, name_ar: 'ب', name_en: 'Salmiya' }] }) }))
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

it('shows the rows, the older ones on request, and narrows them', async () => {
  await i18n.changeLanguage('en')
  const el = document.body.appendChild(document.createElement('div')), root = createRoot(el)
  const wait = () => act(async () => { await new Promise((r) => setTimeout(r, 20)) })
  await act(async () => root.render(<QueryClientProvider client={new QueryClient()}><Activity /></QueryClientProvider>))
  await wait()
  for (const x of ['Purchase order approved', 'PO-2', 'Mona', 'Salmiya', 'Purchasing and suppliers']) expect(el.textContent).toContain(x)
  expect(el.textContent).not.toContain('brand_new')
  const older = () => [...el.querySelectorAll('button')].find((b) => b.textContent === i18n.t('hist.log.older'))
  await act(async () => older()!.click())
  await wait()
  expect(el.textContent).toContain('PO-1')
  expect(older()).toBeUndefined()
  const who = el.querySelector('select')!
  await act(async () => { who.value = '7'; who.dispatchEvent(new Event('change', { bubbles: true })) })
  await wait()
  expect(asked.at(-1)).toBe('/history?who=7')
  expect(el.textContent).toContain(i18n.t('hist.log.keepLooking'))      // nothing yet, and there is more to look in
  expect(older()).toBeDefined()
  await act(async () => root.unmount())
})
