"""The plans sold to shops, beside the salons' own. Added by `manage.py shop_plans`, never by a migration: a visible plan is a
public price, so the owner decides when a server starts selling them. A plan that exists is left as the console has it."""
from django.db import transaction

from apps.features.services import manage
from apps.platform.models import Plan

# Every shop needs what its kind of goods needs, so weight, expiry, sizes and serial numbers are in the first plan too.
BASIC = ["product_catalogue", "retail_pos", "barcode", "held_sales", "exchanges", "store_credit", "import_center", "stocktaking", "units", "weighed_products",
         "variants", "batches", "expiry", "serials", "imei", "warranty", "hardware", "retail_reports", "retail_accounting", "tax"]
PRO = [*BASIC, "registers", "warehouses", "stock_transfers", "purchase_orders", "price_lists", "customer_groups", "promotions", "gift_cards", "quotations",
       "customer_display", "insights"]
CHAINS = [*PRO, "wholesale_pricing", "credit_limits", "landed_cost", "pda", "management_app"]

# code, ar, en, price, branches, people, tills in the whole company, most popular, features, lines on the pricing page.
# The phone apps are not published yet, so the pricing lines do not mention them.
PLANS = [
    ("shop-basic", "أساسي للمحلات", "Shop Basic", "15.000", 1, 3, 1, False, BASIC,
     ["كاشير سريع بالباركود", "استبدال ومرتجع وتعليق الفواتير", "صلاحية وميزان ومقاسات وأرقام تسلسلية", "جرد واستيراد من إكسل", "تقارير المبيعات والمخزون",
      "بيع دون إنترنت"],
     ["Fast barcode till", "Exchanges, returns and held invoices", "Expiry, weight, sizes and serial numbers", "Stock counts and Excel import",
      "Sales and stock reports", "Offline selling"]),
    ("shop-pro", "احترافي للمحلات", "Shop Pro", "29.000", 3, 10, 9, True, PRO,
     ["كل مميزات أساسي المحلات", "مخازن وتحويلات بين الفروع", "طلبات الشراء", "عروض تلقائية وكروت هدايا", "قوائم أسعار وعروض أسعار", "تنبيهات النقص والراكد"],
     ["Everything in Shop Basic", "Warehouses and transfers", "Purchase orders", "Automatic offers and gift cards", "Price lists and quotations",
      "Low and slow stock alerts"]),
    ("shop-chains", "سلاسل المحلات", "Shop Chains", "69.000", 10, 99, None, False, CHAINS,
     ["كل مميزات احترافي المحلات", "أسعار الجملة", "حدود ائتمان للعملاء", "تكلفة الشحن والجمارك على البضاعة"],
     ["Everything in Shop Pro", "Wholesale prices", "Customer credit limits", "Freight and customs in the cost of goods"]),
]


@transaction.atomic
def add(*, show: bool) -> list[str]:
    """Adds the plans that are missing and returns their codes."""
    added = []
    for i, (code, ar, en, price, branches, people, tills, popular, features, lines_ar, lines_en) in enumerate(PLANS, start=11):
        plan, new = Plan.objects.get_or_create(code=code, defaults=dict(
            business=Plan.Business.SHOP, name_ar=ar, name_en=en, monthly_price=price, max_branches=branches, max_staff=people, sort=i, highlight=popular,
            yearly_months=10, branch_price="8.000", register_price=None if tills is None else "4.000", pda_price=None if "pda" in features else "5.000", is_active=show, features_ar=lines_ar, features_en=lines_en))
        if new:
            manage.set_plan(plan, codes=features, limits={"users": None if people >= 99 else people, "registers": tills}, actor=None)
            added.append(code)
    return added
