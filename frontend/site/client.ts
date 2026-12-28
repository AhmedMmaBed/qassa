/** What the public pages do in the browser: menus, tabs, the request form, the no-show calculator, and remembering the
 *  language and, in this tab only, how the visit began (src/leadSource.ts). Pages read fine without any of it. */
import './site.css'
import { leadSource, mergeVisit, readVisit, type Visit } from '../src/leadSource'

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T | null
const all = <T extends Element>(q: string, el: ParentNode = document) => [...el.querySelectorAll<T>(q)]
const store = <T>(f: () => T): T | undefined => { try { return f() } catch { return undefined } }   // private mode
const lang = document.documentElement.lang

/* ---------- events ---------- */
type Props = Record<string, string>
const script = document.querySelector<HTMLMetaElement>('meta[name=kuw1-analytics]')?.content
let loaded = false
function load() {
  if (loaded || !script) return
  loaded = true
  document.head.append(Object.assign(document.createElement('script'), { src: script, async: true }))
}
/** Names and page facts only: never what someone typed. Leaves the page only if a provider is set up and the visitor agreed. */
function track(event: string, props: Props = {}) {
  const detail = { event, lang, page: location.pathname, ...props }
  document.dispatchEvent(new CustomEvent('kuw1:track', { detail }))
  if (loaded) ((window as unknown as { dataLayer?: object[] }).dataLayer ??= []).push(detail)
}
if (script) {
  const choice = store(() => localStorage.getItem('kuw1.consent'))
  if (choice === 'yes') load()
  else if (!choice) {
    const ar = lang === 'ar', bar = document.createElement('div')
    bar.className = 'consent'
    bar.setAttribute('role', 'region')
    bar.setAttribute('aria-label', ar ? 'قياس الزيارات' : 'Visit statistics')
    bar.innerHTML = `<p>${ar ? 'هل تسمح لنا بقياس زيارتك لتحسين الموقع؟' : 'May we measure your visit to improve this site?'} <a href="/privacy">${ar ? 'سياسة الخصوصية' : 'Privacy policy'}</a></p><button class="btn sm line" data-c="no">${ar ? 'لا' : 'No'}</button><button class="btn sm line" data-c="yes">${ar ? 'نعم' : 'Yes'}</button>`
    bar.addEventListener('click', (e) => {
      const c = (e.target as HTMLElement).dataset.c
      if (!c) return
      store(() => localStorage.setItem('kuw1.consent', c))
      bar.remove()
      if (c === 'yes') load()
    })
    document.body.append(bar)
  }
}
const main = $('main')
if (main?.dataset.view) track(main.dataset.view, main.dataset.item ? { item: main.dataset.item } : {})

document.addEventListener('click', (e) => {
  const el = (e.target as Element).closest<HTMLElement>('a,button')
  if (!el) return
  if (el.dataset.track) track(el.dataset.track)
  if (el.dataset.plan) {
    const select = document.querySelector<HTMLSelectElement>('#lead [name=plan_code]')
    if (select) select.value = el.dataset.plan
    track('select_plan', { plan: el.dataset.plan })
  }
  const href = el.getAttribute('href') ?? ''
  if (href.startsWith('https://wa.me/')) track('click_whatsapp')
  if (el.dataset.lang || href === '/login') store(() => localStorage.setItem('qassa.lang', el.dataset.lang ?? lang))
})

/* the WhatsApp message names the page's product */
const about = main?.dataset.wa
if (about) for (const a of all<HTMLAnchorElement>('a[href^="https://wa.me/"]')) {
  const brand = about.startsWith('KUW1') ? about : `KUW1: ${about}`
  a.href = `${a.origin}${a.pathname}?text=${encodeURIComponent(lang === 'ar' ? `مرحبًا، أرغب في معرفة المزيد عن ${brand}` : `Hello, I would like to learn more about ${brand}`)}`
}

/* ---------- menus ---------- */
const burger = $('burger'), nav = $('nav'), menus = all<HTMLDetailsElement>('details.mm')
const closeAll = () => menus.forEach((m) => { m.open = false })
const setNav = (on: boolean) => { nav?.classList.toggle('open', on); burger?.setAttribute('aria-expanded', String(on)) }
burger?.addEventListener('click', () => setNav(burger.getAttribute('aria-expanded') !== 'true'))
document.addEventListener('click', (e) => { if (!(e.target as Element).closest('details.mm')) closeAll() })
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return
  const open = menus.find((m) => m.open)
  if (open) { open.open = false; open.querySelector('summary')?.focus() } else if (nav?.classList.contains('open')) { setNav(false); burger?.focus() }
})
for (const m of menus) {
  m.addEventListener('toggle', () => { if (m.open) menus.forEach((o) => { if (o !== m) o.open = false }) })   // browsers without <details name>
  m.addEventListener('focusout', (e) => { if (matchMedia('(min-width: 1080px)').matches && e.relatedTarget && !m.contains(e.relatedTarget as Node)) m.open = false })
}

/* ---------- product tabs ---------- */
for (const box of all<HTMLElement>('[data-tabs]')) {
  const down = document.dir === 'rtl' ? -1 : 1   // the side is flipped below
  const tabs = all<HTMLButtonElement>('[role=tab]', box), panels = all<HTMLElement>('[role=tabpanel]', box)
  const show = (i: number, focus = false) => {
    tabs.forEach((t, j) => { t.setAttribute('aria-selected', String(i === j)); t.tabIndex = i === j ? 0 : -1 })
    panels.forEach((p, j) => { p.hidden = i !== j })
    if (focus) tabs[i].focus()
  }
  tabs.forEach((t, i) => {
    t.addEventListener('click', () => show(i))
    t.addEventListener('keydown', (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1, ...(box.dataset.tabs === 'v' ? { ArrowDown: down, ArrowUp: -down } : {}) }[e.key]
      const to = step ? (i + step * (document.dir === 'rtl' ? -1 : 1) + tabs.length) % tabs.length : e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : -1
      if (to >= 0) { e.preventDefault(); show(to, true) }
    })
  })
  show(0)
}

/* the sale's path draws itself once, when it comes into view */
const reveal = all<HTMLElement>('[data-reveal]')
if (reveal.length && 'IntersectionObserver' in window && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('go'); io.unobserve(e.target) } }), { threshold: 0.25 })
  reveal.forEach((r) => { r.classList.add('wait'); io.observe(r) })
}

/* ---------- the cash drawer: a picture for each step, a film between two ---------- */
for (const box of all<HTMLElement>('[data-drawer]')) {
  const sums = box.dataset.drawer!.split(' ').map((s) => s.split(',').map(Number)), out = all<HTMLElement>('[data-sum]', box)
  const stills = all<HTMLElement>('.film img', box), films = all<HTMLVideoElement>('video', box), texts = all<HTMLElement>('.tell li', box), buttons = all<HTMLButtonElement>('.go button', box)
  const calm = matchMedia('(prefers-reduced-motion: reduce)')
  let run = 0
  const put = (v: number[]) => out.forEach((o, i) => { o.textContent = o.textContent!.replace(/[\d,]+\.\d{3}/, v[i].toFixed(3)) })
  const rest = (i: number, focus: boolean) => {   // the state at the end of a step
    cancelAnimationFrame(run)
    const free = document.activeElement === document.body || box.contains(document.activeElement)   // do not take focus from someone who moved on
    stills.forEach((s, j) => s.classList.toggle('on', i === j))
    films.forEach((f) => { f.classList.remove('on'); f.pause() })
    texts.forEach((t, j) => { t.hidden = i !== j })
    buttons.forEach((b, j) => { b.hidden = i !== j; b.disabled = false })
    put(sums[i])
    if (focus && free) buttons[i].focus({ preventScroll: true })
  }
  const play = (i: number) => {
    const film = films[i - 1], from = sums[i - 1], to = sums[i]
    if (calm.matches || !film.src && !film.childElementCount) { rest(i, true); return }
    let over = false
    const end = () => { if (!over) { over = true; clearTimeout(late); rest(i, true) } }
    const late = setTimeout(() => { if (!film.currentTime) end() }, 2500)   // a slow line: skip to the picture
    const tick = () => {
      if (over) return
      const k = Math.min(1, Math.max(0, film.currentTime / film.duration * 2 - 0.7)) || 0
      put(from.map((v, j) => v + (to[j] - v) * k * k * (3 - 2 * k)))
      run = requestAnimationFrame(tick)
    }
    buttons[i - 1].disabled = true
    film.currentTime = 0
    film.onended = film.onerror = end
    film.play().then(() => { if (!over) { film.classList.add('on'); tick() } }, end)
  }
  buttons.forEach((b, i) => b.addEventListener('click', () => (i + 1 < sums.length ? play(i + 1) : rest(0, true))))
  box.querySelector<HTMLElement>('.go')!.hidden = false
  rest(0, false)
  const load = () => films.forEach((f) => {
    for (const t of ['mp4', 'webm']) f.append(Object.assign(document.createElement('source'), { src: f.dataset[t], type: `video/${t}` }))
    f.preload = 'auto'
    f.load()
  })
  if ('IntersectionObserver' in window && !calm.matches) {
    const near = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { near.disconnect(); load() } }, { rootMargin: '300px' })
    near.observe(box)
  }
}

/* ---------- the tour: four chapters on one pinned stage, chosen by scrolling ---------- */
const tour = $('tour')
if (tour) {
  const pin = tour.querySelector<HTMLElement>('.pin')!, chapters = all<HTMLElement>('.ch', tour), links = all<HTMLAnchorElement>('.rail nav a', tour)
  const fits = matchMedia('(prefers-reduced-motion: no-preference) and (min-height: 600px)')
  const HEAD = 68   // the sticky header
  let now = 0, raf = 0
  const length = () => tour.offsetHeight - pin.offsetHeight
  const show = (i: number) => {
    if (i === now) return
    now = i
    chapters.forEach((c, j) => c.classList.toggle('on', i === j))
    links.forEach((a, j) => (i === j ? a.setAttribute('aria-current', 'step') : a.removeAttribute('aria-current')))
  }
  const read = () => {
    raf = 0
    if (!tour.classList.contains('pinned')) return
    const at = Math.min(0.9999, Math.max(0, (HEAD - tour.getBoundingClientRect().top) / Math.max(1, length())))
    show(Math.floor(at * chapters.length))
    pin.style.setProperty('--at', at.toFixed(4))
    pin.style.setProperty('--in', (at * chapters.length % 1).toFixed(3))
  }
  const setup = () => { tour.classList.toggle('pinned', fits.matches); read() }
  addEventListener('scroll', () => { raf ||= requestAnimationFrame(read) }, { passive: true })
  addEventListener('resize', () => { raf ||= requestAnimationFrame(read) })
  fits.addEventListener('change', setup)
  links.forEach((a, i) => a.addEventListener('click', (e) => {
    if (!tour.classList.contains('pinned')) return
    e.preventDefault()
    scrollTo({ top: tour.getBoundingClientRect().top + scrollY - HEAD + length() * (i + 0.3) / chapters.length, behavior: 'smooth' })
  }))
  if (matchMedia('(hover: hover)').matches) tour.addEventListener('pointermove', (e) => {
    pin.style.setProperty('--mx', (e.clientX / innerWidth - 0.5).toFixed(3)); pin.style.setProperty('--my', (e.clientY / innerHeight - 0.5).toFixed(3))
  }, { passive: true })
  setup()
}

/* ---------- how the visit began ---------- */
let visit = readVisit(location.search, document.referrer, location.hostname)
visit = mergeVisit(store(() => JSON.parse(sessionStorage.getItem('qassa.visit') ?? 'null') as Visit | null) ?? null, visit, location.pathname)
store(() => sessionStorage.setItem('qassa.visit', JSON.stringify(visit)))

/* ---------- request form ---------- */
const form = $<HTMLFormElement>('lead'), sent = $('sent'), error = $('lead-error')
if (form && sent && error) {
  form.noValidate = true
  const q = new URLSearchParams(location.search)
  for (const name of ['product', 'industry']) {
    const select = form.elements.namedItem(name) as HTMLSelectElement, v = q.get(name)
    if (v && [...select.options].some((o) => o.value === v)) select.value = v
  }
  const say = (name: string, text = '') => {
    const input = form.elements.namedItem(name) as HTMLInputElement, out = $(`f-${name}-e`)
    if (out) { out.textContent = text; out.hidden = !text }
    input.toggleAttribute('aria-invalid', false)
    if (text) input.setAttribute('aria-invalid', 'true')
    return text
  }
  const text = (code: string) => form.dataset[code] ?? form.dataset.unknown ?? ''
  const value = (name: string) => (form.elements.namedItem(name) as HTMLInputElement).value.trim()
  const latin = (s: string) => s.replace(/[٠-٩]/g, (c) => String(c.charCodeAt(0) - 0x660))   // people type ٥٥٥… too
  const checks: Record<string, () => string> = {
    contact_name: () => (value('contact_name') ? '' : text('required')),
    salon_name: () => (value('salon_name') ? '' : text('required')),
    phone: () => {   // the same rule as the server: 8 digits for Kuwait, otherwise a full international number
      const d = latin(value('phone')).replace(/\D/g, '').replace(/^00/, '')
      return !d ? text('required') : d.length === 8 || (d.length >= 10 && d.length <= 15) ? '' : text('phone_invalid')
    },
    email: () => (!value('email') ? (value('contact_method') === 'email' ? text('needemail') : '') : /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value('email')) ? '' : text('email')),
    industry: () => (value('industry') ? '' : text('required')),
    branches: () => (/^\d+$/.test(value('branches')) && +value('branches') >= 1 && +value('branches') <= 999 ? '' : text('branches')),
  }
  form.addEventListener('focusin', () => track('start_demo_form'), { once: true })
  form.addEventListener('change', (e) => { const n = (e.target as HTMLInputElement).name; if (checks[n]) say(n, checks[n]()) })
  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    const button = form.querySelector('button')!, label = button.textContent
    if (button.disabled) return
    error.hidden = true
    const bad = Object.keys(checks).filter((n) => say(n, checks[n]()))
    if (bad.length) { (form.elements.namedItem(bad[0]) as HTMLElement).focus(); track('demo_form_error', { reason: 'fields' }); return }
    const data = Object.fromEntries(new FormData(form)) as Record<string, unknown>
    data.branches = Number(data.branches)
    data.phone = latin(value('phone'))
    data.language = lang
    Object.assign(data, leadSource(visit, location.pathname))
    button.disabled = true
    button.textContent = text('sending')
    let code = 'network'
    try {
      const r = await fetch(form.action, { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(data) })
      if (r.ok) { track('submit_demo_form', { product: value('product'), industry: value('industry') }); form.hidden = true; sent.hidden = false; sent.focus(); return }
      code = ((await r.json().catch(() => ({}))) as { error?: { code?: string } }).error?.code ?? 'unknown'
    } catch { /* no connection */ } finally { button.disabled = false; button.textContent = label }
    track('demo_form_error', { reason: code })
    if (code === 'phone_invalid') { say('phone', text(code)); form.querySelector<HTMLElement>('[name=phone]')!.focus() } else { error.textContent = text(code); error.hidden = false }
  })
}

/* ---------- no-show calculator (an estimate, not money that is posted anywhere) ---------- */
const box = $('calc-box')
if (box) {
  const num = (id: string) => Math.max(0, Number($<HTMLInputElement>(id)?.value.replace(/[^\d.]/g, '')) || 0)
  const show = (id: string, v: number) => { const o = $(id); if (o) o.textContent = `${v.toFixed(3).replace(/\B(?=(\d{3})+\.)/g, ',')} ${box.dataset.unit}` }
  box.addEventListener('input', () => {
    const lost = num('c-shows') * num('c-ticket') * 4.33
    show('c-lost', lost)
    show('c-back', lost * Math.min(100, num('c-rate')) / 100)
  })
}
