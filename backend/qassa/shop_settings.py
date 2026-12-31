"""Settings of the online shops' service. The same code and database as the back-office, but a separate process on a separate domain (D-022):
it has no sign-in, no sessions, no admin and no API, and its database connection cannot write."""
from qassa.settings import *  # noqa: F403
from qassa.settings import DATABASES, SHOP_DOMAIN, TENANT_BASE_DOMAIN

if SHOP_DOMAIN and (f".{SHOP_DOMAIN}".endswith(f".{TENANT_BASE_DOMAIN}") or f".{TENANT_BASE_DOMAIN}".endswith(f".{SHOP_DOMAIN}")):
    raise RuntimeError("QASSA_SHOP_DOMAIN must be a domain of its own, not one that carries the back-office")

ROOT_URLCONF = "apps.storefront.pages"
WSGI_APPLICATION = "qassa.shop_wsgi.application"
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "apps.tenancy.middleware.TenantContextResetMiddleware"]
DATABASES["default"]["OPTIONS"] = {"options": "-c default_transaction_read_only=on -c statement_timeout=5000"}
APPEND_SLASH = False
