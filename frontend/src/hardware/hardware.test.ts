import { describe, expect, it } from 'vitest'
import { barPath, bars, code128Values, symbology } from './barcode'
import { receiptBytes, toBitmap } from './escpos'
import { layout, tspl, zpl, DEFAULT_LABEL } from './label'
import { kilos, readWeight } from './scale'

const text = (b: Uint8Array) => Array.from(b, (x) => String.fromCharCode(x)).join('')
const picture = (w: number, h: number, black: (x: number, y: number) => boolean) => { const data = new Uint8ClampedArray(w * h * 4); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) data.set(black(x, y) ? [0, 0, 0, 255] : [255, 255, 255, 255], (y * w + x) * 4); return { width: w, height: h, data } }

describe('barcodes', () => {
  it('draws the well known examples', () => {
    // 4006381333931: the example of the EAN-13 standard, module by module
    expect(bars('4006381333931')).toBe('101' + '0001101' + '0100111' + '0101111' + '0111101' + '0001001' + '0110011' + '01010' + '1000010' + '1000010' + '1000010' + '1110100' + '1000010' + '1100110' + '101')
    expect(bars('96385074')).toHaveLength(67)
    expect(bars('036000291452')).toBe(bars('0036000291452'))            // a UPC-A is an EAN-13 beginning with zero
    expect(code128Values('PJJ123C')).toEqual([104, 48, 42, 42, 17, 18, 19, 35, 55, 106])
    expect(bars('AB12')).toHaveLength(11 * 6 + 13)
    expect(code128Values('123456')).toEqual([105, 12, 34, 56, (105 + 12 + 68 + 168) % 103, 106])
  })
  it('knows what cannot be a line barcode', () => {
    expect(symbology('4006381333932')).toBe('code128')                 // wrong check digit: not an EAN
    expect(symbology('منتج')).toBeNull(); expect(bars('')).toBeNull()
    expect(barPath('1101', 5)).toBe('M0 0h2v5h-2zM3 0h1v5h-1z')
  })
})

describe('receipts', () => {
  it('sends the picture in bands, then cuts', () => {
    const b = toBitmap(picture(10, 130, (x) => x === 0 || x === 9))
    expect([...b.data.slice(0, 2)]).toEqual([0x80, 0x40])
    const out = receiptBytes(b, { drawer: true })
    expect([...out.slice(0, 7)]).toEqual([0x1b, 0x40, 0x1b, 0x70, 0, 25, 250])
    expect([...out.slice(7, 15)]).toEqual([0x1d, 0x76, 0x30, 0, 2, 0, 128, 0])
    expect([...out.slice(15 + 256, 15 + 264)]).toEqual([0x1d, 0x76, 0x30, 0, 2, 0, 2, 0])
    expect([...out.slice(-4)]).toEqual([0x1d, 0x56, 66, 0])
    expect([...receiptBytes(b, { cut: false }).slice(-3)]).toEqual([0x1b, 0x64, 4])
  })
})

describe('labels', () => {
  const words = toBitmap(picture(8, 1, (x) => x < 4))
  it('speaks both languages', () => {
    const z = text(zpl(words, '6281007030014', 3, { ...DEFAULT_LABEL, language: 'zpl' }))
    expect(z).toContain('^GFA,1,1,1,F0^FS'); expect(z).toContain('^FD628100703001^FS'); expect(z).toContain('^PQ3^XZ')
    const s = text(tspl(words, '6281007030014', 2, DEFAULT_LABEL))
    expect(s).toContain('SIZE 40 mm,25 mm'); expect(s).toContain('BITMAP 0,0,1,1,0,\x0f\r\n'); expect(s).toContain('"EAN13"'); expect(s).toContain('PRINT 1,2')
  })
  it('never lets a code carry a command', () => {
    expect(text(zpl(words, 'A^XZ~JA', 1, { ...DEFAULT_LABEL, language: 'zpl' }))).toContain('^FDAXZJA^FS')
    expect(text(tspl(words, 'A"B', 1, DEFAULT_LABEL))).toContain('"AB"')
  })
  it('says when the bars are wider than the label', () => {
    expect(layout(DEFAULT_LABEL, '6281007030014').fits).toBe(true)
    expect(layout({ ...DEFAULT_LABEL, width_mm: 20 }, 'ABCDEFGHIJKLMNOPQRST').fits).toBe(false)
    expect(layout(DEFAULT_LABEL, '').kind).toBeNull()
  })
})

describe('scales', () => {
  it.each([['ST,GS,+  1.250kg', 1250, true], ['US,GS,+  1.250kg', 1250, false], ['S S      1.234 kg', 1234, true], ['S D      1.234 kg', 1234, false], ['\x02+000.455 kg\x03', 455, true], ['  780 g', 780, true], ['N   0,120 kg', 120, true]])('reads %s', (line, grams, stable) => {
    expect(readWeight(line)).toEqual({ grams, stable })
  })
  it('never guesses', () => { for (const x of ['', 'S I', 'S +', 'OL', 'ST,GS,-  0.100kg', '1.250', 'HELLO 5', '12.5 lb']) expect(readWeight(x)).toBeNull() })
  it('writes kilos', () => { expect([1250, 1000, 5, 0].map(kilos)).toEqual(['1.25', '1', '0.005', '0']) })
})
