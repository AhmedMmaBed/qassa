"""A company its owner opened on the site, before our team has looked at it. It works for its owner only: it sends nothing, invites
nobody, takes no payments online and stays in training. Views say so with `closed_in_review`; here is the rest."""
from apps.core.errors import DomainError
from apps.tenancy.models import Tenant

PICTURES = 50          # enough to try the screens with
IMPORT_ROWS = 2_000
IMPORT_FILES = 20


class InReview(DomainError):
    status_code = 403
    code = "in_review"


def in_review(tenant_id) -> bool:
    return bool(tenant_id) and Tenant.objects.filter(id=tenant_id, in_review=True).exists()


def check_pictures(obj) -> None:
    """`obj` is about to get a picture."""
    if not obj.image and in_review(obj.tenant_id) and type(obj).objects.exclude(image="").count() >= PICTURES:
        raise InReview(code="in_review_limit", details={"limit": PICTURES})
