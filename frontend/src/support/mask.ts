/** What may stay readable in a picture sent to support. It works the safe way round: a text stays only when it is one of the system's own
 *  sentences, an amount, a date or a small number. Everything else is somebody's data (a name, a phone, a code) and is covered, also on
 *  pages that do not exist yet. */
import i18n from 'i18next'
import ar from '../i18n/ar.json'
import en from '../i18n/en.json'

const SIGNS = /^(?:\d|[×x%#/()+=:,.–—→←✕✓•·−-]| |ص|م|AM|PM|am|pm|د\.ك|KWD|KD)+$/
// a real date, a real time, an amount (up to 7 digits before the point, with its commas when it has more than 4). What is left must be too
// short for a phone or a code, however it is spaced
const D = '(?:0?[1-9]|[12]\\d|3[01])', M = '(?:0?[1-9]|1[0-2])', Y = '(?:19|20)\\d{2}'
const KNOWN = new RegExp(`(?<![\\d.,:/-])(?:${D}([/-])${M}\\1${Y}|${M}/${D}/${Y}|${Y}([/-])${M}\\2${D}|(?:[01]?\\d|2[0-3]):[0-5]\\d(?::[0-5]\\d)?|(?:\\d{1,3}|\\d,\\d{3}),\\d{3}(?:\\.\\d{1,3})?|\\d{1,4}\\.\\d{1,3})(?![\\d.:/-]|,\\d)`, 'g')

const tidy = (s: string) => s.replace(/[\u200e\u200f\u061c\u2066-\u2069]/g, '').replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660)).replace(/٫/g, '.').replace(/٬/g, ',').replace(/،/g, ',').replace(/\s+/g, ' ').trim()

const leaves = (o: object, at = ''): string[] => Object.entries(o).flatMap(([k, v]) => typeof v === 'string' ? [at + k] : v && typeof v === 'object' ? leaves(v, `${at}${k}.`) : [])
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

function numberLike(s: string) {
  if (!SIGNS.test(s)) return false
  const rest = s.replace(KNOWN, ' ')
  return !/\d{4}/.test(rest) && rest.replace(/\D/g, '').length <= 4
}

/** Made when a picture is taken, in the words this company sees (salon or shop). */
export function reader(): (text: string) => boolean {
  const own = new Set<string>()
  const withNumbers: RegExp[] = []
  for (const [lng, all] of [['ar', ar], ['en', en]] as const) for (const k of leaves(all)) {
    const s = tidy(i18n.t(k, { lng, skipInterpolation: true }).replace(/<\/?\w+ ?\/?>/g, ''))
    if (!s.includes('{{')) own.add(s)
    else if (/\p{L}{2}/u.test(s.replace(/\{\{.*?\}\}/g, ''))) withNumbers.push(new RegExp(`^${s.split(/\{\{.*?\}\}/).map(escape).join('(.{0,40}?)')}$`))
  }
  const seen = new Map<string, boolean>()
  return (text) => {
    const s = tidy(text)
    if (!s || /^F\d{1,2}$/.test(s)) return true      // F10, a key
    let ok = seen.get(s)
    if (ok === undefined) { ok = own.has(s) || numberLike(s) || withNumbers.some((r) => { const m = r.exec(s); return !!m && m.slice(1).every((v) => !v.trim() || numberLike(v.trim())) }); seen.set(s, ok) }
    return ok
  }
}

const COVER = 'color:transparent!important;-webkit-text-fill-color:transparent;background:#b9c2d0;border-radius:4px;text-shadow:none'
const BOX = 'background:#b9c2d0;border-radius:8px'

/** One number written over several elements, such as a code with a box for each digit: every piece is short, the whole is not. Only the
 *  nearest levels are looked at, and only when they hold nothing but digits: a code in pieces must not be
 *  further apart than that, nor share its element with words. */
function inPieces(n: Text) {
  if (!/^\s*\d{1,3}\s*$/.test(tidy(n.data))) return false
  let e = n.parentElement
  for (let up = 0; e && up < 3; up++, e = e.parentElement) if (/^[\d\s()+-]+$/.test(tidy(e.textContent ?? '')) && (e.textContent ?? '').replace(/\D/g, '').length > 3) return true
  return false
}

/** Text that the style sheet adds (::before, ::after), in the styles of the copy. */
export const coverStyles = (css: string, may: (text: string) => boolean) =>
  css.replace(/(content:\s*)(['"])((?:\\.|(?!\2).)*)\2+/g, (all, start: string, _q, text: string) => may(text.replace(/^["']|["']$/g, '')) || !/[\p{L}\d]/u.test(text) ? all : `${start}''`)

/** Covers a copy of the page before it is drawn. The page itself is never touched. */
export function cover(copy: Element, may: (text: string) => boolean) {
  const doc = copy.ownerDocument
  copy.querySelectorAll('img,canvas,video,iframe,object,embed,picture').forEach((e) => {
    const box = doc.createElement('span')
    box.className = e.getAttribute('class') ?? ''
    box.style.cssText = `${(e as HTMLElement).style.cssText};${BOX}`
    if (box.style.display === 'inline' || !box.style.display) box.style.display = 'inline-block'
    e.replaceWith(box)
  })
  copy.querySelectorAll('svg').forEach((e) => { if (!/(^| )icon( |$)/.test(e.getAttribute('class') ?? '')) { e.innerHTML = ''; (e as SVGElement).style.cssText += `;${BOX}` } })
  copy.querySelectorAll<HTMLElement>('[style*="url("]').forEach((e) => { e.style.backgroundImage = 'none' })      // a photo set as a background
  copy.querySelectorAll('input,textarea').forEach((e) => {
    if (/^(checkbox|radio|range|color)$/.test(e.getAttribute('type') ?? '')) return
    const typed = e.getAttribute('value') || e.textContent
    if (typed && e.getAttribute('type') !== 'password' && e.getAttribute('maxlength') !== '1' && may(typed)) return      // a quantity or an amount
    e.removeAttribute('value'); e.textContent = ''
    if (!may(e.getAttribute('placeholder') ?? '')) e.removeAttribute('placeholder')
    if (typed) (e as HTMLElement).style.cssText += ';background:#b9c2d0'
  })
  copy.querySelectorAll('option').forEach((e) => { if (!may(e.textContent ?? '')) e.textContent = '▒▒▒▒▒' })
  copy.querySelectorAll('[label]').forEach((e) => { if (!may(e.getAttribute('label') ?? '')) e.setAttribute('label', '▒▒▒▒▒') })
  const walk = doc.createTreeWalker(copy, 4 /* SHOW_TEXT */)
  const texts: Text[] = []
  while (walk.nextNode()) texts.push(walk.currentNode as Text)
  const pieces = new Set(texts.filter(inPieces))      // all of them before the first is changed
  for (const n of texts) {
    if (!n.parentElement || /^(option|style|textarea)$/i.test(n.parentElement.tagName)) continue
    if (may(n.data) && !pieces.has(n)) continue
    const parts = n.data.split(/( · |: |\n| \| )/)      // "Main branch · cashier": each part by itself
    const all = doc.createDocumentFragment()
    for (const p of parts) {
      if (may(p) && !pieces.has(n) || /^( · |: |\n| \| )$/.test(p)) { all.append(p); continue }
      const s = doc.createElement('span')
      s.style.cssText = COVER
      s.textContent = p.replace(/\S/g, 'x')      // not the letters themselves, even unseen
      all.append(s)
    }
    n.replaceWith(all)
  }
}
