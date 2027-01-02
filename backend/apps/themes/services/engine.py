"""Turns a theme's templates into a page (docs/ecommerce/THEME_ENGINE.md). A theme may be written by a stranger, so nothing here trusts it:

1. It sees plain values only (`plain`): never a model, a request or anything with a method.
2. It has the filters and tags listed here and no others. The library's own filters are not used: several of them can stop the server or
   write HTML past the escaping (tests/test_theme_engine.py keeps the cases).
3. Loops, text, numbers and time are limited. Too much of any is a `ThemeError`, never a stuck worker.
4. What comes out is cleaned to known elements, and the browser is told (`csp`) to run no script but the platform's own.

A theme never prices anything: it is given amounts that the server worked out, and the order is priced again by the server."""
import re
import signal
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

import nh3
from liquid import DictLoader, Environment, ResourceLimits
from liquid.exceptions import LiquidError
from markupsafe import Markup, escape

from apps.core.money import money

SECONDS = 1.0                 # a whole page; the limits below stop an ordinary attack long before
MAX_TEXT = 50_000             # characters in one value a filter returns
MAX_ITEMS = 1_000             # entries in one list a filter returns
MAX_NUMBER = 10 ** 12
MAX_WORK = 2_000_000          # characters and entries all filters of a page may go through together
MAX_SOURCE = 100_000          # characters in one template file
LIMITS = ResourceLimits(max_loop_iterations=10_000, max_render_size=1_000_000, max_render_score_cumulative=100_000, max_assign_score_cumulative=1_000_000,
                        max_context_depth=20, max_block_depth=30, max_expression_depth=50)


class ThemeError(Exception):
    """The theme did something it may not. The text is for the theme's author."""


# ---------- what a theme is given ----------
def plain(value, depth=0):
    """A copy with nothing but text, numbers, lists and dictionaries. Anything else is a mistake of ours, so it is refused loudly."""
    if value is None or isinstance(value, (bool, int, float, Decimal)):
        return value
    if isinstance(value, str):
        return str.__str__(value)     # Markup and the like become ordinary text, which is escaped
    if depth > 12:
        raise TypeError("too deep for a theme")
    if isinstance(value, dict):
        return {str(k): plain(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v, depth + 1) for v in value]
    raise TypeError(f"{type(value).__name__} is not given to themes")


# ---------- filters ----------
_work: ContextVar[list] = ContextVar("theme_work")


def _spend(n):
    left = _work.get()
    left[0] -= n
    if left[0] < 0:
        raise ThemeError("too much work in filters")


def _size(v):
    return len(v) if isinstance(v, (str, list, tuple, dict)) else 1


def _fits(v):
    if isinstance(v, str) and len(v) > MAX_TEXT or isinstance(v, (list, tuple)) and len(v) > MAX_ITEMS:
        raise ThemeError("a value is too long")
    if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) and not abs(v) <= MAX_NUMBER:     # also refuses NaN
        raise ThemeError("a number is too large")
    return v


def _text(v) -> str:
    """Always ordinary text: a filter never passes on the mark that says "already safe"."""
    if v is None or isinstance(v, (list, tuple, dict)):
        return ""
    return str.__str__(v) if isinstance(v, str) else ("true" if v else "false") if isinstance(v, bool) else str(v)


def _number(v) -> Decimal:
    if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
        return _fits(Decimal(str(v)))
    text = _text(v).strip()
    return Decimal(text) if re.fullmatch(r"-?[0-9]{1,12}(\.[0-9]{1,6})?", text) else Decimal(0)


def _whole(v) -> int:
    return int(_number(v))


def _out(n: Decimal):
    n = _fits(n)
    return int(n) if n == n.to_integral_value() else round(n, 6).normalize()


def _list(v) -> list:
    return list(v) if isinstance(v, (list, tuple)) else []


def _field(row, key):
    return row.get(_text(key)) if isinstance(row, dict) else None


def _replace(text, old, new=""):
    text, old, new = _text(text), _text(old), _text(new)
    if not old:
        return text
    if len(text) + text.count(old) * (len(new) - len(old)) > MAX_TEXT:     # counted first: building it is what fills the memory
        raise ThemeError("a value is too long")
    return text.replace(old, new)


def _divide(a, b):
    if not _number(b):
        raise ThemeError("division by zero")
    return _out(_number(a) / _number(b))


def _truncate(v, length=50, end="…"):
    v, n = _text(v), max(_whole(length), 0)
    return v if len(v) <= n else v[:max(n - len(_text(end)), 0)] + _text(end)


def _slice(v, start, count=1):
    v, start, count = (v if isinstance(v, (list, tuple)) else _text(v)), _whole(start), max(_whole(count), 0)
    start = max(start + len(v), 0) if start < 0 else start
    return v[start:start + count]


def _sort(v, key=None):
    rows = _list(v)
    pick = (lambda r: _field(r, key)) if key is not None else (lambda r: r)

    def order(r):
        x = pick(r)
        return (2, 0, "") if x is None else (0, x, "") if isinstance(x, (int, float, Decimal)) else (1, 0, _text(x).casefold())
    return sorted(rows, key=order)


def _uniq(v):
    seen, out = set(), []
    for r in _list(v):
        key = repr(r)[:200] if isinstance(r, (list, tuple, dict)) else r
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


FILTERS = {
    # text
    "append": lambda v, x: _text(v) + _text(x), "prepend": lambda v, x: _text(x) + _text(v), "replace": _replace, "remove": lambda v, x: _replace(v, x),
    "upcase": lambda v: _text(v).upper(), "downcase": lambda v: _text(v).lower(), "strip": lambda v: _text(v).strip(), "truncate": _truncate,
    "split": lambda v, sep: _text(v).split(_text(sep), MAX_ITEMS) if _text(sep) else list(_text(v)[:MAX_ITEMS + 1]),
    "join": lambda v, sep=" ": _text(sep).join(_text(x) for x in _list(v)), "url_encode": lambda v: quote(_text(v), safe=""),
    # the only two that return HTML, and both escape what they were given
    "escape": lambda v: escape(_text(v)), "newline_to_br": lambda v: Markup("<br>").join(escape(x) for x in _text(v).splitlines()),
    # numbers
    "plus": lambda a, b: _out(_number(a) + _number(b)), "minus": lambda a, b: _out(_number(a) - _number(b)), "times": lambda a, b: _out(_number(a) * _number(b)),
    "divided_by": _divide, "modulo": lambda a, b: _out(_number(a) % _number(b)) if _number(b) else 0,
    "round": lambda v, d=0: _out(_number(v).quantize(Decimal(1).scaleb(-min(max(_whole(d), 0), 6)), ROUND_HALF_UP)),
    "at_least": lambda a, b: _out(max(_number(a), _number(b))), "at_most": lambda a, b: _out(min(_number(a), _number(b))),
    "money": lambda v: f"{money(_number(v)):,}",      # three decimals, as dinars are written; the currency is the theme's to place
    # lists
    "size": lambda v: len(v) if isinstance(v, (str, list, tuple, dict)) else 0, "first": lambda v: _list(v)[0] if _list(v) else None,
    "last": lambda v: _list(v)[-1] if _list(v) else None, "reverse": lambda v: _list(v)[::-1], "slice": _slice, "sort": _sort, "uniq": _uniq,
    "concat": lambda v, x: _list(v) + _list(x), "map": lambda v, key: [_field(r, key) for r in _list(v)],
    "where": lambda v, key, want=True: [r for r in _list(v) if (_field(r, key) == want if want is not True else bool(_field(r, key)))],
    "default": lambda v, x: x if v in (None, "", False) or v == [] else v,
}
TAGS = {"assign", "break", "capture", "case", "comment", "continue", "cycle", "echo", "for", "if", "liquid", "raw", "render", "unless", "#"}


def _guarded(name, fn):
    def run(_ctx, *args):
        for a in args:
            _spend(_size(a) + 1)
            _fits(a)
        try:
            out = fn(*args)
        except (TypeError, ValueError, ArithmeticError) as exc:
            raise ThemeError(f"{name}: wrong values") from exc
        _spend(_size(out))
        return _fits(out)
    return run


class _Loader(DictLoader):
    """Each file is read once for a page, however often a loop asks for it."""
    def __init__(self, files):
        super().__init__(files)
        self.ready = {}

    def load(self, env, name, globals=None, context=None, **kwargs):
        if name not in self.ready:
            self.ready[name] = super().load(env, name, globals, context, **kwargs)
        return self.ready[name]


# ---------- what comes out ----------
COMPONENTS = {"kw-slider", "kw-gallery", "kw-drawer", "kw-tabs", "kw-variants", "kw-add-to-cart", "kw-quantity", "kw-search", "kw-icon"}   # moving parts: the platform's own script
ELEMENTS = COMPONENTS | set("a abbr address article aside b blockquote br button caption dd details div dl dt em fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 "
                            "header hr i img input label legend li main nav ol optgroup option p picture s section select small source span strong sub summary sup "
                            "table tbody td textarea tfoot th thead time tr u ul video".split())
ATTRIBUTES = {
    "*": {"class", "id", "style", "title", "lang", "dir", "role", "hidden", "tabindex"}, "a": {"href", "target"},
    "img": {"src", "srcset", "sizes", "alt", "width", "height", "loading", "decoding", "fetchpriority"}, "source": {"src", "srcset", "sizes", "media", "type", "width", "height"},
    "video": {"src", "poster", "controls", "muted", "loop", "autoplay", "playsinline", "preload", "width", "height"}, "form": {"action", "method"},
    "input": {"type", "name", "value", "placeholder", "required", "checked", "min", "max", "step", "maxlength", "autocomplete", "inputmode", "disabled"},
    "button": {"type", "name", "value", "disabled"}, "select": {"name", "required", "multiple", "disabled"}, "option": {"value", "selected", "disabled"}, "optgroup": {"label"},
    "textarea": {"name", "rows", "maxlength", "placeholder", "required"}, "label": {"for"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan", "scope"},
    "time": {"datetime"}, "details": {"open"}, "ol": {"start"},
}
OWN_PATH = re.compile(r"/(?![/\\])[^\\\s]*")


def _attribute(tag, name, value):
    if tag == "form" and name == "action":
        return value if OWN_PATH.fullmatch(value) else None      # a form sends to this shop and nowhere else
    if name in {"src", "poster"}:
        return value if OWN_PATH.fullmatch(value) else None      # pictures are the shop's own files, so no one else learns who is looking
    return value


_CLEAN = nh3.Cleaner(tags=ELEMENTS, attributes=ATTRIBUTES, attribute_filter=_attribute, generic_attribute_prefixes={"data-", "aria-"},
                     url_schemes={"https", "mailto", "tel"}, clean_content_tags={"script", "style"}, link_rel="noopener noreferrer")


ORIGIN = re.compile(r"https?://[a-z0-9.-]+(:\d+)?")


def csp(origin: str, *, framed_by: str = "", forms=()) -> str:
    """For every themed page. `origin` is the shop's own address. Scripts come from the platform's folder only, never from a theme's files.
    A preview may stand in a frame of `framed_by`, the back-office, and its forms go to `forms` only."""
    if not ORIGIN.fullmatch(origin) or framed_by and not ORIGIN.fullmatch(framed_by):
        raise ValueError("origin")
    return "; ".join(["default-src 'none'", f"script-src {origin}/_s/", "style-src 'self'", "style-src-attr 'unsafe-inline'", "img-src 'self'", "font-src 'self'", "media-src 'self'",
                      "connect-src 'self'", "form-action " + (" ".join(origin + f for f in forms) or "'self'"), "base-uri 'none'", f"frame-ancestors {framed_by or "'none'"}"])


# ---------- the page ----------
@contextmanager
def _in_time(seconds):
    """The last resort. Needs the process's main thread, which is where gunicorn's sync workers run: the shops' service must keep that worker class."""
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("themes are rendered in the main thread only")

    def late(*_):
        raise ThemeError("the page took too long")
    before = signal.signal(signal.SIGALRM, late)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


class Theme:
    """The templates of one theme version, kept ready: {"sections/hero": "…"}. Safe to keep between requests."""

    def __init__(self, files: dict[str, str]):
        if long := [n for n, text in files.items() if len(text) > MAX_SOURCE]:
            raise ThemeError(f"{long[0]}: the file is too long")
        self.env = Environment(autoescape=True, resource_limits=LIMITS, loader=_Loader(files))
        self.env.filters = {name: _guarded(name, fn) for name, fn in FILTERS.items()}
        self.env.tags = {name: tag for name, tag in self.env.tags.items() if name in TAGS}

    def render(self, name: str, data: dict, *, seconds: float = SECONDS) -> str:
        """The cleaned body of a page. The <head>, the shop's legal details and the scripts are written around it by the platform."""
        values, token = plain(data), _work.set([MAX_WORK])
        try:
            with _in_time(seconds):
                return _CLEAN.clean(self.env.get_template(name).render(values))
        except ThemeError:
            raise
        except (LiquidError, RecursionError, MemoryError, ValueError, TypeError, ArithmeticError, LookupError, AttributeError) as exc:
            raise ThemeError(f"{type(exc).__name__}: {str(exc)[:200]}") from exc
        finally:
            _work.reset(token)
