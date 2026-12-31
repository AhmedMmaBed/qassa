from celery import shared_task

from apps.orders.services import work


@shared_task
def expire_orders():
    return work.expire()
