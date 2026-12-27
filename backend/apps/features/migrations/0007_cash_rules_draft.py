"""The rules of decision 220 of 2026 as read in docs/retail/reviews, all switched off: the platform turns each on after its lawyer agrees."""
from datetime import date
from decimal import Decimal

from django.db import migrations

NOW, LATER = date(2026, 12, 1), date(2027, 1, 20)
NOTE = "Kuwait, decision 220 of 2026"
RULES = [("jewelry", "", "none", 0, True, NOW), ("mobiles", "", "none", 0, True, LATER), ("electronics", "", "none", 0, True, LATER),
         ("computers", "", "none", 0, True, LATER), ("appliances", "", "none", 0, True, LATER), ("pharmacy", "", "whole", 10, False, NOW),
         ("", "exhibition", "none", 0, False, NOW), ("", "kiosk", "none", 0, False, LATER), ("", "market", "part", 50, False, LATER), ("", "coop", "part", 200, False, LATER)]


def draft(apps, schema_editor):
    Activity, CashRule = apps.get_model("features", "Activity"), apps.get_model("features", "CashRule")
    for code, site, mode, amount, buying, starts in RULES:
        act = Activity.objects.filter(code=code).first() if code else None
        if code and act is None:
            continue
        note = NOTE + {"jewelry": ": gold, precious metals and gems, not costume accessories", "appliances": ": not named in it, ask the lawyer first"}.get(code, "")
        CashRule.objects.get_or_create(activity=act, site=site, starts_on=starts, defaults=dict(mode=mode, amount=Decimal(amount), buying=buying, is_active=False, note=note))


class Migration(migrations.Migration):
    dependencies = [("features", "0006_cash_rules")]
    operations = [migrations.RunPython(draft, migrations.RunPython.noop)]
