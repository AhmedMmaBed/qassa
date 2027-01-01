"""The platform's own themes, in the same files a designer's theme will have: theme.json, style.css and templates/**/*.liquid.
theme.json may name a `base`: a theme then holds only the files that differ from it, and its style comes after the base's."""
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from apps.themes.services.engine import Theme

FOLDER = Path(__file__).resolve().parent.parent / "builtin"
NAMES = ("basic", "atelier", "fresh", "circuit", "bloom", "depot")
FALLBACK = "basic"
FONTS = {f.stem: f for f in (FOLDER.parent / "fonts").glob("*.woff2")}


@dataclass(frozen=True)
class Ready:
    about: dict
    theme: Theme
    css: str
    css_path: str        # carries a hash of the file: a new version is a new address, so browsers may keep it


@lru_cache(maxsize=None)
def load(name: str) -> Ready:
    if name not in NAMES:
        raise LookupError(name)
    about = json.loads((FOLDER / name / "theme.json").read_text())
    files, css = {}, (FOLDER.parent / "shared.css").read_text()
    for folder in (FOLDER / n for n in (about.get("base"), name) if n):       # only what differs is written again
        files |= {f.relative_to(folder / "templates").with_suffix("").as_posix(): f.read_text() for f in (folder / "templates").rglob("*.liquid")}
        css += (folder / "style.css").read_text()
    return Ready(about, Theme(files), css, f"/_t/{name}/{hashlib.sha256(css.encode()).hexdigest()[:12]}.css")


def suited(activity: str) -> str:
    """The theme made for this kind of shop."""
    return next((n for n in NAMES if activity in load(n).about["activities"]), FALLBACK)
