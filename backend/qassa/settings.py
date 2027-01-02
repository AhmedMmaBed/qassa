"""Django settings. Every secret and environment-specific value comes from the environment."""
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def env_bool(name, default=False):
    return str(os.environ.get(name, default)).lower() in {"1", "true", "yes", "on"}


ENVIRONMENT = env("QASSA_ENV", "development")  # development | test | staging | production
DEBUG = env_bool("DJANGO_DEBUG", ENVIRONMENT == "development")
SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key" if ENVIRONMENT in {"development", "test"} else None,
                 required=ENVIRONMENT not in {"development", "test"})
# Static hosts (platform back-office). Company PWA hosts live in platform.TenantDomain and are checked by
# apps.platform.middleware.HostMiddleware, which replaces Django's static ALLOWED_HOSTS check.
PLATFORM_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h]
ALLOWED_HOSTS = ["*"]
TENANT_BASE_DOMAIN = env("QASSA_TENANT_BASE_DOMAIN", "localhost")  # company subdomains: <slug>.<base>
# names a salon can never get as <slug>.<base>: our own, and any the base domain already uses for other services
RESERVED_SUBDOMAINS = {"www", "api", "app", "admin", "dashboard", "mail", "smtp", "ftp", "static", "cdn", "cool", "status", "help",
                       "support", "blog", "docs", "qassa", "test", "demo", "fleet", "queue", "postiz",
                       "login", "signup", "account", "accounts", "secure", "security", "verify", "pay", "payment", "payments", "billing", "invoice", "bank",
                       "knet", "klickpay", "kuw1", "team", "sales", "news", "shop", "store", "portal", "auth", "sso", "webhook", "files", "media", "img",
                       "staging", "dev", "beta", "ns1", "ns2", "imap", "pop", "webmail", "autodiscover", "official", "gov"} | {s.strip().lower() for s in env("QASSA_RESERVED_SUBDOMAINS", "").split(",") if s.strip()}
CSRF_TRUSTED_ORIGINS = [o for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "drf_spectacular",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "apps.core",
    "apps.identity",
    "apps.tenancy",
    "apps.audit",
    "apps.accounting",
    "apps.catalog",
    "apps.staff",
    "apps.customers",
    "apps.booking",
    "apps.inventory",
    "apps.loyalty",
    "apps.notifications",
    "apps.pos",
    "apps.platform",
    "apps.payments",
    "apps.features", "apps.imports", "apps.finance", "apps.social",
]

MIDDLEWARE = [
    "apps.platform.middleware.HostMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.tenancy.middleware.TenantContextResetMiddleware",
]

ROOT_URLCONF = "qassa.urls"
WSGI_APPLICATION = "qassa.wsgi.application"
AUTH_USER_MODEL = "identity.User"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "qassa"),
        "USER": env("POSTGRES_USER", "qassa"),
        "PASSWORD": env("POSTGRES_PASSWORD", "qassa_dev" if ENVIRONMENT in {"development", "test"} else None,
                        required=ENVIRONMENT not in {"development", "test"}),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "ATOMIC_REQUESTS": False,  # transactions are explicit in services
        "CONN_MAX_AGE": 60,
    }
}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                      "LOCATION": env("REDIS_URL", "redis://localhost:6379/1")}}
if ENVIRONMENT == "test":
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
if ENVIRONMENT == "test":
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed only in tests
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_AGE = 60 * 60 * 12
SECURE_CONTENT_TYPE_NOSNIFF = True
if env_bool("DJANGO_BEHIND_TLS_PROXY", False):  # TLS terminated by the platform proxy (Coolify/Traefik)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    # browsers keep to https for this host (no includeSubDomains: other apps share the parent domain)
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "31536000"))
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية"), ("en", "English")]
TIME_ZONE = "Asia/Kuwait"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = Path(env("QASSA_MEDIA_ROOT", str(BASE_DIR / "media")))   # private uploads (KYC); never served directly
MEDIA_URL = "/media-private/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.CursorPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "apps.core.errors.exception_handler",
    "COERCE_DECIMAL_TO_STRING": True,
    # Proxies in front of Django that append to X-Forwarded-For (production: Traefik -> nginx = 2). Throttles then key on
    # the address Traefik saw, not on the client-controlled start of the header. Unset (dev): REMOTE_ADDR + whole header.
    "NUM_PROXIES": int(env("TRUSTED_PROXY_COUNT")) if env("TRUSTED_PROXY_COUNT") else None,
    "DEFAULT_THROTTLE_RATES": {"login": env("THROTTLE_LOGIN", "10/min"), "mfa": "10/min", "public": env("THROTTLE_PUBLIC", "60/min"), "lead": env("THROTTLE_LEAD", "5/hour"),
                                "signup": env("THROTTLE_SIGNUP", "5/hour"), "signup_step": env("THROTTLE_SIGNUP_STEP", "40/hour"),
                                "send": env("THROTTLE_SEND", "60/hour"), "ticket": env("THROTTLE_TICKET", "20/hour"), "ticket_shot": env("THROTTLE_TICKET_SHOT", "20/hour"),
                                "purchase_file": env("THROTTLE_PURCHASE_FILE", "120/hour"),
                                "gift_check": "30/min", "social": env("THROTTLE_SOCIAL", "12/min"), "social_ai": "4/min", "social_read": "20/min", "display": env("THROTTLE_DISPLAY", "600/min")},
}

SPECTACULAR_SETTINGS = {
    "ENUM_NAME_OVERRIDES": {"SiteEnum": "apps.features.models.SITES", "GoodsEnum": "apps.features.models.GOODS", "TenantStatusEnum": "apps.tenancy.models.Tenant.Status",
                            "BusinessTypeEnum": "apps.tenancy.models.BusinessType",
                            "AppointmentStatusEnum": "apps.booking.models.Appointment.Status",
                            "CashSessionStatusEnum": "apps.pos.models.CashSession.Status",
                            "LangEnum": [("ar", "ar"), ("en", "en")],
                            "SubInvoiceStatusEnum": "apps.platform.models.PlatformInvoice.Status",
                            "TicketStatusEnum": "apps.platform.models.SupportTicket.Status",
                            "LeadStatusEnum": "apps.platform.models.Lead.Status",
                            "ExpensePaidFromEnum": "apps.accounting.models.Expense.PaidFrom",
                            "CashPlaceEnum": "apps.accounting.models.CashTransfer.Place",
                            "CashDifferenceStatusEnum": "apps.pos.models.CashSession.Variance",
                            "FloatSourceEnum": [(x, x) for x in ("safe", "main_safe", "petty", "bank", "owner", "unexplained")],
                            "AssetPaidFromEnum": [("bank", "bank"), ("payable", "payable")],
                            "BarcodeKindEnum": "apps.inventory.models.Barcode.Kind", "ProductKindEnum": "apps.inventory.models.Product.Kind",
                            "StockTaskKindEnum": "apps.inventory.models.StockTask.Kind", "StockTaskStatusEnum": "apps.inventory.models.StockTask.Status",
                            "DeviceKindEnum": "apps.pos.models.HardwareDevice.Kind",
                            "WarehouseKindEnum": "apps.inventory.models.Warehouse.Kind",
                            "StaffPayoutMethodEnum": [(m, m) for m in ("cash", "bank", "payroll")],
                            "SupplierRefundMethodEnum": [("transfer", "transfer"), ("cash", "cash")],
                            "SalePaymentInMethodEnum": [(m, m) for m in ("cash", "knet", "transfer", "custom", "store", "gift")],
                            "CustomerKindEnum": "apps.customers.models.Customer.Kind",
                            "LandedCostMethodEnum": "apps.inventory.models.LandedCost.Method", "LandedCostKindEnum": "apps.inventory.models.LandedCost.Kind"},
    "TITLE": "KUW1 API",
    "VERSION": "0.1.0",
    "DESCRIPTION": "Multi-tenant salon POS & accounting API. Tenant-scoped endpoints require the X-Tenant header.",
}

CELERY_BROKER_URL = env("REDIS_URL", "redis://localhost:6379/0")
CELERY_TASK_ALWAYS_EAGER = ENVIRONMENT == "test"

QASSA = {
    "BUSINESS_DAY_START_HOUR": 4,  # shifts crossing midnight belong to the previous business day
    "MFA_REQUIRED_ROLES": ["owner", "finance_manager", "accountant"],
    "WHATSAPP_ADAPTER": env("QASSA_WHATSAPP_ADAPTER", "console" if ENVIRONMENT in {"development", "test"} else "disabled"),
    "WHATSAPP_URL": env("QASSA_WHATSAPP_URL", ""),
    "WHATSAPP_TOKEN": env("QASSA_WHATSAPP_TOKEN", ""),
    # Show the login code in the API response — ONLY for testing environments without a WhatsApp channel.
    "OTP_ECHO": env_bool("QASSA_OTP_ECHO", ENVIRONMENT in {"development", "test"}) and ENVIRONMENT != "production",
    "OTP_TTL_SECONDS": 300,
    # App store reviewers: this number signs in with this fixed 6-digit code, in this salon, while it is in training mode
    "REVIEW_SALON": env("QASSA_REVIEW_SALON", ""),
    "REVIEW_PHONE": env("QASSA_REVIEW_PHONE", ""),
    "REVIEW_CODE": env("QASSA_REVIEW_CODE", ""),
    # the platform's own WhatsApp number (Evolution instance) — staff login codes, platform notices
    "PLATFORM_WA_INSTANCE": env("QASSA_PLATFORM_WA_INSTANCE", ""),
    "TRUSTED_DEVICE_DAYS": int(env("QASSA_TRUSTED_DEVICE_DAYS", "60")),
    "CUSTOMER_TOKEN_DAYS": 30,
    # the oldest version of each app that may still be used, e.g. {"kuw1": "1.2.0"}; empty: all of them
    "APP_MIN_VERSIONS": json.loads(env("QASSA_APP_MIN_VERSIONS", "") or "{}"),
    # the Firebase service account (its JSON, in the server's secrets, never in the repository); empty: alerts only inside the app
    # suggested replies on the platform's WhatsApp number: off while empty
    "ANTHROPIC_API_KEY": env("ANTHROPIC_API_KEY", ""),
    "FCM_SERVICE_ACCOUNT": env("QASSA_FCM_SERVICE_ACCOUNT", ""),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}


def _version():
    """QASSA_VERSION is stamped by the build; otherwise computed from VERSION + git (debug builds)."""
    if os.environ.get("QASSA_VERSION"):
        return os.environ["QASSA_VERSION"], os.environ.get("QASSA_CHANNEL", "release")
    import importlib.util
    spec = importlib.util.spec_from_file_location("qassa_version", BASE_DIR.parent / "scripts" / "version.py")
    if spec is None or not (BASE_DIR.parent / "scripts" / "version.py").exists():
        return "unknown", "debug"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compute()


QASSA_VERSION, QASSA_CHANNEL = _version()

# ---------- email (invitations, password reset) ----------
# Without SMTP the platform falls back to the platform WhatsApp number, then to showing the link to the admin.
EMAIL_HOST = env("QASSA_SMTP_HOST", "")
EMAIL_PORT = int(env("QASSA_SMTP_PORT", "587"))
EMAIL_HOST_USER = env("QASSA_SMTP_USER", "")
EMAIL_HOST_PASSWORD = env("QASSA_SMTP_PASSWORD", "")
EMAIL_USE_TLS = env_bool("QASSA_SMTP_TLS", True)
DEFAULT_FROM_EMAIL = env("QASSA_MAIL_FROM", "KUW1 <no-reply@qassa.app>")
EMAIL_BACKEND = ("django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST
                 else "django.core.mail.backends.locmem.EmailBackend")
QASSA["EMAIL_CONFIGURED"] = bool(EMAIL_HOST)
# D-016: optional — lets the app add company domains to its own Coolify application (see apps.platform.services.coolify)
QASSA["COOLIFY_API_URL"] = env("COOLIFY_API_URL", "")
QASSA["COOLIFY_API_TOKEN"] = env("COOLIFY_API_TOKEN", "")
QASSA["COOLIFY_APP_UUID"] = env("COOLIFY_APP_UUID", "")
QASSA["COOLIFY_WEB_SERVICE"] = env("COOLIFY_WEB_SERVICE", "web")
QASSA["COOLIFY_WILDCARD"] = env("COOLIFY_WILDCARD", "")   # names right under this domain are routed already
# D-017 KlickPay. Production URL is not published by KlickPay yet: keep staging until they confirm in writing.
QASSA["KLICKPAY_URLS"] = {"staging": env("KLICKPAY_STAGING_URL", "https://api.staging.klick-pay.com/v3"),
                          "production": env("KLICKPAY_PRODUCTION_URL", "")}
QASSA["UPAYMENTS_URLS"] = {"staging": "https://sandboxapi.upayments.com/api/v1",     # production: after one full round in their sandbox
                           "production": env("UPAYMENTS_PRODUCTION_URL", "")}
# Social media marketing: an outside service. Without both values the feature says it is not available. Limits are per company and month.
QASSA["SOCIAL_API_URL"] = env("SOCIAL_API_URL", "")
QASSA["SOCIAL_PARTNER_KEY"] = env("SOCIAL_PARTNER_KEY", "")
QASSA["SOCIAL_MAX_ACCOUNTS"] = int(env("SOCIAL_MAX_ACCOUNTS", "3"))
QASSA["SOCIAL_MAX_POSTS"] = int(env("SOCIAL_MAX_POSTS", "60"))
QASSA["SOCIAL_MAX_AI"] = int(env("SOCIAL_MAX_AI", "100"))
QASSA["PUBLIC_ADMIN_URL"] = env("QASSA_PUBLIC_ADMIN_URL", "http://localhost:5173")
# Cloudflare Turnstile, in front of online sign-up. Where strangers can reach it, sign-up cannot open without both keys.
QASSA["TURNSTILE_SITE_KEY"] = env("TURNSTILE_SITE_KEY", "")          # public: the browser gets it
QASSA["TURNSTILE_SECRET_KEY"] = env("TURNSTILE_SECRET_KEY", "")
QASSA["TURNSTILE_REQUIRED"] = ENVIRONMENT not in {"development", "test"}
QASSA["SALES_WHATSAPP"] = env("QASSA_SALES_WHATSAPP", "")
QASSA["SALES_EMAIL"] = env("QASSA_SALES_EMAIL", "")
PASSWORD_RESET_TIMEOUT = 72 * 3600  # invitation / reset links
