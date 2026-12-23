/** Product labels in the two languages label printers speak: ZPL (Zebra) and TSPL (TSC, Xprinter, Gprinter...). The words are sent
 *  as a picture, so Arabic is right; the barcode is drawn by the printer, so it is sharp. */
import { symbology } from './barcode'
import { toBitmap, type Bitmap } from './escpos'

export type LabelData = { name: string; price: string; code: string; note?: string }
export type LabelSetup = { language: 'zpl' | 'tspl'; dpi: 203 | 300; width_mm: number; height_mm: number; gap_mm: number }
export const DEFAULT_LABEL: LabelSetup = { language: 'tspl', dpi: 203, width_mm: 40, height_mm: 25, gap_mm: 2 }
const dots = (mm: number, dpi: number) => Math.round((mm * dpi) / 25.4)

/** Where things go: words above, the bars below them, the number under the bars. */
export function layout(s: LabelSetup, code: string) {
  const w = dots(s.width_mm, s.dpi) & ~7, h = dots(s.height_mm, s.dpi)
  const kind = code ? symbology(code) : null
  const words = kind ? Math.round(h * 0.52) : h
  const modules = kind === 'ean13' ? 95 : kind === 'ean8' ? 67 : /^(\d\d)+$/.test(code) ? 11 * (code.length / 2 + 2) + 13 : 11 * (code.length + 2) + 13
  const module = kind ? Math.max(1, Math.min(4, Math.floor((w - 16) / modules))) : 1
  return { w, h, words, kind, module, x: Math.max(0, Math.round((w - modules * module) / 2)), bar: Math.max(20, h - words - dots(4, s.dpi)), fits: !kind || modules * module <= w }
}

export async function drawWords(d: LabelData, w: number, h: number): Promise<Bitmap> {
  await document.fonts?.load('700 20px Alexandria', 'ا a').catch(() => undefined)
  const canvas = document.createElement('canvas')
  canvas.width = w; canvas.height = h
  const c = canvas.getContext('2d', { willReadFrequently: true })!
  c.fillStyle = '#fff'; c.fillRect(0, 0, w, h); c.fillStyle = '#000'; c.textAlign = 'center'
  const put = (text: string, size: number, bold: boolean, y: number) => {
    let n = size
    do { c.font = `${bold ? 700 : 400} ${n}px Alexandria, system-ui, sans-serif`; n-- } while (n > 9 && c.measureText(text).width > w - 8)
    c.direction = /[\u0600-\u06ff]/.test(text) ? 'rtl' : 'ltr'
    c.fillText(text, w / 2, y, w - 8)
  }
  const price = Math.round(h * 0.42), name = Math.round(h * 0.27)
  put(d.name, name, false, Math.round(h * 0.32))
  if (d.price) put(d.price, price, true, Math.round(h * 0.8))
  if (d.note) put(d.note, Math.round(h * 0.14), false, Math.round(h * 0.96))
  return toBitmap(c.getImageData(0, 0, w, h))
}

const clean = (v: string) => v.replace(/[\^~\\"\r\n]/g, '')       // the marks of either language, inside data, would be commands
const ascii = (s: string) => Uint8Array.from(s, (x) => x.charCodeAt(0) & 255)

export function zpl(words: Bitmap, code: string, copies: number, s: LabelSetup): Uint8Array {
  const l = layout(s, code), row = (words.width + 7) >> 3
  const hex = Array.from(words.data, (b) => b.toString(16).padStart(2, '0')).join('').toUpperCase()
  const bar = !l.kind ? '' : `^FO${l.x},${l.words}^BY${l.module}` + (l.kind === 'code128' ? `^BCN,${l.bar},Y,N,N,A` : l.kind === 'ean8' ? `^B8N,${l.bar},Y,N` : `^BEN,${l.bar},Y,N`)
    + `^FD${l.kind === 'ean13' ? code.padStart(13, '0').slice(0, 12) : l.kind === 'ean8' ? code.slice(0, 7) : clean(code)}^FS`
  return ascii(`^XA^PW${l.w}^LL${l.h}^LH0,0^FO0,0^GFA,${words.data.length},${words.data.length},${row},${hex}^FS${bar}^PQ${copies}^XZ\n`)
}

export function tspl(words: Bitmap, code: string, copies: number, s: LabelSetup): Uint8Array {
  const l = layout(s, code), row = (words.width + 7) >> 3
  const kind = l.kind === 'code128' ? '128' : l.kind === 'ean8' ? 'EAN8' : 'EAN13'
  const head = ascii(`SIZE ${s.width_mm} mm,${s.height_mm} mm\r\nGAP ${s.gap_mm} mm,0 mm\r\nDIRECTION 1\r\nCLS\r\nBITMAP 0,0,${row},${words.height},0,`)
  const pic = words.data.map((b) => ~b & 255)            // here a dot that is on stays white
  const bar = l.kind ? `BARCODE ${l.x},${l.words},"${kind}",${l.bar},1,0,${l.module},${l.module},"${l.kind === 'ean13' ? code.padStart(13, '0') : clean(code)}"\r\n` : ''
  const tail = ascii(`\r\n${bar}PRINT 1,${copies}\r\n`)
  const out = new Uint8Array(head.length + pic.length + tail.length)
  out.set(head); out.set(pic, head.length); out.set(tail, head.length + pic.length)
  return out
}

export async function labelBytes(d: LabelData, copies: number, s: LabelSetup): Promise<Uint8Array> {
  const l = layout(s, d.code)
  const words = await drawWords(d, l.w, l.words)
  return (s.language === 'zpl' ? zpl : tspl)(words, d.code, Math.min(Math.max(Math.floor(copies), 1), 999), s)
}
