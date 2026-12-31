"""The platform's own themes, in the same files a designer's theme will have: theme.json, style.css and templates/*.liquid."""
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from apps.themes.services.engine import Theme

FOLDER = Path(__file__).resolve().parent.parent / "builtin"
NAMES = ("basic",)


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
    folder = FOLDER / name
    css = (folder / "style.css").read_text()
    return Ready(json.loads((folder / "theme.json").read_text()), Theme({f.stem: f.read_text() for f in (folder / "templates").glob("*.liquid")}), css,
                 f"/_t/{name}/{hashlib.sha256(css.encode()).hexdigest()[:12]}.css")
