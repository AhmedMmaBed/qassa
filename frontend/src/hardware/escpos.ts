/** Receipts as ESC/POS. The text is drawn as a picture first, so Arabic prints right whatever letters the printer knows. */
import type { Row } from '../print'

const DOTS = { 58: 384, 80: 576 } as const
export type Bitmap = { width: number; height: number; data: Uint8Array }       // one bit a dot, rows of whole bytes, 1 = black

/** Dark dots of a canvas picture. Rows are padded to whole bytes, as every printer language wants. */
export function toBitmap(px: { width: number; height: number; data: Uint8ClampedArray | Uint8Array }): Bitmap {
  const row = (px.width + 7) >> 3
  const data = new Uint8Array(row * px.height)
  for (let y = 0; y < px.height; y++) for (let x = 0; x < px.width; x++) {
    const i = (y * px.width + x) * 4
    if (px.data[i + 3] > 127 && px.data[i] * 299 + px.data[i + 1] * 587 + px.data[i + 2] * 114 < 140000) data[y * row + (x >> 3)] |= 0x80 >> (x & 7)
  }
  return { width: px.width, height: px.height, data }
}

const FONT = 'Alexandria, system-ui, sans-serif'
const rtl = (s: string) => /[\u0600-\u06ff]/.test(s)

export async function drawRows(rows: Row[], paper: 58 | 80, side: 'rtl' | 'ltr'): Promise<Bitmap> {
  const w = DOTS[paper], base = paper === 58 ? 20 : 25, pad = 6
  await Promise.all([document.fonts?.load(`400 ${base}px Alexandria`, 'ا a'), document.fonts?.load(`700 ${base}px Alexandria`, 'ا a')]).catch(() => undefined)
  const canvas = document.createElement('canvas')
  const c = canvas.getContext('2d', { willReadFrequently: true })!
  const set = (size: number, bold?: boolean) => { c.font = `${bold ? 700 : 400} ${size}px ${FONT}` }
  const wrap = (s: string, max: number) => {
    const out: string[] = []
    let line = ''
    for (const word of s.split(' ')) { const next = line ? `${line} ${word}` : word; if (line && c.measureText(next).width > max) { out.push(line); line = word } else line = next }
    return [...out, line]
  }
  type Op = { y: number; f: (y: number) => void }
  const ops: Op[] = []
  let y = pad
  for (const r of rows) {
    if (r.k === 'hr') { const at = y; ops.push({ y: at, f: (v) => { for (let x = pad; x < w - pad; x += 10) c.fillRect(x, v + 6, 5, 2) } }); y += 16; continue }
    const size = r.s ? Math.round(base * 0.8) : r.k === 'c' && r.b ? Math.round(base * 1.1) : base, step = Math.round(size * 1.45)
    set(size, r.b)
    if (r.k === 'r') {
      const right = r.r ?? '', rw = c.measureText(right).width
      const lines = wrap(r.l ?? '', w - 2 * pad - rw - 14)
      ops.push({ y, f: (v) => {
        set(size, r.b)
        lines.forEach((t, i) => { c.direction = rtl(t) ? 'rtl' : 'ltr'; c.textAlign = side === 'rtl' ? 'right' : 'left'; c.fillText(t, side === 'rtl' ? w - pad : pad, v + i * step + size) })
        c.direction = rtl(right) ? 'rtl' : 'ltr'; c.textAlign = side === 'rtl' ? 'left' : 'right'; c.fillText(right, side === 'rtl' ? pad : w - pad, v + size)
      } })
      y += lines.length * step
    } else {
      const lines = wrap(r.t ?? '', w - 2 * pad)
      ops.push({ y, f: (v) => { set(size, r.b); lines.forEach((t, i) => { c.direction = rtl(t) ? 'rtl' : 'ltr'; c.textAlign = 'center'; c.fillText(t, w / 2, v + i * step + size) }) } })
      y += lines.length * step
    }
  }
  canvas.width = w; canvas.height = y + pad
  c.fillStyle = '#fff'; c.fillRect(0, 0, w, canvas.height); c.fillStyle = '#000'
  for (const o of ops) o.f(o.y)
  return toBitmap(c.getImageData(0, 0, w, canvas.height))
}

const join = (parts: (Uint8Array | number[])[]) => { const out = new Uint8Array(parts.reduce((a, p) => a + p.length, 0)); let at = 0; for (const p of parts) { out.set(p, at); at += p.length } return out }

/** GS v 0 in bands: a small printer has little memory. Then feed and cut. */
export function receiptBytes(b: Bitmap, o: { cut?: boolean; drawer?: boolean } = {}): Uint8Array {
  const row = (b.width + 7) >> 3, parts: (Uint8Array | number[])[] = [[0x1b, 0x40]]
  if (o.drawer) parts.push(DRAWER)
  for (let top = 0; top < b.height; top += 128) {
    const n = Math.min(128, b.height - top)
    parts.push([0x1d, 0x76, 0x30, 0, row & 255, row >> 8, n & 255, n >> 8], b.data.subarray(top * row, (top + n) * row))
  }
  parts.push([0x1b, 0x64, 4])
  if (o.cut !== false) parts.push([0x1d, 0x56, 66, 0])
  return join(parts)
}

/** ESC p: the pulse on pin 2 that opens a cash drawer plugged into the printer. */
export const DRAWER = [0x1b, 0x70, 0, 25, 250]
