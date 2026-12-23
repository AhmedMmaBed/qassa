"""Compare every company's ledger with its documents. Read only: python manage.py check_books [--tenant ID]"""
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.accounting.services.integrity import check_books
from apps.tenancy.context import tenant_context
from apps.tenancy.models import LegalEntity, Tenant


class Command(BaseCommand):
    help = "Report differences between the ledger and the documents (changes nothing; exit code 1 when there are any)"

    def add_arguments(self, parser):
        parser.add_argument("--tenant", type=int)

    def handle(self, *args, tenant=None, **opts):
        found = 0
        for t in Tenant.objects.filter(**({"id": tenant} if tenant else {})).order_by("id"):
            outermost = not connection.in_atomic_block   # the isolation level can only be chosen at the start of a transaction
            with transaction.atomic(), tenant_context(t.id), connection.cursor() as c:
                if outermost:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")   # one moment in time, and no writing
                for e in LegalEntity.objects.order_by("id"):
                    rows = check_books(e)
                    found += len(rows)
                    self.stdout.write(f"company {t.id} / entity {e.id}: {'agrees' if not rows else f'{len(rows)} differences'}")
                    for r in rows:
                        self.stdout.write("  " + ", ".join(f"{k}={v}" for k, v in r.items()))
        if found:
            raise CommandError(f"{found} differences")
