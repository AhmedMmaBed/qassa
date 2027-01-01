"""A company its owner opened on the site, before our team has looked at it. It works for its owner only: it sends nothing, invites
nobody, takes no payments online and stays in training. Views say so with `closed_in_review`; here is the rest."""
from django.http import Http404

from apps.core.errors import DomainError
from apps.tenancy.models import Membership, Tenant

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


def picture_cache(request, tenant_id) -> str:
    """Who may keep a picture the public can normally see. Before approval it is served to the company's own people only (404 to anyone
    else), and nothing on the way may store it."""
    if not in_review(tenant_id):
        return "public, max-age=604800, immutable"
    u = request.user
    if not (u and u.is_authenticated and Membership.objects.filter(user=u, tenant_id=tenant_id, is_active=True).exists()):
        raise Http404
    return "private, no-store"
