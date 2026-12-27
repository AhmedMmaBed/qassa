# The cash drawer on the POS page

The films and pictures in `frontend/site/assets/drawer` are rendered from this folder with Blender (`bpy` 5.3.1, Python 3.13) and ffmpeg. Nothing here is part of a build. Run again only when the till's screen or the scene changes, from inside this folder:

1. `mkdir tx tx-en`, then `node textures.cjs`, `node textures-en.cjs` (Playwright) and `python crop.py` (Pillow): receipts, notes, coin, keypad and the till's screenshot.
2. `python anim.py`: 102 frames in `fr/`, about 45 minutes on 4 cores. `python anim.py test` makes a few small ones first.
3. `python anim-en.py`: only the part of each frame with the screen and the receipt, in English, in `fe/`.
4. `python post.py ar en`: the films (MP4 and WebM) and the three pictures per language.

The notes are our own design marked as a sample; they do not copy real currency. The figures match `drawer` in `frontend/site/content/products.ts`: 45.000 + 17.875 − 40.000 = 22.875.
