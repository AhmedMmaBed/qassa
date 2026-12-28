"""Social media marketing through an outside service. Only the company's own limited key is kept here: accounts, posts and
pictures stay with the service, and nothing about the company's customers is ever sent to it."""
from django.db import models

from apps.tenancy.scoping import TenantScopedModel


class SocialAccount(TenantScopedModel):
    key_enc = models.TextField(blank=True)       # apps.core.secrets
    started_at = models.DateTimeField(auto_now_add=True)
    started_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, null=True, related_name="+")
    stopped_at = models.DateTimeField(null=True)     # the service was told to stop: subscription ended or feature removed

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant"], name="one_social_account_per_tenant")]
