"""The accounting policy sheet as the accountant reads it: what the company can choose, and what the system does the same way for
everyone. A line is a choice only if choosing it changes something. An approval keeps a copy of these texts, so changing any of
them makes earlier approvals "changed since": change VERSION with them."""

VERSION = "2027-01-02.2"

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

# Otherwise a cost is charged twice: when it is estimated, and again when the debt is written off or the replacement given.
CHANGE_ONLY = ("المحاسب يقدّره، ويسجل بقيد الفرق فقط بين تقدير آخر هذه السنة ورصيد الحساب قبلها، حتى لا تُحسب التكلفة مرتين. ومن يصدر قوائم خلال السنة يراجعه لها أيضًا.",
               "The accountant estimates it and enters only the difference between this year-end's estimate and the account's balance, so that no cost is charged twice. "
               "Statements issued during the year need it too.")

# Looked at once a year, before the year is closed (services/estimates.py). The system works out no amount: the accountant enters it, or writes why not.
ESTIMATES = {
    "estimate_credit_losses": (
        ("تقدير خسائر ديون العملاء المتوقعة", "Expected losses on customers' debts"),
        ("ديون قد لا يدفعها العملاء، حتى قبل إعدامها. النظام لا يحسب المبلغ. " + CHANGE_ONLY[0],
         "Debts customers may not pay, before they are written off. The system works out no amount. " + CHANGE_ONLY[1])),
    "estimate_warranty": (
        ("تقدير تكلفة الضمان", "Warranty costs still to come"),
        ("تكلفة استبدال أو إصلاح متوقعة لبضاعة بيعت وما زالت في ضمانها العادي، وليس ضمانًا يدفع العميل ثمنه وحده. النظام لا يحسب المبلغ. " + CHANGE_ONLY[0],
         "Replacements or repairs expected for goods already sold and still under their ordinary warranty, not one the customer pays for separately. The system works out no amount. " + CHANGE_ONLY[1])),
    "estimate_points": (
        ("تقدير نقاط الولاء غير المستخدمة", "Loyalty points not used yet"),
        ("النظام يسجل النقاط خصمًا وقت استخدامها، ولا يحسب التزامًا لما لم يُستخدم منها. " + CHANGE_ONLY[0],
         "The system treats points as a discount when they are used, and works out no liability for those not used yet. " + CHANGE_ONLY[1])),
    "estimate_end_of_service": (
        ("تقدير مكافأة نهاية الخدمة", "End-of-service benefits"),
        ("ما استحقه الموظفون حتى آخر السنة. ما يُستحق دفعه خلال السنة التالية التزام متداول. النظام لا يحسب المبلغ. " + CHANGE_ONLY[0],
         "What employees have earned up to the end of the year. The part due within the next year is a current liability. The system works out no amount. " + CHANGE_ONLY[1])),
}
ASK, NOT_APPLICABLE = "ask", "none"
CHOICES |= {key: (name, about, {ASK: ("يُراجع قبل إقفال كل سنة", "Looked at before each year is closed"), NOT_APPLICABLE: ("لا ينطبق على الشركة", "Does not apply to the company")})
            for key, (name, about) in ESTIMATES.items()}

# how goods are costed is not a choice with a first day: it is settled before the first goods arrive (services/policies.set_stock_method)
STOCK_METHOD = ("طريقة تكلفة البضاعة", "How goods are costed")
STOCK_METHODS = {
    "average": ("المتوسط المرجح", "Weighted average"),
    "fifo": ("الأقدم يخرج أولًا (FIFO)", "First in, first out (FIFO)"),
}
FIFO_FACT = ("تكلفة البضاعة بطريقة الأقدم يخرج أولًا (FIFO)، حسب ترتيب استلامها، لكل مكان تخزين على حدة.",
             "Goods are costed first in, first out, in the order they were received, for each storage place on its own.")
# shown before FIFO is chosen, and lines of the sheet of a company that chose it: its accountant agrees to these
FIFO_RULES = {
    "fifo_example": ("مثال: 10 قطع بدينار، ثم 10 قطع بدينارين، وبيعت 12 قطعة. التكلفة بطريقة FIFO هي 14.000 والباقي 16.000. بالمتوسط تكون التكلفة 18.000 والباقي 12.000.",
                     "Example: 10 pieces at 1.000, then 10 at 2.000, and 12 are sold. By FIFO they cost 14.000 and 16.000 is left. By average they cost 18.000 and 12.000 is left."),
    "fifo_order": ("التكلفة تتبع ترتيب الاستلام، حتى لو كانت التشغيلة أو القطعة المسلّمة للعميل معروفة.",
                   "The cost follows the order of receipt, even when the batch or the piece handed over is known."),
    "fifo_returns": ("مرتجع العميل يرجع بتكلفة آخر ما خرج في فاتورته.", "A customer's return comes back at the cost of the last pieces that left on that invoice."),
    "fifo_losses": ("التالف والمنتهي والناقص في الجرد يخرج بالتكلفة الأقدم. والزائد في الجرد يدخل بمتوسط تكلفة الموجود، أو بآخر تكلفة معروفة إذا لم يبق شيء، أو بصفر إذا لم يدخل المنتج هذا المكان من قبل.",
                    "Damaged, expired and missing pieces leave at the oldest cost. Pieces found in a count come in at the average cost of what is there, or at the last known cost when nothing is left, or at zero where the product was never in stock."),
    "fifo_writedown": ("تخفيض القيمة يُحسب على كل كمية المنتج في المكان، وليس على كل عملية شراء وحدها.",
                       "A write-down is worked out on all the pieces of the product in a place, not on each purchase."),
    "fifo_supplier": ("إذا رجعت للمورد قطع سبق احتساب خروجها، يُسجَّل فرق التكلفة يوم المرتجع على حساب الحركة التي خرجت بها، وهو عادةً تكلفة المبيعات. الفواتير السابقة لا تتغير.",
                      "When pieces already counted as gone are sent back to the supplier, the difference in cost is entered on the day of the return, on the account of the movement they left by, usually cost of sales. "
                      "Earlier invoices stay as they are."),
}

FACTS = {
    "average_cost": ("تكلفة البضاعة بالمتوسط المرجح، لكل مكان تخزين على حدة.", "Goods are costed at the weighted average, for each storage place on its own."),
    "stock_writedown": ("البضاعة المنتهية أو البطيئة لا تنخفض قيمتها تلقائيًا. التخفيض مستند يسجله المحاسب. إذا تحسن السعر بعده، يُسجَّل "
                        "إرجاع القيمة بتاريخ يومه، في حدود الخسارة المسجلة، وللقطع التي ما زالت في المخزون فقط.",
                        "Expired or slow goods are not written down automatically. A write-down is a document the accountant enters. If the price recovers later, the "
                        "value is given back on that day, up to the loss entered, and only for the pieces still in stock."),
    "store_credit": ("رصيد العميل التزام على الشركة حتى يستخدمه.", "Store credit is a liability until the customer uses it."),
    "gift_cards": ("كارت الهدايا المنتهي يظل التزامًا على الشركة، ولا يتحول إلى إيراد.", "An expired gift card stays a liability. It is not released to income."),
    "opening_stock": ("بضاعة أول المدة تُقابَل بحساب الأرصدة الافتتاحية في حقوق الملكية.", "Opening stock is entered against opening balances in equity."),
    "commission": ("عمولة الموظف تُستحق وقت البيع، وليس وقت التحصيل، ولا تُسترد إذا أُعدم الدين.",
                   "A commission is earned at the sale, not at collection, and is not taken back when the debt is written off."),
    "bad_debts": ("الدين المعدوم مصروف تشغيل، ولا يخفض ضريبة المبيعات.", "A debt written off is an operating expense. It does not reduce sales tax."),
    "payment_fees": ("رسوم كي نت وشركات الدفع تُسجل عند التسوية، وليس وقت البيع.", "Fees of K-Net and payment companies are entered at settlement, not at the sale."),
    "sales_tax": ("ضريبة المبيعات لا تُحسب إلا بعد تسجيل الشركة فيها على النظام.", "Sales tax is not calculated until the company is registered for it in the system."),
}
