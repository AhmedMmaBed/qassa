from celery import shared_task

from apps.imports.services import jobs
from apps.tenancy.context import tenant_context


@shared_task
def run_job(tenant_id, job_id, commit, user_id):
    with tenant_context(tenant_id):
        jobs.execute(job_id, commit=commit, user_id=user_id)
