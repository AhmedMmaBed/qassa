import { describe, expect, it } from 'vitest'
import { fromFils, toFils } from '../money'
import { refundDue, refundBody } from '../refund'
import { cashBack, cashExtra, roundCash, roundingOf, type Paid } from './rounding'

const cash = (amount: string) => ({ method: 'cash', amount })
const paid = (direction: string, amount: string, rounding = '0.000', method = 'cash'): Paid => ({ direction, amount, rounding, method })

describe('cash to the nearest 5 fils', () => {
  it('every ending', () => {
    const ends = ['1.000', '1.001', '1.002', '1.003', '1.004', '1.005', '1.006', '1.007', '1.008', '1.009'].map((v) => roundCash([cash(v)], toFils(v), true)[0].amount)
    expect(ends).toEqual(['1.000', '1.000', '1.000', '1.005', '1.005', '1.005', '1.005', '1.005', '1.010', '1.010'])
    expect(roundCash([cash('1.003')], 1003n, true)).toEqual([{ method: 'cash', amount: '1.005', rounding: '0.002' }])
    expect(roundCash([cash('1.001')], 1001n, true)[0].rounding).toBe('-0.001')
  })
  it('only when switched on, only cash, only when it finishes the invoice', () => {
    expect(roundCash([cash('1.003')], 1003n, false)).toEqual([cash('1.003')])
    expect(roundCash([cash('1.003')], 1003n)).toEqual([cash('1.003')])
    expect(roundCash([cash('1.003')], 2000n, true)).toEqual([cash('1.003')])
    expect(roundCash([{ method: 'knet', amount: '1.003' }], 1003n, true)[0].amount).toBe('1.003')
    expect(cashExtra([cash('0.002')], 2n, true)).toBe(0n)
    expect(roundCash([{ method: 'knet', amount: '3.000' }, cash('2.003')], 5003n, true).map((r) => r.amount)).toEqual(['3.000', '2.005'])
    expect(roundCash([cash('1.001'), cash('2.002')], 3003n, true).map((r) => r.amount)).toEqual(['1.001', '2.004'])      // rounded once
  })
  it('goes back as it came, in one return or in several', () => {
    const pay = [paid('in', '1.000', '-0.002')]
    const due = refundDue('0.000', 1002n, pay)
    expect(due.byHand).toBe(1002n)
    expect(refundBody('cash', '1.002', due)).toMatchObject({ method: 'cash', amount: '1.002' })
    expect(cashBack(pay, 1002n, '0.000', false)).toBe(1000n)                    // switched off since: this sale was rounded
    const part = cashBack([paid('in', '1.005', '0.002')], 501n, '0.000', true)
    expect(part).toBe(500n)
    expect(cashBack([paid('in', '1.005', '0.002'), paid('out', '0.500', '-0.001')], 502n, '0.000', true)).toBe(505n)
    expect(cashBack([paid('in', '1.000', '-0.002'), paid('out', '1.000')], 2n, '0.000', true)).toBe(0n)
  })
  it('a card sale given back in cash, and a company that does not round', () => {
    expect(cashBack([paid('in', '2.004', '0.000', 'knet')], 2004n, '0.000', true)).toBe(2005n)
    expect(cashBack([paid('in', '2.004', '0.000', 'knet')], 2004n, '0.000', false)).toBe(2004n)
    expect(cashBack([paid('in', '1.003')], 1003n, '0.000', true)).toBe(1003n)      // paid exactly, before the switch
  })
  it('what a receipt shows', () => {
    expect(fromFils(roundingOf([paid('in', '1.005', '0.002')]))).toBe('0.002')
    expect(roundingOf([paid('in', '1.005', '0.002'), paid('out', '1.005', '0.002')])).toBe(2n)
  })
})
