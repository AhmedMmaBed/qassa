from celery import shared_task


@shared_task
def daily_billing():
    from apps.platform.services import billing
    issued = billing.issue_due()
    from apps.platform.services import signup
    return {"issued": len(issued), "past_due": billing.mark_overdue(), "trials_ended": billing.close_trials(), "signups_forgotten": signup.forget_old()}


@shared_task
def trial_reminders():
    from apps.platform.services import billing
    return billing.remind_trials()


@shared_task
def site_chat():
    from apps.platform.services.site_chat import prepare_waiting
    return prepare_waiting()


@shared_task
def forget_old_chats():
    from apps.platform.services.site_chat import forget_old
    return forget_old()


@shared_task
def forget_old_shots():
    from apps.platform.services.shots import forget_old
    return forget_old()
