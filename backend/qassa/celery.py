import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qassa.settings")
app = Celery("qassa")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks(["apps.core", "apps.platform", "apps.notifications", "apps.loyalty", "apps.imports", "apps.accounting", "apps.social", "apps.inventory"])
from celery.schedules import crontab  # noqa: E402

app.conf.beat_schedule = {
    "deliver-outbox": {"task": "apps.core.tasks.deliver_outbox", "schedule": 5.0},
    "booking-reminders": {"task": "apps.notifications.tasks.queue_reminders", "schedule": 900.0},
    "alerts": {"task": "apps.notifications.tasks.scan_alerts", "schedule": 120.0},
    "daily-alerts": {"task": "apps.notifications.tasks.daily_alerts", "schedule": crontab(hour=5, minute=20)},  # 08:20 Kuwait
    "winback": {"task": "apps.notifications.tasks.queue_winback", "schedule": crontab(hour=7, minute=40)},  # 10:40 Kuwait
    "installments": {"task": "apps.notifications.tasks.queue_installments", "schedule": crontab(hour=7, minute=25)},  # 10:25 Kuwait
    "rebook": {"task": "apps.notifications.tasks.queue_rebook", "schedule": crontab(hour=7, minute=10)},  # 10:10 Kuwait
    "daily-loyalty": {"task": "apps.loyalty.tasks.daily_loyalty", "schedule": crontab(hour=0, minute=20)},
    "open-next-years": {"task": "apps.accounting.tasks.open_next_years", "schedule": crontab(hour=0, minute=40)},
    "social-access": {"task": "apps.social.tasks.sync_access", "schedule": 300.0},
    "trial-reminders": {"task": "apps.platform.tasks.trial_reminders", "schedule": crontab(hour=7, minute=5)},  # 10:05 Kuwait
    "daily-billing": {"task": "apps.platform.tasks.daily_billing", "schedule": crontab(hour=1, minute=10)},
    "platform-numbers": {"task": "apps.notifications.tasks.check_platform_numbers", "schedule": 300.0},
    "site-chat": {"task": "apps.platform.tasks.site_chat", "schedule": 5.0},
    "forget-old-chats": {"task": "apps.platform.tasks.forget_old_chats", "schedule": crontab(hour=1, minute=25)},
    "forget-old-papers": {"task": "apps.inventory.tasks.forget_old_papers", "schedule": crontab(hour=1, minute=50)},
    "forget-old-shots": {"task": "apps.platform.tasks.forget_old_shots", "schedule": crontab(hour=1, minute=35)},
}
