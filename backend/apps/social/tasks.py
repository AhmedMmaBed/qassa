from celery import shared_task


@shared_task
def sync_access():
    from apps.social.services import client
    return client.sync_access()
