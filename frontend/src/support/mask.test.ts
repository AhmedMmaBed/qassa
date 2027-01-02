import { expect, test, vi } from 'vitest'
import i18n from '../i18n'
import { setShopWords } from '../i18n/words'
import { coverStyles, reader } from './mask'

vi.hoisted(() => { vi.stubGlobal('document', { documentElement: {} }) })      // i18n sets the page's direction

const may = reader()

test('people and codes are never readable', () => {
  for (const s of ['نورة سالم العنزي', 'Ahmad Testname', '55512345', '5551 2345', '+965 5551 2345', '555-12345', '٥٥٥١٢٣٤٥', '\u200e55512345\u200f', '555 123 45', '12 34 56 78', '55 51 23 45', '(555) 12345', '555,12345', '555.12345',
    '1234', '482913', '482 913', '4829-1375', 'a@b.com', 'INV-HAW-000012', 'GC-8K2P-77QX', '288010112345', 'عميل: نورة', 'شقة 12', '55512345.000', '555 / 123 / 45', '1 2 3 4 5 6 7 8', '555:123:45',
    '55-12-3456', '5551-23-45', '55/51/2345', '12,345,678', '55,512,345', '965,555,123,45', '555123.45', '55:12:34']) expect(may(s), s).toBe(false)
})

test('the words of the system, amounts and dates stay', () => {
  for (const s of ['', ' ', '0.450 د.ك', '٠٫٤٥٠ د.ك', '12,345.678 KWD', '-5.000', '60', '100%', '× 3', '02/01/2027', '٢٠٢٧/٠١/٠٢، ٢:٠٥ ص', '2027-01-02', '14:05', '—', '−', '+', 'F10']) expect(may(s), s).toBe(true)
  for (const k of ['nav.pos', 'help.title', 'pos.discount', 'errors.no_open_session', 'inv.number']) for (const lng of ['ar', 'en']) expect(may(i18n.t(k, { lng })), k).toBe(true)
})

test('a sentence with a place for data stays only when the data is a number', () => {
  const [k, v] = ['crm.openInvoices', 'n']
  expect(may(i18n.t(k, { lng: 'ar', [v]: 3 }))).toBe(true)
  for (const x of ['نورة', '55512345', '1234']) expect(may(i18n.t(k, { lng: 'ar', [v]: x })), x).toBe(false)
  expect(may(i18n.t('gift.for', { lng: 'ar', name: 'نورة' }))).toBe(false)
})

test('a shop reads its own words', () => {
  setShopWords(true)
  const shop = reader()
  const all = (o: object): string[] => Object.values(o).flatMap((v) => typeof v === 'string' ? [v] : all(v))
  const salon = all(i18n.getResourceBundle('ar', 'translation')).find((s) => s.includes('صالون') && !s.includes('{{') && !s.includes('<'))!
  expect(shop(salon.replace(/صالون/g, 'محل'))).toBe(true)
  setShopWords(false)
})

test('text that a style adds is covered unless it is ours', () => {
  const ours = i18n.t('nav.pos', { lng: 'en' })
  expect(coverStyles(`content: '"Ahmad Testname"'; color: red;`, may)).toBe(`content: ''; color: red;`)
  expect(coverStyles(`content: "55512345";`, may)).toBe(`content: '';`)
  for (const s of [`content: '"${ours}"';`, `content: '"→"';`, `content: '""';`]) expect(coverStyles(s, may)).toBe(s)
})
