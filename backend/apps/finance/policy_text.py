"""The accounting policy sheet as the accountant reads it: what the company can choose, and what the system does the same way for
everyone. A line is a choice only if choosing it changes something. An approval keeps a copy of these texts, so changing any of
them makes earlier approvals "changed since": change VERSION with them."""

VERSION = "2026-12-31.2"

STATEMENT = ("راجعت السياسات المحاسبية المكتوبة في هذه الورقة، وهي السياسات المختارة لهذه الشركة.",
             "I have reviewed the accounting policies on this sheet. They are the policies chosen for this company.")

# key: (name, help, {value: name}); the first value is what the system does when nothing was chosen
CHOICES = {
    "inventory_losses": (
        ("خسائر المخزون في قائمة الدخل", "Stock losses in the income statement"),
        ("تحدد هل التالف والمنتهي والمخفّض من البضاعة، والمفقود في النقل، يقلل مجمل الربح. تكلفة الضمان ليست منها إذا كان لها حساب خاص. صافي الربح لا يتغير، ولا يتغير أي قيد. كل قائمة تتبع الاختيار الساري في آخر يوم فيها. وقبل "
         "أول اختيار، يضع نموذج وزارة التجارة خسائر المخزون ضمن تكلفة المبيعات، وبعده يتبع النموذج الاختيار.",
         "Decides whether damaged, expired and written-down goods, and goods lost in transit, reduce gross profit. Warranty costs are not among them when they have an account of their own. Net profit and the entries stay the same. A statement follows the choice in "
         "force on its last day. Before a first choice the Ministry of Commerce form puts stock losses in cost of sales; after it, the form follows the choice."),
        {"count_only": ("فروق الجرد فقط ضمن تكلفة المبيعات", "Only count differences are in cost of sales"),
         "all": ("كل خسائر المخزون ضمن تكلفة المبيعات", "All stock losses are in cost of sales")}),
    "kept_deposit": (
        ("العربون المحتفظ به بعد إلغاء متأخر أو عدم حضور", "A deposit kept after a late cancellation or a no-show"),
        ("الحساب الذي يُسجَّل فيه العربون يوم الاحتفاظ به. القيود السابقة لا تتغير.", "The account a deposit is entered on, the day it is kept. Earlier entries stay as they are."),
        {"other_income": ("إيرادات أخرى", "Other income"), "service_revenue": ("إيراد الخدمات", "Service revenue")}),
}

# how goods are costed is not a choice with a first day: it is settled before the first goods arrive (services/policies.set_stock_method)
STOCK_METHOD = ("طريقة تكلفة البضاعة", "How goods are costed")
STOCK_METHODS = {
    "average": ("المتوسط المرجح", "Weighted average"),
    "fifo": ("الأقدم يخرج أولًا (FIFO)", "First in, first out (FIFO)"),
}
FIFO_FACT = ("تكلفة البضاعة بطريقة الأقدم يخرج أولًا (FIFO)، حسب ترتيب استلامها، لكل مكان تخزين على حدة.",
             "Goods are costed first in, first out, in the order they were received, for each storage place on its own.")

FACTS = {
    "average_cost": ("تكلفة البضاعة بالمتوسط المرجح، لكل مكان تخزين على حدة.", "Goods are costed at the weighted average, for each storage place on its own."),
    "stock_writedown": ("البضاعة المنتهية أو البطيئة لا تنخفض قيمتها تلقائيًا. التخفيض مستند يسجله المحاسب. إذا تحسن السعر بعده، يُسجَّل "
                        "إرجاع القيمة بتاريخ يومه، في حدود الخسارة المسجلة، وللقطع التي ما زالت في المخزون فقط.",
                        "Expired or slow goods are not written down automatically. A write-down is a document the accountant enters. If the price recovers later, the "
                        "value is given back on that day, up to the loss entered, and only for the pieces still in stock."),
    "credit_losses": ("النظام لا يحسب مخصصًا للخسائر المتوقعة من ديون العملاء. المحاسب يقدّره ويسجله بقيد.",
                      "The system calculates no allowance for expected losses on customers' debts. The accountant estimates it and enters it."),
    "warranty": ("النظام لا يحسب مخصصًا للضمان. المحاسب يقدّره ويسجله بقيد.", "The system calculates no warranty provision. The accountant estimates it and enters it."),
    "points": ("نقاط الولاء خصم وقت استخدامها، والنظام لا يحسب التزامًا للنقاط غير المستخدمة.",
               "Loyalty points are a discount when they are used. The system calculates no liability for unused points."),
    "end_of_service": ("النظام لا يحسب مكافأة نهاية الخدمة. المحاسب يقدّرها ويسجلها بقيد.",
                       "The system does not calculate end-of-service benefits. The accountant estimates them and enters them."),
    "store_credit": ("رصيد العميل التزام على الشركة حتى يستخدمه.", "Store credit is a liability until the customer uses it."),
    "gift_cards": ("كارت الهدايا المنتهي يظل التزامًا على الشركة، ولا يتحول إلى إيراد.", "An expired gift card stays a liability. It is not released to income."),
    "opening_stock": ("بضاعة أول المدة تُقابَل بحساب الأرصدة الافتتاحية في حقوق الملكية.", "Opening stock is entered against opening balances in equity."),
    "commission": ("عمولة الموظف تُستحق وقت البيع، وليس وقت التحصيل، ولا تُسترد إذا أُعدم الدين.",
                   "A commission is earned at the sale, not at collection, and is not taken back when the debt is written off."),
    "bad_debts": ("الدين المعدوم مصروف تشغيل، ولا يخفض ضريبة المبيعات.", "A debt written off is an operating expense. It does not reduce sales tax."),
    "payment_fees": ("رسوم كي نت وشركات الدفع تُسجل عند التسوية، وليس وقت البيع.", "Fees of K-Net and payment companies are entered at settlement, not at the sale."),
    "sales_tax": ("ضريبة المبيعات لا تُحسب إلا بعد تسجيل الشركة فيها على النظام.", "Sales tax is not calculated until the company is registered for it in the system."),
}
