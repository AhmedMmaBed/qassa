// The pages work without this file. It only shows the WhatsApp buttons and carries the reading language to the home page.
document.querySelectorAll('[data-try]').forEach((a) => a.addEventListener('click', () => {
  try { localStorage.setItem('qassa.lang', document.documentElement.lang) } catch { /* private mode */ }
}))
// the number comes from the platform's own settings (Platform > Settings), the same one the home page shows
const wa = document.querySelectorAll('[data-wa]')
if (wa.length) fetch('/api/v1/public/site').then((r) => r.json()).then((s) => {
  const number = String(s.whatsapp || '').replace(/\D/g, '')
  if (number) wa.forEach((a) => { a.href = `https://wa.me/${number}?text=${encodeURIComponent(document.body.dataset.waText)}`; a.hidden = false })
}).catch(() => {})
