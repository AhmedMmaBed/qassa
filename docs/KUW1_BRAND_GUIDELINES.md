# KUW1 brand guidelines

## Identity

| | |
|---|---|
| Name | KUW1 |
| Said as | Kuwait One, كويت ون |
| Domain | kuw1.com |
| Category | Business Technology & Retail Management Solutions |
| Tagline | One Platform. Every Business. / منصة واحدة لكل أعمالك. |
| Position | One system that connects selling, stock, accounts, customers and reports. Not "a cashier app". |

KUW1 is the public commercial name. **Qassa** stays the internal product name: code, database, API, app package names, customer apps and old records. Never replace one with the other in bulk. Values live in `frontend/site/brand.ts`.

## Logo

"KUW" is drawn from Manrope ExtraBold. The "1" is a barcode guard bar: taller than the letters, in blue. The same bar appears in the home page's sale trace and on its receipt. Use it nowhere else as decoration.

Files are in `frontend/site/assets/brand/`:

| File | Use |
|---|---|
| `logo.svg` | Primary, on white or light grey |
| `logo-dark.svg` | On dark backgrounds, blue "1" |
| `logo-white.svg` | All white, on photos or colour |
| `logo-mono.svg`, `logo-mono-white.svg` | One colour: receipts, stamps, embroidery |
| `icon.svg`, `icon-48/192/512.png`, `apple-touch-icon.png` | Favicon and browser icons |
| `app-icon.svg`, `app-icon-1024.png` | App icon **concept**. The published apps still use their own icons. |
| `og-ar.png`, `og-en.png` | Social sharing, 1200 × 630 |

- Keep clear space of at least the width of the "1" on every side.
- Smallest size: 60 px wide on screen, 15 mm in print. Below that use the icon.
- Do not recolour the "1", tilt or outline the logo, add effects, or write the name in Arabic letters inside it.

## Colour

Tokens are at the top of `frontend/site/site.css`; the blog reads the same ones.

| Token | Value | Use |
|---|---|---|
| `--night` / `--panel` | `#09090B` / `#18181B` | Dark sections and panels |
| `--blue` | `#3B82F6` | The "1", lines, focus ring, marks |
| `--action` / `--action-hover` | `#2563EB` / `#1D4ED8` | Buttons with white text |
| `--link` | `#1D4ED8` (`#93C5FD` on dark) | Links |
| `--bg` / `--soft` / `--line` | `#FFFFFF` / `#F8FAFC` / `#E2E8F0` | Backgrounds and borders |
| `--ink` / `--muted` | `#0F172A` / `#5B6B82` | Text |
| `--good` / `--warn` / `--bad` | `#22C55E` / `#F59E0B` / `#EF4444` | States |

**Two differences from the brief**, both for WCAG AA contrast. White on `#3B82F6` is 3.68:1, so buttons start at `#2563EB`. Muted text is `#5B6B82` instead of `#64748B`, for a safer margin on light grey.

Mix white, light grey and dark sections. A page has one or two dark sections, not more.

## Type

Manrope for English and numbers, IBM Plex Sans Arabic for Arabic. Both are under the Open Font License and served from our own domain. Arabic uses more line height (1.8 against 1.6) and no negative letter spacing. Sizes scale with the screen (`--h1`, `--h2`).

## Images

Use real screenshots with sample data. State under the picture whether the screen is live or from the test version. No stock people, no invented customers, no competitor material. There are **no photographs yet**; see the release checklist.

## Voice

- Say what happens, in the owner's words: "Every shortage has a reason, a name and a date."
- State limits plainly. "Coming soon" when it is built but not released; "Planned" when it is not built.
- No percentages, customer counts, reviews, awards or certificates without proof.
- Arabic is written, not translated: clear standard Arabic with the words used in Kuwait (كاشير، كي نت، وردية، فرع).
- Money: three decimals, `16.000 KWD` / `16.000 د.ك`.

## Product names

Keep the names in Latin letters in both languages: KUW1 POS, KUW1 Inventory, KUW1 Accounting, KUW1 Loyalty, KUW1 Analytics, KUW1 Business, KUW1 Stock. They are parts of one platform, not separate purchases; the plans decide what is included.
