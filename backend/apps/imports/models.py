"""Spreadsheet imports: upload, match the columns, check everything, then write it once. The history stays."""
from django.db import models

from apps.tenancy.scoping import TenantScopedModel


class ImportJob(TenantScopedModel):
    class Status(models.TextChoices):
        UPLOADED = "uploaded"
        CHECKING = "checking"
        CHECKED = "checked"       # dry run finished, nothing written
        RUNNING = "running"
        DONE = "done"
        FAILED = "failed"         # nothing was written; it can be checked and run again

    kind = models.CharField(max_length=20)
    filename = models.CharField(max_length=200)
    checksum = models.CharField(max_length=64)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.UPLOADED)
    headers = models.JSONField(default=list)
    rows = models.JSONField(default=list)            # removed once the import is done
    row_count = models.PositiveIntegerField(default=0)
    mapping = models.JSONField(default=dict)         # our column -> index in the sheet
    options = models.JSONField(default=dict)
    progress = models.PositiveIntegerField(default=0)
    result = models.JSONField(default=dict)
    errors = models.JSONField(default=list)          # [{row, code, value}]
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        constraints = [models.UniqueConstraint(fields=["tenant", "id"], name="uniq_importjob_tenant_id")]
        indexes = [models.Index(fields=["tenant", "-created_at"])]
