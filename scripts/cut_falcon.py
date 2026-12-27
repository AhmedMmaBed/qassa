"""Cuts the falcon pictures out of their white background and writes the sizes the public site uses.

    pip install pillow numpy scipy
    python3 scripts/cut_falcon.py

From docs/website/kuw1-design/assets/ to frontend/site/assets/falcon/. Run again only when a picture changes."""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "docs/website/kuw1-design/assets", ROOT / "frontend/site/assets/falcon"
POSES = {"hero": "till", "stock": "stock", "analytics": "reports", "loyalty": "loyalty", "support": "support", "success": "success", "warning": "warning",
         "retail": "retail", "grocery": "grocery", "kids": "kids", "barber": "barber", "salon": "salon", "restaurant": "restaurant", "file-6829e2": "face"}
SIZES = (880, 480)      # heights
SOLID = {"restaurant": (0.80, 0.52)}      # a white highlight that is not a gap: x, y


def cut(im: Image.Image, keep: tuple[float, float] | None = None) -> Image.Image:
    rgb = np.asarray(im.convert("RGB")).astype(float)
    low = rgb.min(2)
    # background: near-white that touches the frame, plus closed white gaps big enough not to be feathers or highlights
    labels, n = nd.label(low >= 250)
    edge = set(np.unique(np.concatenate([labels[0], labels[:, 0], labels[:, -1]]))) - {0}
    bg = np.isin(labels, list(edge))
    ids, away = np.arange(1, n + 1), nd.distance_transform_edt(~bg)
    area, gap = nd.sum(low >= 250, labels, ids), nd.minimum(away, labels, ids)
    if keep:
        cy, cx = np.array(nd.center_of_mass(low >= 250, labels, ids)).T
        area = np.where(np.hypot(cx / low.shape[1] - keep[0], cy / low.shape[0] - keep[1]) < 0.03, 0, area)
    # closed gaps (under an arm, inside a bag's handle) and flecks right at the outline; eyes, screens and the shirt's logo are further in
    bg = np.isin(labels, list(edge | set(ids[((area >= 110) & (gap <= 70)) | (area >= 1000) | (gap <= 6)])))
    bg |= (low >= 244) & nd.binary_dilation(bg, iterations=3)
    # soft edge: a pixel next to the background is a mix of white and the nearest solid colour
    inside = nd.binary_erosion(~bg, iterations=4)
    near = nd.distance_transform_edt(~inside, return_distances=False, return_indices=True)
    solid = rgb[near[0], near[1]]
    a = np.clip((255 - rgb).sum(2) / np.maximum((255 - solid).sum(2), 24), 0, 1)
    band = ~inside & ~bg
    alpha = np.where(inside, 1.0, np.where(band, a, 0.0))
    alpha[nd.binary_opening(alpha > 0.04, iterations=1) == 0] = 0      # specks
    color = np.where(band[..., None], np.clip((rgb - 255 * (1 - alpha[..., None])) / np.maximum(alpha[..., None], 0.05), 0, 255), rgb)
    color[alpha == 0] = solid[alpha == 0]
    return Image.fromarray(np.dstack([color, alpha * 255]).astype("uint8"), "RGBA")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for src, name in POSES.items():
        im = cut(Image.open(SRC / f"{src}.webp"), SOLID.get(name))
        im = im.crop(im.getchannel("A").point(lambda v: 255 * (v > 20)).getbbox())
        for h in SIZES:
            if name == "face" and h > 480:
                continue
            s = im.resize((round(im.width * h / im.height), h), Image.LANCZOS)
            s.save(OUT / f"{name}-{h}.webp", quality=80, alpha_quality=85, method=6)
            print(name, s.size, (OUT / f"{name}-{h}.webp").stat().st_size)
