"""The sections a shop's home page is made of: what each holds, what may be typed in it, and its content for a theme.
They are the platform's, not the theme's, so every theme shows every section and a change of theme keeps them all. The back-office draws
its form from SECTIONS."""
import re
import uuid
from urllib.parse import quote

from apps.core.errors import DomainError
from apps.inventory.models import Brand, ProductCategory
from apps.storefront.models import Picture
from apps.storefront.services import visit

MOST, MOST_BRANDS = 15, 24


def _words(key, most, long=False):
    return {"key": key, "kind": "words", "max": most, "long": long}


def _choice(key, *values, when=None):
    return {"key": key, "kind": "choice", "values": list(values), **({"when": when} if when else {})}


TITLE, TEXT, BUTTON, GOTO, PICTURE = _words("title", 80), _words("text", 400, True), _words("button", 30), {"key": "goto", "kind": "goto"}, {"key": "picture", "kind": "picture"}
SECTIONS = {
    "hero": [TITLE, TEXT, PICTURE, BUTTON, GOTO],
    "products": [TITLE, _choice("source", "new", "featured", "category"), {"key": "category", "kind": "category", "when": ["source", "category"]}, _choice("count", "8", "4", "12")],
    "categories": [TITLE],
    "banner": [TITLE, TEXT, PICTURE, _choice("side", "start", "end"), BUTTON, GOTO],
    "perks": [_words("one", 60), _words("two", 60), _words("three", 60)],
    "gallery": [TITLE, {"key": "pictures", "kind": "pictures", "max": 8}],
    "brands": [TITLE],
    "text": [TITLE, _words("text", 3000, True)],
    "contact": [TITLE],
}
# a part of the home page that a new shop starts with, before anything is typed
START = ("hero", "categories", "products")


# ---------- what the company typed ----------
class _Known:
    """What its sections may point at, read once."""

    def __init__(self):
        self.pictures = {str(k) for k in Picture.objects.values_list("key", flat=True)}
        self.categories = set(ProductCategory.objects.values_list("id", flat=True))


def _bad(key):
    return DomainError(code="design_invalid", details={"field": key})


def _text(v, field) -> str:
    v = "" if v is None else v
    if not isinstance(v, str):
        raise _bad(field["key"])
    v = v.replace("\x00", "").strip() if field["long"] else " ".join(v.replace("\x00", "").split())
    if len(v) > field["max"]:
        raise _bad(field["key"])
    return v


def value(field: dict, v, known: _Known):
    """`v` as this field keeps it. Nothing given is the field's empty or first value; something that does not fit is refused."""
    kind, key = field["kind"], field["key"]
    if kind == "words":
        v = {} if v is None else v
        if not isinstance(v, dict):
            raise _bad(key)
        return {lang: _text(v.get(lang), field) for lang in ("ar", "en")}
    if kind == "choice":
        if v in (None, ""):
            return field["values"][0]
        if v not in field["values"]:
            raise _bad(key)
        return v
    if kind == "category":
        if v in (None, ""):
            return None
        if isinstance(v, bool) or not isinstance(v, int) or v not in known.categories:
            raise _bad(key)
        return v
    if kind == "goto":
        v = v or ""
        if not isinstance(v, str) or not (v in ("", "whatsapp") or re.fullmatch(r"c/\d{1,15}", v) and int(v[2:]) in known.categories):
            raise _bad(key)
        return v
    if kind == "picture":
        if v and not (isinstance(v, str) and v in known.pictures):
            raise _bad(key)
        return v or ""
    if kind == "pictures":
        v = v or []
        if not isinstance(v, list) or len(v) > field["max"] or any(not isinstance(x, str) or x not in known.pictures for x in v):
            raise _bad(key)
        return v
    raise TypeError(kind)


def clean(rows) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > MOST:
        raise DomainError(code="design_sections", details={"max": MOST})
    known, out, ids = _Known(), [], set()
    for s in rows:
        if not isinstance(s, dict) or not isinstance(s.get("type"), str) or s["type"] not in SECTIONS or not isinstance(s.get("values", {}), dict):
            raise _bad("type")
        i = s.get("id")
        if not isinstance(i, str) or not re.fullmatch(r"[a-z0-9]{1,12}", i) or i in ids:
            i = uuid.uuid4().hex[:8]
        ids.add(i)
        out.append({"id": i, "type": s["type"], "on": s.get("on", True) is not False, "values": {f["key"]: value(f, s.get("values", {}).get(f["key"]), known) for f in SECTIONS[s["type"]]}})
    return out


def still(rows) -> list[dict]:
    """Sections kept a while ago, without the pictures and categories that are gone since."""
    known, out = _Known(), []
    for s in rows:
        kept = {}
        for f in SECTIONS.get(s["type"], ()):
            v = s["values"].get(f["key"])
            if f["kind"] == "pictures":
                v = [k for k in v or [] if k in known.pictures]
            try:
                kept[f["key"]] = value(f, v, known)
            except DomainError:
                kept[f["key"]] = value(f, None, known)
        if kept:
            out.append({**s, "values": kept})
    return out


def start(types=START) -> list[dict]:
    return clean([{"id": f"s{i}", "type": t} for i, t in enumerate(types, 1)])


def pictures_of(rows) -> set[str]:
    out = set()
    for s in rows:
        for f in SECTIONS[s["type"]]:
            v = s["values"][f["key"]]
            out |= {v} if f["kind"] == "picture" and v else set(v) if f["kind"] == "pictures" else set()
    return out


# ---------- what a visitor sees ----------
def _goods_for(v: dict):
    rows = visit.shown()
    if v["source"] == "featured":
        rows = rows.filter(listing__featured=True)
    elif v["source"] == "category":
        rows = rows.filter(category_id__in=visit.below(v["category"])) if v["category"] else rows.none()
    return list(rows.order_by("-listing__featured", "-listing__id")[:int(v["count"])])


def fill(rows: list[dict], goods: visit.Goods, site: dict, t: dict) -> list[dict]:
    """Plain values for a theme. A section with nothing to show is left out. Pictures, categories and products that are gone since are too."""
    rows = [s for s in rows if s["on"]]
    there = {str(k) for k in Picture.objects.filter(key__in=pictures_of(rows)).values_list("key", flat=True)}
    tops = {c["id"]: c for c in site["categories"]}
    every = {s["id"]: _goods_for(s["values"]) for s in rows if s["type"] == "products"}
    cards = {c["id"]: c for c in goods.cards({p.id: p for ps in every.values() for p in ps}.values())} if every else {}      # one look at prices and stock for all

    def words(v):
        return (goods.lang == "en" and v["en"]) or v["ar"]

    def where(v):
        if v == "whatsapp" and site["whatsapp"]:
            return site["whatsapp"]
        return f"{goods.base}/{v}" if v.startswith("c/") else site["products_url"]
    out = []
    for s in rows:
        v, kind = s["values"], s["type"]
        x = {"id": s["id"], "type": kind, **{f["key"]: words(v[f["key"]]) for f in SECTIONS[kind] if f["kind"] == "words"}}
        if "picture" in v:
            x["image"] = goods.picture(v["picture"]) if v["picture"] in there else ""
        if "goto" in v:
            x |= {"url": where(v["goto"]), "button": x["button"] or (t["contact"] if v["goto"] == "whatsapp" else t["all"])}
        if kind == "hero":
            if not x["title"]:
                x |= {"title": site["name"], "text": x["text"] or site["about"]}
        elif kind == "products":
            x["products"] = [cards[p.id] for p in every[s["id"]] if p.id in cards]
            if not x["products"] and v["source"] != "new":
                continue
            x["url"] = f"{goods.base}/c/{v['category']}" if v["source"] == "category" else site["products_url"]
            x["title"] = x["title"] or (tops[v["category"]]["name"] if v["category"] in tops and v["source"] == "category" else t["new"] if v["source"] == "new" else t["products"])
        elif kind == "categories":
            x |= {"categories": site["categories"], "title": x["title"] or t["categories"]}
            if not x["categories"]:
                continue
        elif kind == "banner":
            x["side"] = v["side"]
            if not (x["title"] or x["text"] or x["image"]):
                continue
        elif kind == "perks":
            x["perks"] = [p for p in (x.pop("one"), x.pop("two"), x.pop("three")) if p]
            if not x["perks"]:
                continue
        elif kind == "gallery":
            x["images"] = [goods.picture(k) for k in v["pictures"] if k in there]
            if not x["images"]:
                continue
        elif kind == "brands":
            found = Brand.objects.filter(is_active=True, id__in=visit.shown().exclude(brand=None).values("brand_id")).order_by("name_ar")[:MOST_BRANDS]
            x |= {"brands": [{"name": goods.name(b), "url": f"{site['search_url']}?q={quote(goods.name(b))}"} for b in found], "title": x["title"] or t["brands"]}
            if not x["brands"]:
                continue
        elif kind == "text" and not x["text"]:
            continue
        elif kind == "contact":
            x["title"] = x["title"] or t["contact"]
        out.append(x)
    return out
