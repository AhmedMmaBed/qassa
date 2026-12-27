import { describe, expect, it } from 'vitest'
import { refundBody, refundDue, suggested } from './refund'

const paid = (method: string, amount: string, direction = 'in') => ({ method, direction, amount })
const sent = (method: string, amount: string) => ({ method, amount, reference: '' })

describe('refund of a return', () => {
  it('fills in what was paid, and never sends an empty amount silently', () => {
    const due = refundDue('0.000', 10000n, [paid('cash', '10.000'), paid('knet', '10.000')])
    expect(suggested('cash', due)).toBe('10.000')
    expect(refundBody('cash', '10.000', due)).toEqual(sent('cash', '10.000'))
    expect(refundBody('cash', '4', due)).toEqual(sent('cash', '4.000'))
    for (const x of ['', '0', '-1', 'x']) expect(refundBody('cash', x, due)).toBe('missing')
    expect(refundBody('', '10.000', due)).toBe('missing')
    expect(refundBody('none', '', due)).toBeNull()
  })
  it('gives nothing back on what was never paid', () => {
    expect(refundBody('cash', '', refundDue('20.000', 5000n, []))).toBeNull()
    expect(suggested('cash', refundDue('2.000', 5000n, [paid('cash', '18.000')]))).toBe('3.000')
  })
  it('keeps the gift card part out of the drawer', () => {
    const mixed = refundDue('0.000', 20000n, [paid('gift', '15.000'), paid('cash', '5.000')])
    expect(suggested('cash', mixed)).toBe('5.000')
    expect(refundBody('cash', '5.000', mixed)).toEqual(sent('cash', '20.000'))
    expect(refundBody('none', '', mixed)).toEqual(sent('gift', '15.000'))
    expect(refundBody('cash', '', refundDue('0.000', 3000n, [paid('gift', '15.000')]))).toEqual(sent('gift', '3.000'))
  })
  it('leaves an earlier debt to its own button, which offers all of it', () => {
    const pays = [paid('cash', '20.000')]
    expect(suggested('cash', refundDue('-10.000', 4000n, pays))).toBe('4.000')
    expect(suggested('cash', refundDue('-10.000', 0n, pays))).toBe('10.000')
    expect(refundDue('0.000', 0n, pays).now).toBe(0n)
  })
})
