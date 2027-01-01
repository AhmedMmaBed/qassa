"""Settings of the shops' checkout: like the shops' own service (no sign-in, no sessions, no admin, no API, the shops' domain only), but it may write,
because an order has to be kept. That is why it is apart: it renders no theme (D-027)."""
from qassa.shop_settings import *  # noqa: F403
from qassa.shop_settings import DATABASES

ROOT_URLCONF = "apps.orders.pages"
WSGI_APPLICATION = "qassa.checkout_wsgi.application"
DATABASES["default"]["OPTIONS"] = {"options": "-c statement_timeout=8000 -c lock_timeout=5000"}
DATA_UPLOAD_MAX_MEMORY_SIZE, DATA_UPLOAD_MAX_NUMBER_FIELDS = 32_768, 100
