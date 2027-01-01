"""Leaving training mode."""
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response

from apps.core.errors import DomainError
from apps.tenancy.api.base import TenantAPIView
from apps.tenancy.services import training


class GoLiveView(TenantAPIView):
    """The owner, with their password: erases the training work and starts for real. Works once. For a company opened on the site our team does it
    (SignUpGoLiveView)."""
    required_permissions = {"POST": "org.manage"}
    closed_in_review = ("POST",)

    @extend_schema(request=inline_serializer("GoLiveIn", {"password": serializers.CharField()}),
                   responses=inline_serializer("GoLiveOut", {"training": serializers.BooleanField(), "live_at": serializers.DateTimeField()}))
    def post(self, request):
        if request.membership.role.key != "owner":
            raise DomainError(code="owner_only")
        if request.membership.tenant.self_opened:
            raise DomainError(code="live_by_team")
        if not request.user.check_password(str(request.data.get("password") or "")):
            raise DomainError(code="invalid_credentials")
        tenant = training.go_live(request.tenant_id, actor=request.user)
        return Response({"training": tenant.training, "live_at": tenant.live_at})
