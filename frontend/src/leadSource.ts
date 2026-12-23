/** Blog pages link to /?from=blog/<article>#signup. The contact request then ends with the page it came from, so the
 *  team sees it in the request's message; no separate tracking. */
export function withLeadSource(message: string, search: string) {
  const from = new URLSearchParams(search).get('from') ?? ''
  if (!/^blog(\/[a-z0-9-]{1,60}){0,3}$/.test(from)) return message
  const full = `${message}\n\n[المصدر: /${from}]`.trim()
  return full.length <= 2000 ? full : message   // the server's limit: the visitor's own words come first
}
