"""Tobacco (law 15 of 1995, health decision 237 of 2026) and energy drinks (commerce decision 29 of 2026), all switched off until the platform's lawyer agrees."""
from datetime import date

from django.db import migrations

NOW, LATER = date(2026, 12, 1), date(2027, 1, 1)
RULES = [("tobacco", NOW, dict(min_age=21, note="Kuwait, law 15 of 1995")),
         ("tobacco", LATER, dict(min_age=21, not_sites=["kiosk", "exhibition"], not_activities=["grocery", "pharmacy"], no_offers=True, note="Kuwait, health decision 237 of 2026")),
         ("energy", NOW, dict(min_age=18, only_sites=["coop"], not_activities=["grocery"], no_offers=True, note="Kuwait, commerce decision 29 of 2026"))]


def draft(apps, schema_editor):
    for goods, starts, rest in RULES:
        apps.get_model("features", "GoodsRule").objects.get_or_create(goods=goods, starts_on=starts, defaults={**rest, "is_active": False})


class Migration(migrations.Migration):
    dependencies = [("features", "0008_goods_rules")]
    operations = [migrations.RunPython(draft, migrations.RunPython.noop)]
