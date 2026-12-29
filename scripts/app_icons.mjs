// Draws an app's launcher icons and start picture from the brand's shapes: node scripts/app_icons.mjs pda "#1364E8" "#FFFFFF"
// Needs Playwright's Chromium. Only for the KUW1 apps; a customer's own app has its own picture (mobile/tool/salon_app.py).
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync, mkdirSync, readdirSync } from 'node:fs';
const { chromium } = createRequire(import.meta.url)('playwright');
const [app, ground, bars] = process.argv.slice(2);
const svg = (size, scale, back) => `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 512 512">${back ? `<rect width="512" height="512" fill="${back}"/>` : ''}<g transform="translate(256 256) scale(${scale}) translate(-54.5 -50.5)"><g transform="rotate(-42 54.5 50)"><rect x="8" y="34" width="90" height="33" rx="16.5" fill="${bars}"/><rect x="29" y="10" width="33" height="81" rx="16.5" fill="${bars}" fill-opacity=".6"/></g></g></svg>`;
const b = await chromium.launch(), page = await b.newPage({ deviceScaleFactor: 1 });
async function png(path, size, scale, back) {
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(`<style>*{margin:0}svg{display:block}</style>${svg(size, scale, back)}`);
  writeFileSync(path, await page.screenshot({ omitBackground: !back }));
}
const res = `${app}/android/app/src/main/res`;
for (const [d, k] of Object.entries({ mdpi: 1, hdpi: 1.5, xhdpi: 2, xxhdpi: 3, xxxhdpi: 4 })) {
  mkdirSync(`${res}/mipmap-${d}`, { recursive: true });
  mkdirSync(`${res}/drawable-${d}`, { recursive: true });
  await png(`${res}/mipmap-${d}/ic_launcher.png`, 48 * k, 3.1, ground);
  await png(`${res}/mipmap-${d}/ic_launcher_front.png`, 108 * k, 2.05, null);   // adaptive: the middle 66 of 108 is always visible
  await png(`${res}/drawable-${d}/start_mark.png`, 96 * k, 4.4, null);
}
const ios = `${app}/ios/Runner/Assets.xcassets`;
for (const f of readdirSync(`${ios}/AppIcon.appiconset`).filter((f) => f.endsWith('.png'))) {
  const [, pt, x] = f.match(/-([\d.]+)x[\d.]+@(\d)x/);
  await png(`${ios}/AppIcon.appiconset/${f}`, Math.round(pt * x), 3.1, ground);
}
for (const [f, k] of [['', 1], ['@2x', 2], ['@3x', 3]]) await png(`${ios}/LaunchImage.imageset/LaunchImage${f}.png`, 96 * k, 4.4, null);
mkdirSync(`${res}/mipmap-anydpi-v26`, { recursive: true });
writeFileSync(`${res}/mipmap-anydpi-v26/ic_launcher.xml`, `<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/kuw1_ground"/>
    <foreground android:drawable="@mipmap/ic_launcher_front"/>
    <monochrome android:drawable="@mipmap/ic_launcher_front"/>
</adaptive-icon>
`);
writeFileSync(`${res}/values/colors.xml`, `<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="kuw1_ground">${ground}</color>
</resources>
`);
const start = `<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item android:drawable="@color/kuw1_ground"/>
    <item><bitmap android:gravity="center" android:src="@drawable/start_mark"/></item>
</layer-list>
`;
for (const d of ['drawable', 'drawable-v21']) writeFileSync(`${res}/${d}/launch_background.xml`, start);
await b.close();
