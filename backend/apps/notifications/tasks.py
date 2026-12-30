from celery import shared_task


@shared_task
def scan_alerts():
    from apps.notifications.alerts import scan
    return scan()


@shared_task
def daily_alerts():
    from apps.notifications.alerts import daily
    return daily()


@shared_task
def queue_reminders():
    from apps.notifications.auto import queue_reminders as run
    return run()


@shared_task
def queue_winback():
    from apps.notifications.auto import queue_winback as run
    return run()


@shared_task
def queue_rebook():
    from apps.notifications.auto import queue_rebook as run
    return run()


@shared_task
def queue_installments():
    from apps.notifications.auto import queue_installments as run
    return run()


@shared_task
def check_platform_numbers():
    from apps.notifications import numbers, whatsapp
    return numbers.check_all() if whatsapp.adapter() == "evolution" else 0
