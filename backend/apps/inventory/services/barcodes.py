"""Barcode rules: which symbology a code is, check digits, codes the shop makes itself, and reading a scan."""
import re
from decimal import Decimal

from django.db.models import Q

from apps.core.errors import DomainError
from apps.core.money import money
from apps.core.services.infra import next_number
from apps.inventory.models import Barcode, Product, ScaleFormat

INTERNAL_PREFIX = "29"      # GS1 keeps 20-29 for use inside a shop; scales take the others
CODE39 = re.compile(r"^[0-9A-Z \-.$/+%]+$")


def check_digit(body: str) -> str:
    """GS1 mod-10 for EAN-13, EAN-8 and UPC-A."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return str((10 - total % 10) % 10)


def valid_gs1(code: str) -> bool:
    return code.isascii() and code.isdigit() and len(code) in (8, 12, 13) and check_digit(code[:-1]) == code[-1]


def detect(code: str) -> str:
    if valid_gs1(code):
        return {8: "ean8", 12: "upca", 13: "ean13"}[len(code)]
    return "code128"


def clean(code, kind: str | None = None) -> tuple[str, str]:
    """The code exactly as text (leading zeros kept) and its kind. A code that breaks its own symbology is refused."""
    code = str(code or "").strip()
    if not code or len(code) > 64 or any(ord(c) < 32 for c in code):
        raise DomainError(code="barcode_invalid", details={"barcode": code[:64]})
    if not kind:
        return (code, detect(code)) if code.isascii() else (code, "qr")
    ok = {"ean13": len(code) == 13 and valid_gs1(code), "ean8": len(code) == 8 and valid_gs1(code), "upca": len(code) == 12 and valid_gs1(code),
          "internal": code.isascii(), "code128": code.isascii(), "code39": bool(CODE39.match(code)), "qr": True}.get(kind, False)
    if not ok:
        raise DomainError(code="barcode_invalid", details={"barcode": code, "kind": kind})
    return code, kind


def internal(tenant_id) -> str:
    """Next free EAN-13 of the shop's own (inside a transaction)."""
    while True:
        body = f"{INTERNAL_PREFIX}{next_number(tenant_id, 'barcode'):010d}"
        code = body + check_digit(body)
        if not Barcode.objects.filter(code=code).exists():
            return code


def _variants(code: str) -> list[str]:
    """A UPC-A read as EAN-13 gains a leading zero, and the other way round."""
    out = [code]
    if len(code) == 13 and code[0] == "0" and valid_gs1(code):
        out.append(code[1:])
    elif len(code) == 12 and valid_gs1(code):
        out.append("0" + code)
    return out


def _scale(code: str):
    """A label printed by the shop's scale: (product, quantity or None, price or None)."""
    if not valid_gs1(code) or len(code) != 13:
        return None
    for f in ScaleFormat.objects.filter(is_active=True).order_by("-prefix"):
        end = len(f.prefix) + f.item_digits
        if not code.startswith(f.prefix) or end + f.value_digits != 12:
            continue
        plu = code[len(f.prefix):end]
        p = Product.objects.filter(Q(plu=plu) | Q(plu=plu.lstrip("0")), is_active=True).exclude(plu="").first()
        if p is None:
            continue
        value = Decimal(code[end:12]).scaleb(-f.value_decimals)
        if value <= 0:
            raise DomainError(code="barcode_invalid", details={"barcode": code})
        return (p, value, None) if f.holds == "weight" else (p, None, money(value))
    return None


def scan(code: str) -> dict:
    """What a scanned code means: product, the unit it is packed in, and for scale labels the weight or price."""
    code = str(code or "").strip()
    hit = (Barcode.objects.select_related("product", "product_unit__unit").filter(code__in=_variants(code), product__is_active=True).first())
    if hit:
        return {"product": hit.product, "unit": hit.product_unit, "qty": None, "price": None}
    if scale := _scale(code):
        return {"product": scale[0], "unit": None, "qty": scale[1], "price": scale[2]}
    p = Product.objects.filter(sku__iexact=code, is_active=True).first()
    if p:
        return {"product": p, "unit": None, "qty": None, "price": None}
    raise DomainError(code="barcode_unknown", details={"barcode": code[:64]})
