# Theme engine

Code: `backend/apps/themes/services/engine.py`. Tests: `backend/tests/test_theme_engine.py`. The online shops use it ([SHOPS.md](SHOPS.md)), so far with the platform's own theme only.

A theme can come from a stranger, so the engine is built as if every theme were hostile.

| Layer | What it does |
|---|---|
| Values | a theme gets text, numbers, lists and dictionaries. A model or any other object is refused before rendering |
| Language | Liquid, with the filters and tags in `FILTERS` and `TAGS` only. The filters are our own |
| Limits | loops, page size, text, numbers, work inside filters, and one second for the whole page |
| Clean-up | the page is reduced to known elements and attributes. Forms, pictures and videos may only name the shop's own address |
| Browser | `csp()` allows scripts from `/_s/` only, the platform's own folder |

The theme writes the body. The platform writes the head, the shop's legal details, the scripts and the whole checkout.
Moving parts (slider, gallery, drawer…) are `kw-…` elements that the platform's script brings to life.

## What the check found (30 December 2026)
`python-liquid` 3.0.0 with its limits switched on is **not enough**. With the library's own filters:

| Template | Result |
|---|---|
| a number multiplied by itself 30 times | over 5 s, stopped by hand |
| `replace` used twice on 3,000 letters | asked for more memory than the 1.5 GB allowed |
| `date` with a very wide format | the same |
| `strip_html` on a crafted text | over 5 s, stopped by hand |
| `split`, `join` and `sort` in a loop | over 5 s, stopped by hand |
| `safe` | writes HTML past the escaping |

So none of its filters are used. Ours count what they are about to build before building it. The same attacks now end in a `ThemeError`, each within the test's two seconds.
3,000 random templates, with every filter and wrong values, all ended in a page or a `ThemeError` within two seconds each; 500 of them run in CI.

**In a real browser (Chromium).** A page with inline scripts, `onerror`, `javascript:` links, a script in the theme's own files, a frame, foreign pictures and styles, and a form to another site:

| | A script ran | Requests that left the shop |
|---|---|---|
| no protection | yes | 8 kinds |
| browser rules only | no | none |
| clean-up only | no | 1 (a picture inside a `style` attribute) |
| both, as designed | no | none |

## What a theme is given
- `site` on every page: `name`, `about`, `logo`, `whatsapp`, `phone`, `address`, `categories`, `options` and the addresses `home_url`, `products_url`, `search_url`, `cart_url` (empty when the shop takes neither orders nor price requests), `trade_url` (only when prices are hidden), `here` (this page, for a button that comes back), `other_language_url`. Also `t` (the words), `lang` and `title`.
- `home`: `sections`. Each has `id` and `type`, and what `fill()` in `apps/storefront/services/sections.py` puts in it. Keep `id="s-<id>"` on its element: the editor goes to it.
- `list`: `products`, `previous_url`, `next_url`, `query`. `product`: `product`, `products` (similar ones), `compare` (links). `compare`: products side by side, a row for each specification. `message`: `message`.
- **`take` of a product or an option** says what its button does: `buy`, `quote` (its price is empty), or nothing. A theme must follow it and never assume a price. `least` is the quantity to start from.
- `theme.json` may name a `base`: its templates and style come first, and the theme holds only what differs. `options` are choices for the company, written on `<body>` as `data-<key>="<value>"` for the style to read.
- The company's colour, font and corners arrive as `--accent`, `--accent-ink`, `--body`, `--head`, `--r` and `--r-big`. Use them and not fixed ones.

## Rules for whoever builds on it
- The shops' service keeps gunicorn's **sync** workers. The clock needs the main thread, and rendering refuses to run anywhere else.
- Always send `csp()` with a themed page. The clean-up alone leaves one way out.
- Files of a theme are never served from `/_s/`, and never as JavaScript.
- A link to another site is allowed, so the person reviewing a theme for the marketplace has to look at links.
- Checkout is not a themed page. Its form goes on to KlickPay, which `form-action 'self'` would stop.
- A new filter counts its result before building it, and gets a case in the tests.

Not covered: an outside security review, planned before other people's themes are sold (phase 7).
