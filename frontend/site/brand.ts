/** The public commercial brand. Nothing here is secret: it all ends up in the public pages. "Qassa" stays the internal
 *  name (code, database, API, app packages): do not rename those to match this file. */
export const BRAND = {
  NAME: 'KUW1',
  NAME_AR: 'كويت ون',
  NAME_EN: 'Kuwait One',
  DOMAIN: 'kuw1.com',
  TAGLINE: 'One Platform. Every Business.',
  TAGLINE_AR: 'منصة واحدة لكل أعمالك.',
  CATEGORY: 'Business Technology & Retail Management Solutions',
  FAVICON: 'brand/icon.svg',
  THEME_COLOR: '#09090B',
  /** Accounts that exist and belong to the company, e.g. { name: 'Instagram', url: 'https://…' }. Empty: nothing is shown. */
  SOCIAL_LINKS: [] as { name: string; url: string }[],
  /** false hides the request form everywhere and leaves the contact details. */
  DEMO_BOOKING_ENABLED: true as boolean,
}
/* Sales e-mail and WhatsApp number are not here on purpose: staff edit them in Platform > Settings and the pages read
   them from there (live parts "contact" and "contact-line"), so the site and the app can never disagree. */

/** What customers can use today. While a value is false, everything that depends on it is labelled "Coming soon" and is
 *  described to search engines the same way. Turn one on only after the code is on main and docs/KUW1_FEATURE_VERIFICATION.md
 *  says so. */
export type Release = 'retail' | 'stock' | 'apps' | 'restaurants' | 'onlinePay'
export const RELEASED: Record<Release, boolean> = {
  retail: false,        // stores, barcodes, warehouses, purchase orders, wholesale (branch feature/multi-industry-retail, PR 13)
  stock: false,         // handheld app for warehouse staff (same branch, never tried on a real device)
  apps: false,          // management app for owners (same branch); the web version is live
  restaurants: false,   // nothing built
  onlinePay: false,     // built, but no live merchant account
}

/** Marketing analytics. Off: events stay inside the page (CustomEvent "kuw1:track") and nothing is loaded or sent.
 *  With a script address, visitors are asked first and the script is loaded only if they agree. */
export const ANALYTICS = { SCRIPT_URL: '' }
