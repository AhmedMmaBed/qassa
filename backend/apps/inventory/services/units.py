"""The usual units of measurement. A company adds its own beside them."""
from apps.inventory.models import Unit

# code: (ar, en, how many decimals it is sold in)
STANDARD = {"pc": ("قطعة", "Piece", 0), "carton": ("كرتون", "Carton", 0), "box": ("علبة", "Box", 0), "pack": ("باكيت", "Pack", 0), "dozen": ("درزن", "Dozen", 0),
            "kg": ("كيلو", "Kilogram", 3), "g": ("جرام", "Gram", 0), "l": ("لتر", "Liter", 3), "ml": ("ملي", "Milliliter", 0), "m": ("متر", "Meter", 2), "cm": ("سنتي", "Centimeter", 0)}


def ensure_units(codes):
    have = set(Unit.objects.values_list("code", flat=True))
    for code in codes:
        if code in STANDARD and code not in have:
            ar, en, decimals = STANDARD[code]
            Unit.objects.create(code=code, name_ar=ar, name_en=en, decimals=decimals)
