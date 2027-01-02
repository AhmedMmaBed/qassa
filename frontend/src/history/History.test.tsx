// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it, vi } from 'vitest'
import '../i18n'
import i18n from 'i18next'
import { HistoryButton, HistoryList, type HistoryRow } from './History'

const may = vi.hoisted(() => ({ see: true }))
vi.mock('../auth', () => ({ useAuth: () => ({ can: (p: string) => p === 'audit.view' && may.see }) }))
;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const draw = async (node: React.ReactNode, lang = 'en') => {
  await i18n.changeLanguage(lang)
  const el = document.body.appendChild(document.createElement('div')), root = createRoot(el)
  await act(async () => root.render(node))
  const text = el.textContent ?? ''
  await act(async () => root.unmount())
  return text
}
const row = (x: Partial<HistoryRow>): HistoryRow => ({ id: 1, at: '2026-12-31T21:30:00Z', action: 'pos.invoice.issued', who: { kind: 'person', name: 'Mona' }, details: [], reason: '', from_record: false, ...x })

it('says who did what, and when in Kuwait', async () => {
  const text = await draw(<HistoryList rows={[row({ details: [{ field: 'total', type: 'money', value: '4.000' }, { field: 'credit', type: 'flag', value: 'true' }], reason: 'asked' })]} />)
  for (const x of ['Invoice issued', 'Mona', '1 Jan 2027', '00:30', 'Total', '4.000', 'On credit', 'asked']) expect(text).toContain(x)
  expect(text).not.toContain('true')
})

it('never shows a code: not of an action, a field or a choice', async () => {
  for (const lang of ['ar', 'en']) {
    const text = await draw(<HistoryList rows={[row({ action: 'other' }), row({ id: 2, action: 'stock.brand_new', details: [{ field: 'inner_key', type: 'text', value: 'x-9' }, { field: 'method', type: 'choice', value: 'new_way' }] })]} />, lang)
    expect(text.split(i18n.t('hist.a.other')).length).toBe(3)
    for (const x of ['brand_new', 'inner_key', 'x-9', 'new_way', 'hist.']) expect(text).not.toContain(x)
  }
})

it('names the platform as the platform, and marks what is not from the log', async () => {
  const text = await draw(<HistoryList rows={[row({ who: { kind: 'support', name: '' } }), row({ id: null, who: { kind: 'auto', name: '' }, from_record: true })]} />)
  for (const k of ['hist.who.support', 'hist.who.auto', 'hist.fromRecord']) expect(text).toContain(i18n.t(k))
})

it('is offered only to whoever may read the log', async () => {
  expect(await draw(<HistoryButton kind="invoice" id={1} />)).toBe(i18n.t('hist.title'))
  may.see = false
  expect(await draw(<HistoryButton kind="invoice" id={1} />)).toBe('')
})
