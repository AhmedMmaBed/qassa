// @vitest-environment jsdom
import { act, createElement, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { expect, it } from 'vitest'
import { acceptArabicDigits, latinDigits } from './digits'

it('reads Arabic and Persian digits and separators', () => {
  expect(latinDigits('١٢٫٥٠٠')).toBe('12.500')
  expect(latinDigits('١٬٢٥٠٫٧٥٠')).toBe('1250.750')
  expect(latinDigits('۱۲')).toBe('12')
  expect(latinDigits('12.500')).toBe('12.500')
})

it('a React money field receives the converted amount, a text field keeps what was typed', () => {
  (globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true
  acceptArabicDigits(document)
  const seen: string[] = []
  function F() {
    const [v, set] = useState('')
    return createElement('div', null,
      createElement('input', { id: 'm', inputMode: 'decimal', value: v, onChange: (e: { target: { value: string } }) => { seen.push(e.target.value); set(e.target.value) } }),
      createElement('input', { id: 't', defaultValue: '' }))
  }
  const host = document.body.appendChild(document.createElement('div'))
  act(() => createRoot(host).render(createElement(F)))
  const type = (id: string, v: string) => {
    const el = document.getElementById(id) as HTMLInputElement
    if (id === 'm') Object.defineProperty(el, 'inputMode', { value: 'decimal' })   // jsdom does not reflect inputmode
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(el, v)
    act(() => { el.dispatchEvent(new Event('input', { bubbles: true })) })
    return el.value
  }
  expect(type('m', '٣٫٢٥٠')).toBe('3.250')
  expect(seen).toEqual(['3.250'])
  expect(type('t', 'شقة ٣')).toBe('شقة ٣')
})
