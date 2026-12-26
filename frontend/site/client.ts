/** The little the marketing pages do in the browser: the contact form, picking a plan, the no-show calculator and
 *  remembering the language for the sign-in page and, in this tab only, how the visit began (src/leadSource.ts). No tracking. Everything else works without it. */
import '../src/styles/design.css'
import '../src/styles/site.css'
import './site.css'
import { leadSource, mergeVisit, readVisit, type Visit } from '../src/leadSource'

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T | null

document.addEventListener('click', (e) => {
  const el = (e.target as Element).closest<HTMLElement>('[data-plan],[data-lang],a[href="/login"]')
  if (!el) return
  if (el.dataset.plan) {
    const select = document.querySelector<HTMLSelectElement>('#lead [name=plan_code]')
    if (select) select.value = el.dataset.plan
  } else {
    try { localStorage.setItem('qassa.lang', el.dataset.lang ?? document.documentElement.lang) } catch { /* private mode */ }
  }
})

let visit = readVisit(location.search, document.referrer, location.hostname)
try {
  visit = mergeVisit(JSON.parse(sessionStorage.getItem('qassa.visit') ?? 'null') as Visit | null, visit)
  sessionStorage.setItem('qassa.visit', JSON.stringify(visit))
} catch { /* private mode: this page only */ }

const form = $<HTMLFormElement>('lead'), sent = $('sent'), error = $('lead-error')
if (form && sent && error) form.addEventListener('submit', async (e) => {
  e.preventDefault()
  const button = form.querySelector('button')!
  const data = Object.fromEntries(new FormData(form)) as Record<string, unknown>
  data.branches = Number(data.branches) || 1
  Object.assign(data, leadSource(visit, location.pathname))
  button.disabled = true
  error.hidden = true
  let code = 'network'
  try {
    const r = await fetch(form.action, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(data) })
    if (r.ok) { form.hidden = true; sent.hidden = false; sent.scrollIntoView({ block: 'center' }); return }
    code = ((await r.json().catch(() => ({}))) as { error?: { code?: string } }).error?.code ?? 'unknown'
  } catch { /* no connection */ } finally { button.disabled = false }
  error.textContent = form.dataset[code] ?? form.dataset.unknown ?? ''
  error.hidden = false
})

const box = $('calc-box')
if (box) {
  const num = (id: string) => Math.max(0, Number($<HTMLInputElement>(id)?.value.replace(/[^\d.]/g, '')) || 0)
  const show = (id: string, v: number) => { const o = $(id); if (o) o.textContent = `${v.toFixed(3).replace(/\B(?=(\d{3})+\.)/g, ',')} ${box.dataset.unit}` }
  box.addEventListener('input', () => {   // an estimate, not money that is posted anywhere
    const lost = num('c-shows') * num('c-ticket') * 4.33
    show('c-lost', lost)
    show('c-back', lost * Math.min(100, num('c-rate')) / 100)
  })
}
