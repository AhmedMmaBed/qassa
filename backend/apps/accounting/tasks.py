from celery import shared_task


@shared_task
def open_next_years():
    """Open the next fiscal year a month before it starts, for every company. Closes nothing: the old year stays open until
    someone closes it. Posting does not depend on this task (find_open_period opens a year that has started)."""
    from apps.accounting.services.ledger import open_next_year
    from apps.tenancy.context import tenant_context
    from apps.tenancy.models import LegalEntity, Tenant
    made = 0
    for tid in Tenant.objects.values_list("id", flat=True):
        with tenant_context(tid):
            made += sum(open_next_year(e) for e in LegalEntity.objects.all())
    return {"opened": made}
