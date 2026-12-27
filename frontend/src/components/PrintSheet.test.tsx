// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, expect, it, vi } from 'vitest'
import '../i18n'
import i18n from 'i18next'
import { PrintSheet } from './PrintSheet'

vi.mock('../auth', () => ({ useAuth: () => ({ me: { full_name: 'منى' } }) }))
vi.mock('../pages/Org', () => ({ useOrg: () => ({ data: { legal_entities: [{ name_ar: 'شركة: أ/ب', name_en: '', commercial_registration: '123' }] } }) }))
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
afterEach(() => { delete window.QassaPrinter })

const mount = async () => {
  await i18n.changeLanguage('ar')
  const el = document.body.appendChild(document.createElement('div')), root = createRoot(el)
  await act(async () => root.render(<PrintSheet title="قائمة الدخل" period={'\u20662026\u2069'} note="مسودة"><p>المحتوى</p></PrintSheet>))
  return { el, root }
}

it('prints one sheet with the company, period and note, then puts the page back', async () => {
  document.title = 'Qassa'
  let seen = '', name = ''
  window.print = vi.fn(() => { seen = document.querySelector('body.sheet-on > .sheet')?.textContent ?? ''; name = document.title })
  const { el, root } = await mount()
  await act(async () => el.querySelector('button')!.click())
  expect(window.print).toHaveBeenCalledTimes(1)
  for (const x of ['شركة: أ/ب', '123', 'قائمة الدخل', '2026', 'المحتوى', 'مسودة', 'منى']) expect(seen).toContain(x)
  expect(name).toBe('قائمة الدخل 2026 شركة- أ-ب')          // safe as a file name
  await act(async () => { window.dispatchEvent(new Event('afterprint')) })
  expect(document.querySelector('.sheet')).toBeNull()
  expect(document.body.className).toBe('')
  expect(document.title).toBe('Qassa')
  await act(async () => root.unmount())
})

it('is not offered inside the till app', async () => {
  window.QassaPrinter = { postMessage: () => undefined }
  const { el } = await mount()
  expect(el.querySelector('button')).toBeNull()
})
