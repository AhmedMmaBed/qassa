"""Each stock level keeps its value in fils. It starts at what the stock card shows today (quantity × average cost): no movement,
entry or average cost is changed, so a difference left by the old rounding stays visible in check_books until it is corrected.
Values are rounded along a running total per legal entity and kind of product: they add up to the total shown before, to the fils.
A supplier's discount could push an average cost below zero before this version. Such a level starts at zero, value and average:
the new rule refuses a shelf worth less than nothing, and the upgrade would stop. One update per row: a second one would block the new rule. The difference shows in check_books like the others."""
from django.db import migrations, models

START = """
UPDATE inventory_stocklevel t SET avg_cost = greatest(t.avg_cost, 0), value = round(r.upto, 3) - round(r.upto - r.worth, 3)
FROM (SELECT l.id, l.qty * greatest(l.avg_cost, 0) AS worth,
             sum(l.qty * greatest(l.avg_cost, 0)) OVER (PARTITION BY b.legal_entity_id, p.kind ORDER BY l.id ROWS UNBOUNDED PRECEDING) AS upto
      FROM inventory_stocklevel l JOIN tenancy_branch b ON b.id = l.branch_id JOIN inventory_product p ON p.id = l.product_id
      WHERE l.qty > 0 OR l.avg_cost < 0) r
WHERE r.id = t.id;
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0004_supplier_cash_payment")]
    operations = [
        migrations.AddField("stocklevel", "value", models.DecimalField(decimal_places=3, max_digits=18, default=0, db_default=0)),
        migrations.RunSQL(START, migrations.RunSQL.noop),
        migrations.AddConstraint("stocklevel", models.CheckConstraint(
            condition=models.Q(value__gte=0) & (models.Q(qty__gt=0) | models.Q(value=0)), name="stock_empty_is_worth_nothing")),
    ]
