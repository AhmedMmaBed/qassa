# The apps' look

The brand's rules are in [KUW1_BRAND_GUIDELINES.md](../KUW1_BRAND_GUIDELINES.md). This is how the apps apply them, in `packages/kuw1_ui`.

| Part | Use |
|---|---|
| `Brand` | Fixed colours: `#1364E8`, night, sky |
| `Tones.of(context)` | Page, card, line, text, accent, good, warn, bad, for light and dark. Text on them has a contrast of at least 4.5:1, which a test checks |
| `Fill` | Backgrounds under white text |
| `kuw1Theme` | The theme: Manrope for Latin letters and digits, Noto Sans Arabic for Arabic. Both are in the package (OFL) |
| `Mark`, `FalconImage` | The bars drawn as a shape; five poses of the falcon |
| `StartOverlay` | The bars cross, then the falcon: 0.85 s. It lies over an app that is already starting, so it adds no wait. A touch skips it |
| `CalmPages` | A page moves in for 0.18 s from the reading side |
| `Skeleton`, `Notice`, `Strip` | Loading, nothing or an error, a line above every screen |

The till uses the light look only: its salon screens still have fixed colours. No falcon appears in it.

No motion when the device asks for less. No falcon or start motion in selling, paying, scanning, printing or counting.

**Icons:** KUW1 has white bars on blue. The till has them on navy. The customer app gets blue bars on white with its own redesign (Phase 5). `scripts/app_icons.mjs` draws all sizes.

**Branded builds** keep the salon's name, icon and colours, and get no falcon.

**Printed labels** keep the font Alexandria, so labels already on shelves do not change.
