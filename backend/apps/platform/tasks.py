from celery import shared_task


@shared_task
def daily_billing():
    from apps.platform.services import billing
    issued = billing.issue_due()
    return {"issued": len(issued), "past_due": billing.mark_overdue()}


@shared_task
def site_chat():
    from apps.platform.services.site_chat import prepare_waiting
    return prepare_waiting()


@shared_task
def forget_old_chats():
    from apps.platform.services.site_chat import forget_old
    return forget_old()
