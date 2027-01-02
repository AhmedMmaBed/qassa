"""The starter list of industries, activities and features. `sync()` only adds what is missing: a row edited in the
console is never overwritten, so it is safe to run on every deploy and in tests."""

# code, ar, en, group, requires, flags: b = baseline, r = regulated, n = not built yet, so off for everyone
FEATURES = [
    ("service_sales", "بيع الخدمات", "Service sales", "sales", [], "b"),
    ("appointments", "الحجوزات", "Appointments", "sales", ["service_sales"], "b"),
    ("product_sales", "بيع المنتجات", "Product sales", "sales", [], "b"),
    ("packages", "الباقات", "Prepaid packages", "sales", ["service_sales"], "b"),
    ("cashier_shifts", "ورديات الكاشير", "Cashier shifts", "sales", [], "b"),
    ("installments", "التقسيط", "Installments", "sales", [], "b"),
    ("offline_pos", "البيع بدون إنترنت", "Offline POS", "sales", [], "b"),
    ("commissions", "عمولات الموظفين", "Staff commissions", "people", [], "b"),
    ("coupons", "الكوبونات", "Coupons", "marketing", [], "b"),
    ("loyalty", "الولاء", "Loyalty programs", "marketing", [], "b"),
    ("purchasing", "المشتريات", "Purchases", "stock", [], "b"),
    ("accounting", "المحاسبة", "Accounting", "finance", [], "b"),
    ("retail_accounting", "محاسبة التجزئة", "Retail accounting", "finance", ["accounting"], ""),
    ("tax", "ضريبة المبيعات", "Sales tax", "finance", ["accounting"], ""),
    ("retail_pos", "كاشير التجزئة", "Retail POS", "sales", ["product_sales", "product_catalogue"], ""),
    ("held_sales", "تعليق الفواتير", "Held sales", "sales", ["retail_pos"], ""),
    ("quotations", "عروض الأسعار", "Quotations", "sales", ["retail_pos"], ""),
    ("exchanges", "الاستبدال", "Exchanges", "sales", ["retail_pos", "store_credit"], ""),
    ("registers", "أكثر من كاشير في الفرع", "Multiple registers", "sales", ["cashier_shifts"], ""),
    ("customer_display", "شاشة العميل", "Customer display", "sales", ["retail_pos"], ""),
    ("product_catalogue", "الأقسام والماركات", "Categories and brands", "products", [], ""),
    ("barcode", "الباركود", "Barcode scanning", "products", ["product_catalogue"], ""),
    ("weighed_products", "منتجات بالوزن", "Weighed products", "products", ["barcode", "units"], ""),
    ("units", "وحدات القياس", "Units of measurement", "products", ["product_catalogue"], ""),
    ("variants", "المقاسات والألوان", "Product variants", "products", ["product_catalogue"], ""),
    ("price_lists", "قوائم الأسعار", "Price lists", "products", ["product_catalogue"], ""),
    ("wholesale_pricing", "أسعار الجملة", "Wholesale pricing", "products", ["price_lists", "customer_groups"], ""),
    ("import_center", "مركز الاستيراد", "Import center", "products", ["product_catalogue"], ""),
    ("warehouses", "المخازن", "Warehouses", "stock", ["product_catalogue"], ""),
    ("stock_transfers", "تحويلات المخزون", "Stock transfers", "stock", ["warehouses"], ""),
    ("stocktaking", "الجرد", "Stocktaking", "stock", ["product_catalogue"], ""),
    ("batches", "التشغيلات", "Batch tracking", "stock", ["product_catalogue"], ""),
    ("expiry", "تواريخ الصلاحية", "Expiry tracking", "stock", ["batches"], ""),
    ("serials", "الأرقام التسلسلية", "Serial numbers", "stock", ["product_catalogue"], ""),
    ("imei", "أرقام IMEI", "IMEI tracking", "stock", ["serials"], ""),
    ("warranty", "الضمان", "Warranty", "stock", ["serials"], ""),
    ("purchase_orders", "أوامر الشراء", "Purchase orders", "stock", ["purchasing"], ""),
    ("landed_cost", "تكاليف الاستيراد", "Landed cost", "stock", ["purchase_orders"], ""),
    ("customer_groups", "مجموعات العملاء", "Customer groups", "marketing", [], ""),
    ("accounting_policies", "اعتماد السياسات المحاسبية", "Accounting policies", "finance", ["accounting"], ""),
    ("fifo_costing", "تكلفة البضاعة: الأقدم أولًا", "First in, first out costing", "finance", ["accounting_policies", "product_catalogue"], ""),
    ("bad_debts", "إعدام الديون", "Bad debts", "finance", ["accounting"], ""),
    ("online_payments", "الدفع الأونلاين", "Online payments", "finance", [], ""),
    ("credit_limits", "حدود الائتمان", "Customer credit limits", "finance", ["customer_groups"], ""),
    ("promotions", "العروض المتقدمة", "Advanced promotions", "marketing", ["product_catalogue"], ""),
    ("gift_cards", "كروت الهدايا", "Gift cards", "marketing", [], ""),
    ("store_credit", "رصيد العميل", "Store credit", "marketing", [], ""),
    ("social_marketing", "التسويق على السوشيال ميديا", "Social media marketing", "marketing", [], ""),
    ("hardware", "الطابعات والأجهزة", "Hardware", "devices", [], ""),
    ("pda", "أجهزة PDA", "PDA access", "devices", ["barcode"], ""),
    ("management_app", "تطبيق الإدارة", "Management app", "devices", [], ""),
    ("retail_reports", "تقارير التجزئة", "Retail reports", "reports", ["product_catalogue"], ""),
    ("insights", "التنبيهات والاقتراحات", "Alerts and suggestions", "reports", ["retail_reports"], ""),
    ("delivery", "التوصيل", "Delivery", "channels", ["ecommerce"], "n"),
    ("ecommerce", "البيع أونلاين", "Online channels", "channels", ["product_catalogue"], "n"),
    ("pharmacy", "صرف الأدوية", "Pharmacy dispensing", "stock", ["batches", "expiry"], "rn"),
]

SALON = [c for c, *_, flags in FEATURES if "b" in flags]
BASE = ["product_sales", "cashier_shifts", "offline_pos", "coupons", "loyalty", "purchasing", "accounting", "retail_accounting", "installments",
        "retail_pos", "held_sales", "exchanges", "store_credit", "registers", "product_catalogue", "barcode", "import_center",
        "stocktaking", "customer_groups", "promotions", "gift_cards", "hardware", "retail_reports", "insights"]
UNITS, CHAIN = ["units", "price_lists"], ["warehouses", "stock_transfers", "purchase_orders"]
FRESH, SERIAL = ["batches", "expiry"], ["serials", "warranty"]
WHOLESALE = [*UNITS, *CHAIN, "wholesale_pricing", "credit_limits", "quotations", "landed_cost"]

INDUSTRIES = [("salons", "الصالونات", "Salons"), ("food", "الأغذية والبقالة", "Food and grocery"),
              ("fashion", "الأزياء", "Fashion"), ("electronics", "الإلكترونيات", "Electronics"),
              ("beauty", "الجمال والعطور", "Beauty and perfume"), ("home", "المنزل والبناء", "Home and building"),
              ("general", "تجزئة عامة ومتخصصة", "General and specialty retail"), ("health", "الصحة", "Health"),
              ("wholesale", "الجملة والتوزيع", "Wholesale and distribution")]

GROCERY = [("مشروبات", "Beverages"), ("ألبان وأجبان", "Dairy"), ("خضار وفواكه", "Fruit and vegetables"), ("معلبات", "Canned food"),
           ("منظفات", "Cleaning")]
CLOTHES = [("رجالي", "Men"), ("نسائي", "Women"), ("أطفال", "Kids"), ("إكسسوارات", "Accessories")]
DEVICES = [("أجهزة", "Devices"), ("إكسسوارات", "Accessories"), ("قطع غيار", "Spare parts")]
FOOD_UNITS = ["pc", "carton", "box", "pack", "kg", "g", "l"]
PIECES = ["pc", "box", "pack"]
LENGTHS = ["pc", "box", "m", "cm", "kg", "l"]

# industry, code, ar, en, mode, extra features, categories, units
ACTIVITIES = [
    ("food", "grocery", "بقالة", "Grocery store", "fast", [*UNITS, "weighed_products", *FRESH], GROCERY, FOOD_UNITS),
    ("food", "minimarket", "ميني ماركت", "Minimarket", "touch", [*UNITS, "weighed_products", *FRESH], GROCERY, FOOD_UNITS),
    ("food", "supermarket", "سوبرماركت", "Supermarket", "fast", [*UNITS, "weighed_products", *FRESH, *CHAIN, "customer_display"], GROCERY, FOOD_UNITS),
    ("food", "hypermarket", "هايبرماركت", "Hypermarket", "fast", [*UNITS, "weighed_products", *FRESH, *CHAIN, "customer_display", "landed_cost"], GROCERY, FOOD_UNITS),
    ("food", "convenience", "متجر سريع", "Convenience store", "fast", [*UNITS, *FRESH], GROCERY, FOOD_UNITS),
    ("food", "bakery", "مخبز", "Bakery", "touch", [*UNITS, "weighed_products", *FRESH], [("مخبوزات", "Bread"), ("حلويات", "Sweets")], FOOD_UNITS),
    ("fashion", "clothing", "ملابس", "Fashion and clothing", "fashion", ["variants", "price_lists", *CHAIN], CLOTHES, PIECES),
    ("fashion", "shoes", "أحذية وإكسسوارات", "Shoes and accessories", "fashion", ["variants", "price_lists", *CHAIN], CLOTHES, PIECES),
    ("fashion", "sports", "مستلزمات رياضية", "Sports equipment", "fashion", ["variants", "price_lists"], [("ملابس", "Clothing"), ("أجهزة", "Equipment")], PIECES),
    ("electronics", "electronics", "إلكترونيات", "Electronics", "electronics", [*SERIAL, "price_lists", *CHAIN], DEVICES, PIECES),
    ("electronics", "mobiles", "هواتف", "Mobile phones", "electronics", [*SERIAL, "imei", "price_lists", *CHAIN], DEVICES, PIECES),
    ("electronics", "computers", "كمبيوتر وملحقاته", "Computers and accessories", "electronics", [*SERIAL, "price_lists", *CHAIN], DEVICES, PIECES),
    ("electronics", "appliances", "أجهزة منزلية", "Home appliances", "electronics", [*SERIAL, "price_lists", *CHAIN], DEVICES, PIECES),
    ("beauty", "perfumes", "عطور", "Perfumes", "touch", ["variants", *FRESH, "price_lists"], [("عطور", "Perfumes"), ("بخور", "Incense")], ["pc", "box", "ml"]),
    ("beauty", "cosmetics", "مستحضرات تجميل", "Cosmetics", "touch", ["variants", *FRESH, "price_lists"], [("مكياج", "Makeup"), ("عناية", "Care")], PIECES),
    ("beauty", "beauty_products", "منتجات العناية", "Beauty products", "touch", ["variants", *FRESH, "price_lists"], [("شعر", "Hair"), ("بشرة", "Skin")], PIECES),
    ("general", "jewelry", "مجوهرات وإكسسوارات", "Jewelry and accessories", "electronics", ["serials", "warranty", "weighed_products", "units"], [("خواتم", "Rings"), ("سلاسل", "Necklaces")], ["pc", "g"]),
    ("general", "watches", "ساعات", "Watches", "electronics", [*SERIAL], [("ساعات", "Watches"), ("سيور", "Straps")], PIECES),
    ("general", "general_retail", "تجزئة عامة", "General retail", "touch", [*UNITS], [("عام", "General")], PIECES),
    ("general", "gifts", "هدايا", "Gift store", "touch", ["variants"], [("هدايا", "Gifts"), ("تغليف", "Wrapping")], PIECES),
    ("general", "toys", "ألعاب", "Toys", "touch", ["variants"], [("ألعاب", "Toys")], PIECES),
    ("general", "stationery", "قرطاسية ومكتبات", "Stationery and books", "fast", [*UNITS], [("قرطاسية", "Stationery"), ("كتب", "Books")], ["pc", "box", "pack", "dozen"]),
    ("general", "pets", "مستلزمات حيوانات", "Pet supplies", "touch", [*UNITS, *FRESH], [("طعام", "Food"), ("مستلزمات", "Supplies")], FOOD_UNITS),
    ("general", "flowers", "زهور", "Flowers", "touch", [], [("زهور", "Flowers"), ("تنسيقات", "Arrangements")], PIECES),
    ("home", "furniture", "أثاث", "Furniture", "electronics", ["variants", *CHAIN, "warranty", "serials", "quotations", "price_lists"], [("أثاث", "Furniture")], PIECES),
    ("home", "home_supplies", "مستلزمات منزلية", "Home supplies", "touch", [*UNITS, "variants"], [("مطبخ", "Kitchen"), ("منزل", "Home")], PIECES),
    ("home", "hardware_store", "عدد وأدوات", "Hardware store", "fast", [*UNITS, "variants", "quotations"], [("عدد", "Tools"), ("كهرباء", "Electrical")], LENGTHS),
    ("home", "building_materials", "مواد بناء", "Building materials", "wholesale", [*WHOLESALE], [("مواد بناء", "Building materials")], LENGTHS),
    ("general", "auto_parts", "قطع غيار سيارات", "Auto spare parts", "fast", [*UNITS, *CHAIN, "quotations", "serials", "warranty"], [("قطع غيار", "Parts"), ("زيوت", "Oils")], ["pc", "box", "l"]),
    ("health", "wellness", "صحة وعافية", "Health and wellness", "touch", [*FRESH, "price_lists"], [("مكملات", "Supplements")], PIECES),
    ("health", "pharmacy", "صيدلية", "Pharmacy", "fast", [*UNITS, *FRESH], [("عناية", "Care")], ["pc", "box", "pack"]),
    ("wholesale", "wholesale", "جملة", "Wholesale", "wholesale", WHOLESALE, [("عام", "General")], ["pc", "carton", "box", "dozen", "kg"]),
    ("wholesale", "distribution", "توزيع", "Distribution", "wholesale", WHOLESALE, [("عام", "General")], ["pc", "carton", "box", "dozen", "kg"]),
    ("general", "retail_chain", "سلسلة متاجر", "Multi-branch retail chain", "fast", [*UNITS, "variants", *CHAIN, "customer_display", "landed_cost"], [("عام", "General")], ["pc", "carton", "box", "kg"]),
]
SALONS = [("kids", "kids_salon", "صالون أطفال", "Kids salon"), ("men", "mens_salon", "صالون رجالي", "Men's salon"),
          ("women", "womens_salon", "صالون نسائي", "Women's salon")]


def sync(get_model):
    """`get_model(name)` lets a migration pass its historical models."""
    Industry, Feature, Activity = get_model("Industry"), get_model("Feature"), get_model("Activity")
    for i, (code, ar, en, group, requires, flags) in enumerate(FEATURES):
        Feature.objects.get_or_create(code=code, defaults=dict(name_ar=ar, name_en=en, group=group, requires=requires, sort=i,
                                                               baseline="b" in flags, regulated="r" in flags, is_active="n" not in flags))
    ind = {code: Industry.objects.get_or_create(code=code, defaults=dict(name_ar=ar, name_en=en, sort=i))[0]
           for i, (code, ar, en) in enumerate(INDUSTRIES)}
    for i, (btype, code, ar, en) in enumerate(SALONS):
        Activity.objects.get_or_create(code=code, defaults=dict(industry=ind["salons"], name_ar=ar, name_en=en, business_type=btype,
                                                                pos_mode="salon", features=SALON, sort=i))
    for i, (industry, code, ar, en, mode, extra, cats, units) in enumerate(ACTIVITIES, start=10):
        Activity.objects.get_or_create(code=code, defaults=dict(
            industry=ind[industry], name_ar=ar, name_en=en, business_type="retail", pos_mode=mode, sort=i, regulated=code == "pharmacy",
            features=list(dict.fromkeys([*BASE, *extra])), categories=[list(c) for c in cats], units=list(units)))
