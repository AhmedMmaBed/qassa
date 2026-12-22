import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

// On touch screens (the till tablet, phones), numeric fields — amounts, quantities, phone numbers, codes — open this
// on-screen number pad instead of the system keyboard, which covers half the screen. Mounted once at the root: it
// finds numeric inputs by their type/inputmode, so pages need no changes. Mouse/keyboard devices are left alone.

type Target = HTMLInputElement

const touchOnly = () => typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)').matches

function isNumeric(el: EventTarget | null): el is Target {
  if (!(el instanceof HTMLInputElement) || el.disabled || el.readOnly) return false
  if (el.dataset.numpad === 'off') return false
  const mode = (el.getAttribute('inputmode') || '').toLowerCase()
  return el.type === 'number' || el.type === 'tel' || ['numeric', 'decimal', 'tel'].includes(mode) || el.dataset.numpad === 'on'
}

function allowsDecimal(el: Target): boolean {
  const mode = (el.getAttribute('inputmode') || '').toLowerCase()
  if (mode === 'decimal') return true
  if (el.type !== 'number') return false
  const step = el.getAttribute('step')
  return step === 'any' || (!!step && !Number.isInteger(Number(step)))
}

// Write the value so React's onChange fires on a controlled input.
function commit(el: Target, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
  setter?.call(el, value)
  el.dispatchEvent(new Event('input', { bubbles: true }))
  el.dispatchEvent(new Event('change', { bubbles: true }))
}

function labelFor(el: Target): string {
  const byFor = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`)?.textContent : null
  return (el.getAttribute('aria-label') || byFor || el.closest('label')?.textContent || el.placeholder || '').trim()
}

export function NumPadHost() {
  const { t } = useTranslation()
  const [target, setTarget] = useState<Target | null>(null)
  const [value, setValue] = useState('')
  const [decimal, setDecimal] = useState(false)
  const [title, setTitle] = useState('')
  const savedMode = useRef<string | null>(null)

  useEffect(() => {
    // Suppress the system keyboard before focus lands, then open the pad on tap.
    const down = (e: PointerEvent) => {
      if (!touchOnly() || !isNumeric(e.target)) return
      const el = e.target
      if (el.getAttribute('inputmode') !== 'none') {
        el.dataset.numpadMode = el.getAttribute('inputmode') ?? ''
        el.setAttribute('inputmode', 'none')
      }
    }
    const click = (e: MouseEvent) => {
      if (!touchOnly() || !isNumeric(e.target)) return
      const el = e.target
      savedMode.current = el.dataset.numpadMode ?? null
      // decimal is judged from the field's original inputmode
      if (savedMode.current !== null) savedMode.current ? el.setAttribute('inputmode', savedMode.current) : el.removeAttribute('inputmode')
      setDecimal(allowsDecimal(el))
      el.setAttribute('inputmode', 'none')
      setTitle(labelFor(el))
      setValue(el.value)
      setTarget(el)
      el.blur()
    }
    document.addEventListener('pointerdown', down, true)
    document.addEventListener('click', click, true)
    return () => {
      document.removeEventListener('pointerdown', down, true)
      document.removeEventListener('click', click, true)
    }
  }, [])

  if (!target) return null

  const max = target.maxLength > 0 ? target.maxLength : undefined
  const press = (k: string) => {
    if (k === '⌫') return setValue(v => v.slice(0, -1))
    setValue(v => {
      if (max && v.length >= max) return v
      if (k === '.') return v.includes('.') ? v : (v || '0') + '.'
      return v + k
    })
  }
  const close = () => setTarget(null)
  const done = () => { commit(target, value.replace(/\.$/, '')); close() }

  const keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9', decimal ? '.' : '', '0', '⌫']
  return (
    <div className="numpad-backdrop" role="presentation" onClick={close}>
      <div className="numpad" role="dialog" aria-modal="true" aria-label={title || undefined} onClick={e => e.stopPropagation()}>
        {title && <div className="numpad-title">{title}</div>}
        <div className="numpad-display" dir="ltr">{value || '\u00a0'}</div>
        <div className="numpad-keys" dir="ltr">
          {keys.map((k, i) => k
            ? <button key={i} type="button" className="numpad-key" onClick={() => press(k)} aria-label={k === '⌫' ? 'Backspace' : k}>{k}</button>
            : <span key={i} />)}
        </div>
        <div className="numpad-actions">
          <button type="button" className="numpad-key" onClick={() => setValue('')}>{t('numpad.clear')}</button>
          <button type="button" className="numpad-key" onClick={close}>{t('numpad.close')}</button>
          <button type="button" className="numpad-key numpad-done" onClick={done}>{t('numpad.done')}</button>
        </div>
      </div>
    </div>
  )
}
