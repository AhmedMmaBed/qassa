/** What a shop scale says over its cable. Most send a line of plain letters, again and again or when asked:
 *  "ST,GS,+  1.250kg" (CAS, A&D), "S S      1.250 kg" (Mettler Toledo), "+001.250 kg". Read here, never guessed: a line
 *  without a number and a unit is not a weight. */
export type Weight = { grams: number; stable: boolean }
export const COMMANDS: Record<string, string> = { '': '', W: 'W\r\n', S: 'S\r\n', SI: 'SI\r\n', ENQ: '\x05' }

export function readWeight(line: string): Weight | null {
  const s = line.replace(/[\x00-\x1f\x7f]/g, ' ').trim()
  if (/^S\s*[+\-IL]\s*$/.test(s) || /\bOL\b|OVER/i.test(s)) return null             // too heavy, too light, not ready
  const m = /([+-])?\s*(\d{1,6})(?:[.,](\d{1,4}))?\s*(kg|g)\b/i.exec(s)
  if (!m || m[1] === '-') return null
  const frac = (m[3] ?? '').padEnd(4, '0')
  const tenths = m[4].toLowerCase() === 'kg' ? Number(m[2]) * 10000 + Number(frac) : Number(m[2]) * 10 + Number(frac[0])
  if (tenths % 10 !== 0 && m[4].toLowerCase() === 'kg' && (m[3] ?? '').length > 3) return null       // finer than a gram: not a shop scale
  return { grams: Math.round(tenths / 10), stable: !/^(US|S\s+D|SD|M|\?)\b/i.test(s) }
}
/** 1250 -> "1.25", the way quantities are written in the cart. */
export const kilos = (grams: number) => { const s = `${Math.floor(grams / 1000)}.${String(grams % 1000).padStart(3, '0')}`; return s.replace(/\.?0+$/, '') || '0' }
