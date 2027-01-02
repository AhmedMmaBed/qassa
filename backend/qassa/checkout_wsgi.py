"""gunicorn qassa.checkout_wsgi:application"""
import os

from django.core.wsgi import get_wsgi_application

os.environ["DJANGO_SETTINGS_MODULE"] = "qassa.checkout_settings"
application = get_wsgi_application()
