/** Barcodes as bars (1) and spaces (0): EAN-13, EAN-8, UPC-A and Code 128. For the screen and the browser's print window;
 *  label printers draw their own from the number. */
import { validGs1 } from '../offline/retail'

const L = ['0001101', '0011001', '0010011', '0111101', '0100011', '0110001', '0101111', '0111011', '0110111', '0001011']
const FIRST = ['LLLLLL', 'LLGLGG', 'LLGGLG', 'LLGGGL', 'LGLLGG', 'LGGLLG', 'LGGGLL', 'LGLGLG', 'LGLGGL', 'LGGLGL']
const R = (d: string) => L[Number(d)].replace(/./g, (x) => (x === '0' ? '1' : '0'))
const G = (d: string) => [...R(d)].reverse().join('')

function ean13(code: string) {
  const kinds = FIRST[Number(code[0])]
  return '101' + [...code.slice(1, 7)].map((d, i) => (kinds[i] === 'L' ? L[Number(d)] : G(d))).join('') + '01010' + [...code.slice(7)].map(R).join('') + '101'
}
const ean8 = (code: string) => '101' + [...code.slice(0, 4)].map((d) => L[Number(d)]).join('') + '01010' + [...code.slice(4)].map(R).join('') + '101'

// widths of the bars and spaces of the 107 characters of Code 128
const W = ('212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 '
  + '112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 '
  + '122411 142112 142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112').split(' ')

/** The characters of a Code 128: pairs of digits when it is all digits and even, otherwise letter by letter. */
export function code128Values(text: string): number[] {
  const pairs = /^(\d\d)+$/.test(text)
  const v = pairs ? [105, ...text.match(/\d\d/g)!.map(Number)] : [104, ...[...text].map((c) => c.charCodeAt(0) - 32)]
  return [...v, v.reduce((a, x, i) => a + x * Math.max(i, 1), 0) % 103, 106]
}
const code128 = (text: string) => code128Values(text).map((v) => [...W[v]].map((n, i) => (i % 2 ? '0' : '1').repeat(Number(n))).join('')).join('')

export type Symbology = 'ean13' | 'ean8' | 'code128'
export function symbology(code: string): Symbology | null {
  if (validGs1(code)) return code.length === 8 ? 'ean8' : 'ean13'
  return /^[\x20-\x7e]{1,40}$/.test(code) ? 'code128' : null
}
/** The bars of a code, or null for one that cannot be a line barcode (Arabic letters). A UPC-A is an EAN-13 with a zero before it. */
export function bars(code: string): string | null {
  const s = symbology(code)
  return s === 'ean13' ? ean13(code.padStart(13, '0')) : s === 'ean8' ? ean8(code) : s === 'code128' ? code128(code) : null
}
/** The bars as one svg path, a unit a module. */
export function barPath(b: string, height: number): string {
  let d = ''
  for (const m of b.matchAll(/1+/g)) d += `M${m.index} 0h${m[0].length}v${height}h-${m[0].length}z`
  return d
}
