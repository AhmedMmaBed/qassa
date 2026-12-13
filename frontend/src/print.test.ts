// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { receiptRows } from './print'

describe('receiptRows', () => {
  it('turns the on-screen receipt into rows for the tablet printer', () => {
    document.body.innerHTML = `<div id="receipt">
      <div class="rc"><b>My Kids</b><div>حولي</div><div class="cap">INV-1 · 10:00</div></div><hr />
      <div class="r"><span>قص شعر أطفال<span class="cap muted"> · منى</span></span><span class="money">4.500 د.ك</span></div>
      <hr /><div class="r"><b>المطلوب</b><b class="money">4.500 د.ك</b></div>
      <div class="rc cap">نورتونا</div></div>`
    expect(receiptRows(document.getElementById('receipt')!)).toEqual([
      { k: 'c', t: 'My Kids', b: true, s: false }, { k: 'c', t: 'حولي', b: false, s: false }, { k: 'c', t: 'INV-1 · 10:00', b: false, s: true },
      { k: 'hr' },
      { k: 'r', l: 'قص شعر أطفال · منى', r: '4.500 د.ك', b: false, s: false },
      { k: 'hr' },
      { k: 'r', l: 'المطلوب', r: '4.500 د.ك', b: true, s: false },
      { k: 'c', t: 'نورتونا', s: true },
    ])
  })
})
