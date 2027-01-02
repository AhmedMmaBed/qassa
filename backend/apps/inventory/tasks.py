from celery import shared_task


@shared_task
def forget_old_papers():
    from apps.inventory.services.papers import forget_old
    return forget_old()
