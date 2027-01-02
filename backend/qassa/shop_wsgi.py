"""gunicorn qassa.shop_wsgi:application — with sync workers only: the theme engine's clock needs the main thread."""
import os

from django.core.wsgi import get_wsgi_application

os.environ["DJANGO_SETTINGS_MODULE"] = "qassa.shop_settings"
application = get_wsgi_application()
