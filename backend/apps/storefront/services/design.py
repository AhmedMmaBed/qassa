"""The look of a shop: a draft the company works on, what visitors see, and the older ones it can go back to."""
import re
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.catalog.services.images import to_jpeg
from apps.core.errors import ConflictError, DomainError
from apps.features.services import resolve
from apps.storefront.models import Design, Picture, Preview, Shop
from apps.storefront.services import sections, visit
from apps.themes.services import builtin
from apps.themes.services.engine import ORIGIN

LOOK = {"colour": "#0b6e4f", "font": ("plain", "modern", "clear", "classic"), "corners": ("soft", "round", "square")}


# ---------- reading ----------
def live() -> Design:
    """What visitors see. A shop that never published anything has the plain start."""
    return Design.objects.filter(published_at__isnull=False).order_by("-published_at", "-id").first() or Design(theme=builtin.FALLBACK, sections=sections.start())


def beginning(shop: Shop | None) -> Design:
    """What the editor opens when the company designed nothing yet: the theme made for its kind of shop."""
    activity = resolve.resolve(shop.tenant_id, shop.branch_id).activity
    name = builtin.suited(activity.code if activity else "")
    about = builtin.load(name).about
    return Design(tenant_id=shop.tenant_id, theme=name, look=about["look"], sections=sections.start(about["start"]), revision=0)


def editing(shop: Shop) -> Design:
    """What the editor and a preview show: the draft, or what it would begin from."""
    d = Design.objects.filter(published_at=None).first() or live()
    return d if d.pk else beginning(shop)


def look(d: Design) -> dict:
    return {"colour": d.look.get("colour") or LOOK["colour"], **{k: d.look.get(k) or LOOK[k][0] for k in ("font", "corners")}}


def theme(d: Design):
    """(the theme, its options as chosen). One that is no longer offered is shown as the plain one."""
    name = d.theme if d.theme in builtin.NAMES else builtin.FALLBACK
    ready = builtin.load(name)
    chosen = d.options.get(name, {})
    return ready, {o["key"]: chosen.get(o["key"]) if chosen.get(o["key"]) in o["values"] else o["values"][0] for o in ready.about["options"]}


# ---------- changing ----------
def _clean(values: dict) -> dict:
    out = {}
    if "theme" in values:
        if values["theme"] not in builtin.NAMES:
            raise DomainError(code="design_invalid", details={"field": "theme"})
        out["theme"] = values["theme"]
    if "look" in values:
        given = values["look"]
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(given.get("colour", ""))) or any(given.get(k) not in LOOK[k] for k in ("font", "corners")):
            raise DomainError(code="design_invalid", details={"field": "look"})
        out["look"] = {k: given[k] for k in LOOK}
    if "options" in values:
        out["options"] = {}
        for name, chosen in values["options"].items():
            allowed = {o["key"]: o["values"] for o in builtin.load(name).about["options"]} if name in builtin.NAMES else {}
            if not isinstance(chosen, dict) or any(v not in allowed.get(k, ()) for k, v in chosen.items()):
                raise DomainError(code="design_invalid", details={"field": "options"})
            out["options"][name] = chosen
    if "sections" in values:
        out["sections"] = sections.clean(values["sections"])
    return out


def _locked(tenant) -> Shop:
    """One change to the design of a company at a time."""
    Shop.objects.get_or_create(tenant=tenant)
    return Shop.objects.select_for_update().get(tenant=tenant)


def _check(d: Design, revision):
    if d.revision != revision:
        raise ConflictError(code="design_changed")


@transaction.atomic
def save(tenant, values: dict, revision: int, actor) -> Design:
    """Keeps the draft. `revision` is the one the editor started from."""
    d = editing(_locked(tenant))
    _check(d, revision)
    if d.published_at or d.pk is None:       # the first change after publishing begins a new draft
        d.pk, d._state.adding, d.published_at, d.tenant_id = None, True, None, tenant.id
    for k, v in _clean(values).items():
        setattr(d, k, v)
    d.revision, d.made_by = revision + 1, actor
    d.save()
    return d


def _publish(d: Design, actor) -> Design:
    d.published_at, d.made_by = timezone.now(), actor
    d.save()
    old = Design.objects.filter(published_at__isnull=False).order_by("-published_at", "-id").values_list("id", flat=True)[Design.KEPT:]
    Design.objects.filter(id__in=list(old)).delete()
    return d


@transaction.atomic
def publish(tenant, revision: int, actor) -> Design:
    d = editing(_locked(tenant))
    _check(d, revision)
    if d.published_at:       # pressed twice
        return d
    _publish(d, actor)
    audit("shop.design_published", tenant_id=tenant.id, actor=actor, obj=d, data={"theme": d.theme})
    return d


def publish_first(shop: Shop, actor) -> None:
    """A shop that opens with no design gets the one made for its kind, unless a draft is waiting: that is the company's to publish."""
    if not Design.objects.exists():
        _publish(beginning(shop), actor)


@transaction.atomic
def go_back(tenant, pk: int, revision: int, actor) -> Design:
    """An older design becomes the draft again. Visitors see it when it is published."""
    old = Design.objects.filter(published_at__isnull=False, id=pk).first()
    if old is None:
        raise DomainError(code="not_found")
    return save(tenant, {"theme": old.theme if old.theme in builtin.NAMES else builtin.FALLBACK, "look": look(old), "options": old.options, "sections": sections.still(old.sections)}, revision, actor)


@transaction.atomic
def discard(tenant) -> None:
    _locked(tenant)
    Design.objects.filter(published_at=None).delete()


# ---------- pictures ----------
def add_picture(tenant, f) -> Picture:
    data, key = to_jpeg(f, side=1600), uuid.uuid4()
    with transaction.atomic():
        _locked(tenant)
        if Picture.objects.count() >= Picture.MOST:
            raise DomainError(code="design_pictures", details={"max": Picture.MOST})
        p = Picture(key=key)
        p.image.save(f"{tenant.id}-{key.hex}.jpg", ContentFile(data), save=False)
        p.save()
    return p


@transaction.atomic
def remove_picture(tenant, p: Picture) -> None:
    shop = _locked(tenant)
    if str(p.key) in sections.pictures_of(live().sections) | sections.pictures_of(editing(shop).sections):
        raise DomainError(code="design_picture_used")
    f = p.image
    p.delete()
    transaction.on_commit(lambda: f.delete(save=False))


# ---------- looking at the draft ----------
def preview(tenant, origin: str) -> str:
    """An address that shows the draft for a few hours, in a frame of the back-office at `origin` or on its own."""
    host = visit.address(tenant)
    if not host:
        raise DomainError(code="shop_no_address")
    if not ORIGIN.fullmatch(origin) or len(origin) > 200:
        raise DomainError(code="design_invalid", details={"field": "origin"})
    Shop.objects.get_or_create(tenant=tenant)
    now = timezone.now()
    Preview.objects.filter(until__lte=now).delete()
    p = Preview.objects.create(key=uuid.uuid4(), origin=origin, until=now + timedelta(hours=Preview.HOURS))
    return f"https://{host}/_p/{p.key}/"
