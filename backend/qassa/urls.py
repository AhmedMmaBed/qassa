from django.conf import settings
from django.http import JsonResponse
from django.contrib import admin
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView

from apps.accounting.api import views as acc
from apps.accounting.api import finance_views as fin
from apps.accounting.api import treasury_views as trs
from apps.identity.api import views as auth
from apps.tenancy.api import pin
from apps.tenancy.api.training import GoLiveView
from apps.platform.api import views as plat
from apps.tenancy.api import views as org
from apps.tenancy.api import users as usr
from apps.tenancy.api.public import PublicManifestView, PublicSalonView
from apps.booking.api import views as bk
from apps.catalog.api import views as cat
from apps.inventory.api import views as inv
from apps.loyalty.api import views as loy
from apps.loyalty.api import rewards as rew
from apps.core.api_import import ImportView
from apps.payments.api import views as pay
from apps.notifications.api.feedback import FeedbackListView, PublicFeedbackView
from apps.notifications.api.views import (InvoiceWhatsAppView, MessagingSettingsView, WhatsAppActionView, WhatsAppReadyView,
                                          WhatsAppView)
from apps.pos.api import views as pos
from apps.customers.api import app as capp
from apps.platform.api import console as con
from apps.platform.api.site_parts import PublicSitePartView
from apps.pos.api import report_views as rep
from apps.customers.api import views as cust
from apps.staff.api import views as stf

api = "api/v1/"


def version(_request):
    return JsonResponse({"version": settings.QASSA_VERSION, "channel": settings.QASSA_CHANNEL})


urlpatterns = [
    path("api/v1/version", version),
    path(api + "public/salon", PublicSalonView.as_view()),
    path(api + "public/salons/<slug:slug>", PublicSalonView.as_view()),
    path(api + "public/manifest", PublicManifestView.as_view()),
    # Django admin signs in with a password only (no second factor, no login throttle): development only
    *([path("admin/", admin.site.urls)] if settings.DEBUG or settings.ENVIRONMENT in {"development", "test"} else []),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularRedocView.as_view(url_name="schema")),
    # identity
    path(api + "auth/csrf", auth.CsrfView.as_view()),
    path(api + "auth/login", auth.LoginView.as_view()),
    path(api + "auth/mfa/setup", auth.MfaSetupView.as_view()),
    path(api + "auth/mfa/verify", auth.MfaVerifyView.as_view()),
    path(api + "auth/mfa/whatsapp", auth.MfaWhatsAppView.as_view()),
    path(api + "auth/devices", auth.TrustedDevicesView.as_view()),
    path(api + "auth/mfa/preference", auth.MfaPreferenceView.as_view()),
    path(api + "auth/password/set", auth.SetPasswordView.as_view()),
    path(api + "auth/password/forgot", auth.ForgotPasswordView.as_view()),
    path(api + "auth/password/change", auth.ChangePasswordView.as_view()),
    path(api + "auth/logout", auth.LogoutView.as_view()),
    path(api + "auth/me", auth.MeView.as_view()),
    path(api + "auth/pin", pin.SetPinView.as_view()),
    path(api + "auth/pin/login", pin.PinLoginView.as_view()),
    path(api + "pos/devices/staff", pin.DeviceStaffView.as_view()),
    # tenant-scoped (X-Tenant header)
    path(api + "org", org.OrgView.as_view()),
    path(api + "accounting/accounts", acc.AccountListView.as_view()),
    path(api + "accounting/journal-entries", acc.JournalEntryListCreateView.as_view()),
    path(api + "accounting/journal-entries/<int:pk>/reverse", acc.JournalEntryReverseView.as_view()),
    path(api + "accounting/trial-balance", acc.TrialBalanceView.as_view()),
    path(api + "accounting/xbrl", acc.XbrlReportView.as_view()),
    path(api + "accounting/expenses", fin.ExpensesView.as_view()),
    path(api + "accounting/expenses/<int:pk>/pay", fin.ExpensePayView.as_view()),
    path(api + "accounting/assets", fin.AssetsView.as_view()),
    path(api + "accounting/depreciation", fin.DepreciationView.as_view()),
    path(api + "accounting/settlements", fin.SettlementsView.as_view()),
    path(api + "accounting/income-statement", fin.IncomeStatementView.as_view()),
    path(api + "accounting/balance-sheet", fin.BalanceSheetView.as_view()),
    path(api + "accounting/treasury", trs.TreasuryView.as_view()),
    path(api + "accounting/transfers", trs.TransfersView.as_view()),
    path(api + "accounting/transfers/<int:pk>/<str:action>", trs.TransferActionView.as_view()),
    path(api + "accounting/deferred-revenue", fin.DeferredRevenueView.as_view()),
    path(api + "accounting/expenses/<int:pk>/cancel", fin.CancelView.as_view(), {"kind": "expenses"}),
    path(api + "accounting/assets/<int:pk>/cancel", fin.CancelView.as_view(), {"kind": "assets"}),
    path(api + "accounting/settlements/<int:pk>/cancel", fin.CancelView.as_view(), {"kind": "settlements"}),
    path(api + "accounting/periods/<int:pk>/checklist", acc.PeriodChecklistView.as_view()),
    path(api + "accounting/periods", fin.PeriodsView.as_view()),
    path(api + "accounting/years/<int:pk>/close", fin.YearCloseView.as_view()),
    path(api + "accounting/years/<int:pk>/reopen", fin.YearReopenView.as_view()),
    path(api + "accounting/report-versions", fin.ReportVersionsView.as_view()),
    path(api + "accounting/report-versions/<int:pk>", fin.ReportVersionDetailView.as_view()),
    path(api + "accounting/xbrl/mapping", acc.XbrlMappingView.as_view()),
    path(api + "accounting/periods/<int:pk>/<str:action>", acc.PeriodCloseView.as_view()),
    # platform
    path(api + "platform/tenants", plat.TenantsView.as_view()),
    # phase 2: setup
    path(api + "org/branches", org.BranchesView.as_view()),
    path(api + "org/branches/<int:pk>", org.BranchDetailView.as_view()),
    path(api + "subscription", org.SubscriptionView.as_view()),
    path(api + "catalog/categories", cat.CategoriesView.as_view()),
    path(api + "catalog/services", cat.ServicesView.as_view()),
    path(api + "catalog/services/<int:pk>", cat.ServiceDetailView.as_view()),
    path(api + "catalog/services/<int:pk>/image", cat.ServiceImageView.as_view()),
    path(api + "public/services/<int:pk>/image", cat.PublicServiceImageView.as_view()),
    path(api + "catalog/services/<int:pk>/prices", cat.ServicePricesView.as_view()),
    path(api + "staff", stf.StaffListView.as_view()),
    path(api + "staff/<int:pk>", stf.StaffDetailView.as_view()),
    path(api + "customers", cust.CustomersView.as_view()),
    path(api + "customers/<int:pk>", cust.CustomerDetailView.as_view()),
    path(api + "customers/kids", cust.KidsView.as_view()),
    path(api + "customers/<int:pk>/beneficiaries", cust.BeneficiariesView.as_view()),
    path(api + "beneficiaries/<int:pk>", cust.BeneficiaryDetailView.as_view()),
    path(api + "platform/tenants/<int:pk>", plat.TenantAdminView.as_view()),
    path(api + "platform/tenants/<int:pk>/domains", plat.TenantDomainsView.as_view()),
    path(api + "platform/domains/<int:pk>", plat.DomainDetailView.as_view()),
    path(api + "platform/tenants/<int:pk>/owner-invite", plat.OwnerInviteView.as_view()),
    path(api + "platform/subdomain-check", plat.SubdomainCheckView.as_view()),
    path(api + "platform/plans", plat.PlansView.as_view()),
    path(api + "platform/dashboard", con.DashboardView.as_view()),
    path(api + "platform/invoices", con.PlatformInvoicesView.as_view()),
    path(api + "platform/invoices/<int:pk>/action", con.PlatformInvoiceActionView.as_view()),
    path(api + "platform/tickets", con.PlatformTicketsView.as_view()),
    path(api + "platform/tickets/<int:pk>/reply", con.PlatformTicketReplyView.as_view()),
    path(api + "platform/leads", con.PlatformLeadsView.as_view()),
    path(api + "platform/leads/<int:pk>", con.PlatformLeadDetailView.as_view()),
    path(api + "platform/tenants/<int:pk>/support", con.SupportAccessView.as_view()),
    path(api + "support/tickets", con.MyTicketsView.as_view()),
    path(api + "support/tickets/<int:pk>/reply", con.MyTicketReplyView.as_view()),
    path(api + "subscription/invoices", con.MyInvoicesView.as_view()),
    path(api + "public/leads", con.PublicLeadView.as_view()),
    path(api + "public/site", con.PublicSiteView.as_view()),
    path(api + "public/site/<str:lang>/<str:part>", PublicSitePartView.as_view()),
    path(api + "platform/settings", con.PlatformSettingsView.as_view()),
    path(api + "platform/plans/<int:pk>", plat.PlanDetailView.as_view()),
    # phase 3: operations
    path(api + "booking/appointments", bk.AppointmentsView.as_view()),
    path(api + "booking/appointments/<int:pk>", bk.AppointmentDetailView.as_view()),
    path(api + "booking/appointments/<int:pk>/status", bk.AppointmentStatusView.as_view()),
    path(api + "pos/sessions", pos.SessionsView.as_view()),
    path(api + "pos/sessions/<int:pk>/close", pos.SessionCloseView.as_view()),
    path(api + "pos/sessions/<int:pk>/approve", pos.SessionApproveView.as_view()),
    path(api + "pos/sessions/<int:pk>/approve-opening", pos.SessionApproveOpeningView.as_view()),
    path(api + "pos/drawer", pos.DrawerView.as_view()),
    path(api + "pos/sessions/<int:pk>/report", pos.SessionReportView.as_view()),
    path(api + "pos/checkout", pos.CheckoutView.as_view()),
    path(api + "pos/quote", pos.QuoteView.as_view()),
    path(api + "reports/sales", rep.SalesReportView.as_view()),
    path(api + "reports/branches", rep.BranchesReportView.as_view()),
    path(api + "training/go-live", GoLiveView.as_view()),
    path(api + "salon-settings", rep.SalonSettingsView.as_view()),
    path(api + "pos/payment-methods", pos.PaymentMethodsView.as_view()),
    path(api + "pos/payment-methods/<int:pk>", pos.PaymentMethodDetailView.as_view()),
    path(api + "export/<str:kind>", rep.ExportView.as_view()),
    path(api + "pos/devices", pos.DevicesView.as_view()),
    path(api + "pos/offline/bundle", pos.OfflineBundleView.as_view()),
    path(api + "pos/offline/sync", pos.OfflineSyncView.as_view()),
    path(api + "pos/offline/sales", pos.OfflineSalesView.as_view()),
    path(api + "pos/offline/sales/<int:pk>/<str:action>", pos.OfflineSaleActionView.as_view()),
    path(api + "pos/invoices", pos.InvoicesView.as_view()),
    path(api + "pos/invoices/<int:pk>", pos.InvoiceDetailView.as_view()),
    path(api + "pos/invoices/<int:pk>/payments", pos.InvoicePaymentsView.as_view()),
    path(api + "pos/invoices/<int:pk>/credit-notes", pos.InvoiceCreditNotesView.as_view()),
    path(api + "pos/invoices/<int:pk>/installments", pos.InvoiceInstallmentsView.as_view()),
    path(api + "pos/installments", pos.InstallmentsView.as_view()),
    path(api + "pos/installments/<int:pk>/remind", pos.InstallmentRemindView.as_view()),
    path(api + "whatsapp", WhatsAppView.as_view()),
    path(api + "feedback", FeedbackListView.as_view()),
    path(api + "import/<str:kind>", ImportView.as_view()),
    path(api + "payments/account", pay.AccountView.as_view()),
    path(api + "payments/kyc", pay.KycUploadView.as_view()),
    path(api + "payments/kyc/submit", pay.KycSubmitView.as_view()),
    path(api + "payments/kyc/<int:pk>/file", pay.KycFileView.as_view()),
    path(api + "payments/online", pay.OnlinePaymentsView.as_view()),
    path(api + "pos/invoices/<int:pk>/pay-link", pay.InvoicePayLinkView.as_view()),
    path(api + "pos/invoices/<int:pk>/online-refund", pay.InvoiceOnlineRefundView.as_view()),
    path(api + "public/pay/<str:ref>", pay.PublicPayResultView.as_view()),
    path(api + "payments/klickpay/webhook/<str:token>", pay.klickpay_webhook),
    path(api + "platform/payments/accounts", pay.PlatformAccountsView.as_view()),
    path(api + "platform/payments/accounts/<int:tenant_id>", pay.PlatformAccountView.as_view()),
    path(api + "platform/payments/kyc/<int:pk>/review", pay.PlatformKycReviewView.as_view()),
    path(api + "platform/payments/kyc/<int:pk>/file", pay.PlatformKycFileView.as_view()),
    path(api + "platform/payments/report", pay.PlatformPaymentsReportView.as_view()),
    path(api + "platform/payments/accounts/<int:tenant_id>/contract", pay.PlatformContractView.as_view()),
    path(api + "platform/payments/accounts/<int:tenant_id>/send-officer", pay.SendToOfficerView.as_view()),
    path(api + "payments/contract", pay.ContractFileView.as_view()),
    path(api + "public/kyc/<str:token>", pay.PublicOfficerFileView.as_view()),
    path(api + "public/feedback/<str:token>", PublicFeedbackView.as_view()),
    path(api + "whatsapp/ready", WhatsAppReadyView.as_view()),
    path(api + "pos/invoices/<int:pk>/whatsapp", InvoiceWhatsAppView.as_view()),
    path(api + "whatsapp/auto-settings", MessagingSettingsView.as_view()),
    path(api + "whatsapp/<str:action>", WhatsAppActionView.as_view()),
    # phase 4
    path(api + "users", usr.UsersView.as_view()),
    path(api + "users/<int:pk>", usr.UserDetailView.as_view()),
    path(api + "users/<int:pk>/resend", usr.UserResendView.as_view()),
    path(api + "roles", usr.RolesView.as_view()),
    path(api + "roles/<int:pk>", usr.RoleDetailView.as_view()),
    path(api + "inventory/products", inv.ProductsView.as_view()),
    path(api + "inventory/products/<int:pk>", inv.ProductDetailView.as_view()),
    path(api + "inventory/suppliers", inv.SuppliersView.as_view()),
    path(api + "inventory/receipts", inv.ReceiptsView.as_view()),
    path(api + "inventory/purchases", inv.PurchasesView.as_view()),
    path(api + "inventory/receipts/<int:pk>/bill", inv.ReceiptBillView.as_view()),
    path(api + "inventory/bills/<int:pk>/payments", inv.BillPaymentView.as_view()),
    path(api + "inventory/adjust", inv.AdjustView.as_view()),
    path(api + "inventory/payables", inv.PayablesView.as_view()),
    path(api + "inventory/moves", inv.MovesView.as_view()),
    path(api + "loyalty/plans", loy.PlansView.as_view()),
    path(api + "loyalty/plans/<int:pk>", loy.PlanDetailView.as_view()),
    path(api + "loyalty/settings", loy.LoyaltySettingsView.as_view()),
    path(api + "loyalty/points", loy.PointsOverviewView.as_view()),
    path(api + "loyalty/points/adjust", loy.PointsAdjustView.as_view()),
    path(api + "loyalty/coupons", loy.CouponsView.as_view()),
    path(api + "loyalty/coupons/<int:pk>", loy.CouponDetailView.as_view()),
    path(api + "customers/<int:pk>/wallet", loy.CustomerWalletView.as_view()),
    # Loyalty & Rewards (Phase 2): merchant programs/memberships + public enrollment + web card
    path(api + "loyalty/programs", rew.ProgramsView.as_view()),
    path(api + "loyalty/programs/<int:pk>", rew.ProgramDetailView.as_view()),
    path(api + "loyalty/programs/<int:pk>/publish", rew.ProgramPublishView.as_view()),
    path(api + "loyalty/memberships", rew.MembershipsView.as_view()),
    path(api + "loyalty/memberships/<int:pk>", rew.MembershipDetailView.as_view()),
    path(api + "loyalty/scan", rew.ScanView.as_view()),
    path(api + "loyalty/earn", rew.ManualEarnView.as_view()),
    path(api + "loyalty/redeem", rew.ManualRedeemView.as_view()),
    path(api + "loyalty/adjust", rew.ManualAdjustView.as_view()),
    path(api + "public/loyalty/card/<str:token>", rew.PublicCardView.as_view()),   # before the slug routes below (must not be shadowed)
    path(api + "public/loyalty/<slug:merchant_slug>/<slug:program_slug>", rew.PublicProgramView.as_view()),
    path(api + "public/loyalty/<slug:merchant_slug>/<slug:program_slug>/code", rew.PublicCodeView.as_view()),
    path(api + "public/loyalty/<slug:merchant_slug>/<slug:program_slug>/join", rew.PublicJoinView.as_view()),
    path(api + "commissions", stf.CommissionsView.as_view()),
    path(api + "staff/<int:pk>/payout", stf.CommissionPayoutView.as_view()),
    path(api + "staff/tips", stf.TipsView.as_view()),
    path(api + "staff/<int:pk>/tips/payout", stf.TipPayoutView.as_view()),
    path(api + "staff/<int:pk>/schedule", stf.StaffScheduleView.as_view()),
    path(api + "staff/<int:pk>/time-off", stf.StaffTimeOffView.as_view()),
    path(api + "staff/<int:pk>/time-off/<int:off_id>", stf.StaffTimeOffDetailView.as_view()),
    # customer app
    path(api + "app/otp/request", capp.OtpRequestView.as_view()),
    path(api + "app/otp/verify", capp.OtpVerifyView.as_view()),
    path(api + "app/register", capp.RegisterView.as_view()),
    path(api + "app/me", capp.MeView.as_view()),
    path(api + "app/me/delete", capp.MeDeleteView.as_view()),
    path(api + "app/me/beneficiaries", capp.MyBeneficiariesView.as_view()),
    path(api + "app/catalog", capp.CatalogView.as_view()),
    path(api + "app/slots", capp.SlotsView.as_view()),
    path(api + "app/bookings", capp.MyBookingsView.as_view()),
    path(api + "app/bookings/<int:pk>/pay", capp.MyBookingPayView.as_view()),
    path(api + "app/bookings/<int:pk>/cancel", capp.MyBookingCancelView.as_view()),
]
