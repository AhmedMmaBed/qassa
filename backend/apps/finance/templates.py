"""Accounts a retail company may add to its chart. Nothing is added by itself: an accountant picks a template.
(code, name_ar, name_en, type, parent code, control, role)

Until a role below has an account of its own, its entries go where they always went (posting rules in docs/retail/ACCOUNTING_RULES)."""

LOSSES = [
    ("5104", "بضاعة منتهية الصلاحية", "Expired goods", "expense", "5", False, "EXPIRY_LOSSES"),
    ("5105", "فروق الجرد", "Stock count differences", "expense", "5", False, "COUNT_DIFFERENCES"),
    ("5106", "بضاعة مفقودة في النقل", "Goods lost in transit", "expense", "5", False, "TRANSIT_LOSSES"),
]
WARRANTY = [("5107", "تكلفة الضمان", "Warranty replacements", "expense", "5", False, "WARRANTY_COSTS")]
STORE = [("5310", "أكياس وتغليف", "Bags and packing", "expense", "5", False, None),
         ("5311", "نقل وتوصيل", "Transport and delivery", "expense", "5", False, None)]
TAX = [
    ("1160", "ضريبة مدفوعة للموردين", "Input tax", "asset", "11", False, "TAX_INPUT"),
    ("2150", "ضريبة محصلة من العملاء", "Output tax", "liability", "21", True, "TAX_OUTPUT"),
    ("2151", "ضريبة مستحقة للجهة الضريبية", "Tax due to the authority", "liability", "21", False, "TAX_PAYABLE"),
]

TEMPLATES = {
    "retail": ("تجزئة عامة", "General retail", [*LOSSES, *STORE]),
    "food": ("أغذية وبقالة", "Food and grocery", [*LOSSES, *STORE, ("5312", "تبريد وصيانة ثلاجات", "Refrigeration", "expense", "5", False, None)]),
    "fashion": ("ملابس وأحذية", "Fashion", [*LOSSES, *STORE, ("5313", "تعديلات وخياطة", "Alterations", "expense", "5", False, None)]),
    "electronics": ("إلكترونيات", "Electronics", [*LOSSES, *WARRANTY, *STORE, ("5314", "إصلاحات", "Repairs", "expense", "5", False, None)]),
    "wholesale": ("جملة وتوزيع", "Wholesale", [*LOSSES, *STORE, ("5315", "ديون معدومة", "Bad debts", "expense", "5", False, None),
                                               ("5316", "أسطول ووقود", "Vehicles and fuel", "expense", "5", False, None)]),
}
OPTIONAL_ROLES = [r for _, _, _, _, _, _, r in [*LOSSES, *WARRANTY, *TAX]]
