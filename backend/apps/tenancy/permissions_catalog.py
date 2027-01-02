"""Permission codes (`module.action`) and default role templates. Roles are editable per tenant."""

PERMISSIONS = {
    # tenancy & org
    "org.view": "View company structure",
    "org.manage": "Manage legal entities and branches",
    "users.manage": "Invite users and assign roles",
    # setup (phase 2)
    "catalog.view": "View services and prices",
    "catalog.manage": "Create and edit services and categories",
    "staff.view": "View staff",
    "staff.manage": "Create and edit staff, branches and skills",
    "customers.view": "View customers and beneficiaries",
    "customers.manage": "Create and edit customers and beneficiaries",
    "customers.credit": "Set customers' credit limits and payment terms",
    "customers.writeoff": "Write off customers' debts and cancel a write-off",
    "customers.merge": "Join duplicate customers",
    # operations (phase 3)
    "booking.view": "View appointments and the queue",
    "booking.manage": "Create, move and update appointments",
    "pos.invoices.view": "View invoices of own branches",
    # phase 4
    "inventory.view": "View products and stock",
    "inventory.purchase": "Receive goods, record supplier bills and payments",
    "inventory.order": "Request purchases, ask suppliers for prices and write purchase orders",
    "inventory.order.approve": "Approve purchase requests and purchase orders",
    "inventory.bill.approve": "Approve supplier invoices for the books",
    "pos.giftcards.manage": "Block, reopen and replace gift cards",
    "marketing.manage": "Manage packages, coupons and loyalty settings",
    "commission.pay": "Pay out staff commissions",
    "commission.correct": "Cancel a commission payout or recovery, and waive what an employee owes",   # not with commission.pay: a finance manager gets it by choice
    # POS & operations (implemented in phase 3)
    "pos.sell": "Sell at the POS",
    "pos.discount.line": "Apply discounts within the role limit",
    "pos.discount.override": "Approve discounts above the limit",
    "pos.credit_sale": "Create credit (deferred payment) invoices",
    "pos.return": "Approve returns",
    "catalog.price.change": "Change prices",
    "cash.session.open": "Open/close cash sessions",
    "cash.variance.approve": "Approve cash shortages/overages",
    "report.view.cost_profit": "See cost, margin and profit",
    "commission.view.all": "See all staff commissions",
    "commission.view.own": "See one's own commission in the app",   # not given to employees by default: the company decides
    "inventory.adjust": "Adjust stock",
    "inventory.transfer": "Request, send and receive stock transfers",
    "inventory.transfer.approve": "Approve transfers and settle differences",
    "inventory.count": "Count stock",
    "inventory.count.approve": "Approve stock counts (this corrects the stock)",
    # accounting
    "accounting.view": "View ledger, journals and trial balance",
    "accounting.journal.post": "Create and post manual journal entries",
    "accounting.journal.reverse": "Reverse posted journal entries",
    "accounting.period.close": "Close and reopen fiscal periods",
    "accounting.setup": "Edit chart of accounts and posting mappings",
    "accounting.policies.approve": "Approve the company's accounting policies",
    "reporting.statements.approve": "Approve financial statements",
    "qayd.export": "Prepare and download the Qayd template",
    "qayd.submission.record": "Record Qayd submission, receipt and result",
    "data.export": "Export data",
    "audit.view": "View the audit log",

    # Loyalty & Rewards (الولاء والمكافآت)
    "loyalty.view": "View loyalty programs, memberships and reports",
    "loyalty.manage_programs": "Create, edit and publish loyalty programs and cards",
    "loyalty.earn_rewards": "Record earned points/stamps at the POS",
    "loyalty.redeem_rewards": "Redeem rewards at the POS",
    "loyalty.adjust_balance": "Manually adjust a membership balance (audited)",
    "loyalty.reverse_transaction": "Reverse a loyalty transaction",
}

ALL = set(PERMISSIONS)

# The most a salon manager (org.manage) can do after signing in with a till PIN: running the till. Accounts, users, settings,
# prices, reports and exports need the password, so four digits seen over a shoulder do not open the business.
PIN_MANAGER_MAX = frozenset({
    "catalog.view", "staff.view", "customers.view", "customers.manage", "booking.view", "booking.manage",
    "pos.invoices.view", "pos.sell", "pos.discount.line", "pos.discount.override", "pos.credit_sale", "pos.return",
    "cash.session.open", "cash.variance.approve", "inventory.view", "inventory.purchase", "inventory.transfer", "inventory.count",
    "inventory.order", "loyalty.view", "loyalty.earn_rewards", "loyalty.redeem_rewards",
})

ROLE_TEMPLATES = {
    "owner": {"name_ar": "مالك الشركة", "name_en": "Owner", "permissions": ALL},
    "operations_manager": {"name_ar": "مدير العمليات", "name_en": "Operations manager", "permissions": ALL - {
        "inventory.bill.approve",
        "accounting.journal.post", "accounting.journal.reverse", "accounting.period.close", "accounting.setup",
        "accounting.policies.approve", "reporting.statements.approve", "qayd.export", "qayd.submission.record"}},
    "branch_manager": {"name_ar": "مدير الفرع", "name_en": "Branch manager", "permissions": {
        "org.view", "catalog.view", "staff.view", "customers.view", "customers.manage",
        "booking.view", "booking.manage", "pos.invoices.view", "inventory.view", "inventory.purchase",
        "inventory.transfer", "inventory.transfer.approve", "inventory.count", "inventory.count.approve", "inventory.order",
        "pos.sell", "pos.discount.line", "pos.discount.override", "pos.credit_sale", "pos.return",
        "cash.session.open", "cash.variance.approve", "commission.view.all", "data.export",
        "loyalty.view", "loyalty.earn_rewards", "loyalty.redeem_rewards", "loyalty.adjust_balance", "audit.view"}},
    "cashier": {"name_ar": "كاشير واستقبال", "name_en": "Cashier / reception", "permissions": {
        "catalog.view", "staff.view", "customers.view", "customers.manage",
        "booking.view", "booking.manage", "pos.invoices.view", "inventory.view", "inventory.purchase",
        "pos.sell", "pos.discount.line", "cash.session.open",
        "loyalty.view", "loyalty.earn_rewards", "loyalty.redeem_rewards"}},
    "service_provider": {"name_ar": "مقدم خدمة", "name_en": "Service provider", "permissions": {"catalog.view", "booking.view"}},
    "inventory_officer": {"name_ar": "مسؤول المخزون", "name_en": "Inventory officer", "permissions": {
        "inventory.adjust", "inventory.view", "inventory.purchase", "inventory.transfer", "inventory.count", "inventory.order", "org.view", "catalog.view"}},
    "accountant": {"name_ar": "محاسب", "name_en": "Accountant", "permissions": {
        "org.view", "catalog.view", "pos.invoices.view", "inventory.bill.approve", "accounting.view", "accounting.journal.post", "accounting.policies.approve", "report.view.cost_profit",
        "commission.view.all", "qayd.export", "qayd.submission.record", "data.export"}},
    "finance_manager": {"name_ar": "المدير المالي", "name_en": "Finance manager", "permissions": {
        "customers.credit", "customers.writeoff", "customers.view", "pos.giftcards.manage", "org.view", "pos.invoices.view", "inventory.view", "inventory.purchase", "inventory.order", "inventory.order.approve", "inventory.bill.approve", "commission.pay",
        "accounting.view", "accounting.journal.post", "accounting.journal.reverse",
        "accounting.period.close", "accounting.setup", "accounting.policies.approve", "reporting.statements.approve", "report.view.cost_profit",
        "commission.view.all", "cash.variance.approve", "qayd.export", "qayd.submission.record", "data.export",
        "audit.view"}},
    "auditor": {"name_ar": "مراجع خارجي", "name_en": "External auditor", "permissions": {
        "org.view", "pos.invoices.view", "accounting.view", "report.view.cost_profit", "commission.view.all", "audit.view"}},
}
