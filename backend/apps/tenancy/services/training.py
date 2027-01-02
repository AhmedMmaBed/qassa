"""Training mode: a new salon sells, buys and books for practice, then its owner goes live — once.

Going live erases what was done in training and keeps the setup. Every table that belongs to a company is listed in
exactly one of ERASED and KEPT (a test fails when a new table is in neither)."""
from django.db import connection, transaction
from django.utils import timezone
from psycopg import sql

from apps.audit.services.log import record as audit
from apps.core.errors import DomainError
from apps.tenancy.models import Tenant

ERASED = [
    "orders_orderline", "orders_order", "orders_quoterequest", "orders_tradekey",
    "inventory_stocktask", "inventory_stockcountentry", "inventory_stockcountline", "inventory_stockcountmember", "inventory_stockcount",
    "inventory_stocktransferline", "inventory_stocktransfer", "inventory_warrantyevent", "inventory_warrantyclaim",
    "inventory_stockmoveserial", "inventory_serial", "inventory_stockmovebatch", "inventory_batchlevel", "inventory_batch",
    "loyalty_promotionuse", "pos_giftcardentry", "pos_giftcard", "pos_storecreditentry", "pos_quotation", "pos_heldsale", "pos_cashmovement",
    "pos_baddebtback", "pos_baddebt", "pos_installment", "pos_installmentplan", "pos_latecash", "pos_offlinesale", "pos_payment", "pos_creditnoteline", "pos_creditnote",
    "pos_invoiceline", "pos_invoice", "accounting_cashtransfer", "pos_cashsession",
    "payments_onlinerefund", "payments_onlinepayment", "payments_gatewayevent",
    "booking_appointmentitem", "booking_appointment",
    "inventory_landedcostline", "inventory_landedcost", "inventory_supplierrefund", "inventory_supplierreturnline",
    "inventory_supplierpayment", "inventory_supplierreturn", "inventory_supplierbill", "inventory_goodsreceiptline", "inventory_goodsreceipt",
    "inventory_purchaseorderline", "inventory_purchaseorder", "inventory_supplierquoteline", "inventory_supplierquote", "inventory_rfqline", "inventory_rfq",
    "inventory_purchaserequestline", "inventory_purchaserequest",
    "inventory_layeruse", "inventory_stocklayer", "inventory_stockvaluechange", "inventory_stockmove", "inventory_stocklevel",
    "loyalty_loyaltyledger", "loyalty_loyaltymembership", "loyalty_pointsentry", "loyalty_customerpackage",
    "staff_commissionentry", "staff_tippayout",
    "finance_taxpayment", "finance_taxfiling", "finance_methodsettlement", "accounting_clearingsettlement", "accounting_reportversion", "accounting_expense", "accounting_fixedasset",
    "accounting_journalline", "accounting_journalentry",
    "notifications_feedback", "notifications_whatsappmessage", "notifications_alertread", "notifications_alert",
    "customers_otpchallenge", "customers_beneficiary", "customers_customeraddress", "customers_consentevent", "customers_customer",
    "core_numbersequence", "core_outboxevent",
]
KEPT = [
    "tenancy_branch", "tenancy_legalentity", "tenancy_membership", "tenancy_membershipbranch", "tenancy_role", "tenancy_salonsettings", "tenancy_branchtillsettings",
    "catalog_service", "catalog_servicecategory", "catalog_serviceprice",
    "staff_staffmember", "staff_staffbranch", "staff_staffskill", "staff_timeoff", "staff_workinghours",
    "inventory_product", "inventory_supplier", "inventory_productcategory", "inventory_brand", "inventory_unit", "inventory_productunit",
    "inventory_barcode", "inventory_scaleformat", "inventory_bundleitem", "inventory_supplieritem", "inventory_pricelist", "inventory_pricelistitem",
    "inventory_pricechange", "customers_customergroup", "customers_customersegment", "inventory_warehouse", "inventory_buyingsettings", "inventory_stocklocation", "inventory_productlocation",
    "imports_importjob", "pos_paymentmethod", "pos_posdevice", "pos_register", "pos_posdisplay", "pos_hardwaredevice", "pos_deviceevent",
    "loyalty_promotion", "loyalty_promotionitem", "loyalty_earnrule", "loyalty_coupon", "loyalty_loyaltyprogram", "loyalty_loyaltyprogramversion", "loyalty_loyaltysettings", "loyalty_packageplan",
    "accounting_account", "accounting_accountrolemapping", "accounting_fiscalperiod", "accounting_fiscalyear", "accounting_xbrlmapping", "finance_taxsetup", "finance_taxrate",
    "finance_accountingpolicy", "finance_policyapproval",
    "notifications_messagingsettings", "notifications_alertpreference", "notifications_whatsappchannel", "social_socialaccount", "storefront_shop", "storefront_sizechart", "storefront_listing", "storefront_photo", "storefront_design", "storefront_picture", "storefront_preview", "orders_deliveryzone", "orders_slot",
    "payments_gatewayaccount", "payments_kycaccesslink", "payments_kycdocument",
    "platform_platforminvoice", "platform_signup", "platform_lead", "platform_subscription", "platform_supportaccess", "platform_supportticket", "platform_tenantdomain",
    "features_tenantprofile", "features_tenantfeature", "features_featuregrant", "features_tenantlimit",
    "features_branchprofile", "features_branchfeature",
    "audit_auditlog",            # append-only: training is part of the history
    "core_idempotencyrecord",    # so a training request sent again is still answered, not carried out
]


def in_training(tenant_id) -> bool:
    return bool(tenant_id) and Tenant.objects.filter(id=tenant_id, training=True).exists()


def go_live(tenant_id: int, *, actor) -> Tenant:
    """Erase the training work and switch to live, all or nothing. There is no way back."""
    from apps.accounting.models import FiscalPeriod
    from apps.loyalty.models import Coupon
    with transaction.atomic():
        # every insert for this company takes a key lock on this row: sales in progress finish first, new ones wait
        tenant = Tenant.objects.select_for_update().get(id=tenant_id)
        if not tenant.training:
            raise DomainError(code="already_live")
        counts = {}
        with connection.cursor() as c:
            c.execute("SELECT set_config('qassa.training_reset', %s, true)", [str(tenant.id)])
            c.execute("SET CONSTRAINTS ALL DEFERRED")
            # setup made for one practice customer goes with that customer
            c.execute("DELETE FROM loyalty_coupon WHERE tenant_id = %s AND customer_id IS NOT NULL", [tenant.id])
            c.execute("DELETE FROM inventory_pricelistitem WHERE price_list_id IN (SELECT id FROM inventory_pricelist WHERE tenant_id = %s AND customer_id IS NOT NULL)", [tenant.id])
            c.execute("DELETE FROM inventory_pricelist WHERE tenant_id = %s AND customer_id IS NOT NULL", [tenant.id])
            for table in ERASED:
                # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- table names come from the ERASED constant, quoted by psycopg Identifier; no user input
                c.execute(sql.SQL("DELETE FROM {} WHERE tenant_id = %s").format(sql.Identifier(table)), [tenant.id])
                if c.rowcount:
                    counts[table] = c.rowcount
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")   # anything still pointing at an erased row fails here
            c.execute("SELECT set_config('qassa.training_reset', '', true)")
        Coupon.unscoped.filter(tenant=tenant).update(used_count=0)
        FiscalPeriod.unscoped.filter(tenant=tenant).update(status=FiscalPeriod.Status.OPEN, closed_at=None, closed_by=None)
        tenant.training, tenant.live_at = False, timezone.now()
        tenant.save(update_fields=["training", "live_at"])
        audit("tenant.went_live", tenant_id=tenant.id, actor=actor, obj=tenant, data={"erased": counts})
    return tenant
