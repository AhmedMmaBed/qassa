"""Social media marketing: connect the shop's accounts, write a post, publish or schedule it."""
import base64
import secrets
import time
from datetime import UTC

from django.conf import settings
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.audit.services.log import record as audit
from apps.catalog.services.images import to_jpeg
from apps.core.errors import DomainError
from apps.core.throttling import AtomicScopedRateThrottle
from apps.social.services import client
from apps.tenancy.api.base import TenantAPIView

IMAGE_BYTES = 8 * 1024 * 1024
ASKED, ASKED_SECONDS = "social_connect", 3 * 3600        # how long the service keeps a link open
LINKS = ("id", "platform", "name", "username", "needs_reconnect")


class PerCompany(AtomicScopedRateThrottle):
    def get_ident(self, request):
        return f"company-{request.tenant_id}"


class SocialAPIView(TenantAPIView):
    required_feature = "social_marketing"
    throttle_classes = []
    throttle_scope = "social"
    required_permissions = {m: "marketing.manage" for m in ("GET", "POST", "DELETE")}
    closed_in_review = ("POST", "DELETE")

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # counted per company, once we know the person belongs to it: all companies share the service's one place
        if request.method == "GET":
            self.throttle_scope = "social_read"
        limit = PerCompany()
        if not limit.allow_request(request, self):
            self.throttled(request, limit.wait())


class SocialView(SocialAPIView):
    """Everything the page shows, in one call to keep the service's single place short."""

    @extend_schema(responses=dict)
    def get(self, request):
        ready = client.configured()
        if not ready or client.account() is None:
            return Response({"state": "new" if ready else "unavailable"})
        with client.slot():
            s = client.company("status", need="limits")
            accounts, posts = client.company("accounts.list", need="accounts")["accounts"], client.company("posts.list", need="posts")["posts"]
        return Response({"state": "on", "limits": s["limits"], "used": s["used"], "platforms": s["platforms"],
                         "accounts": [{k: a.get(k) for k in LINKS} for a in accounts], "posts": posts})


class SocialStartView(SocialAPIView):
    required_permissions = {"POST": "org.manage"}

    @extend_schema(request=None, responses=dict)
    def post(self, request):
        acc = client.start(request.membership.tenant, request.user)
        audit("social.started", tenant_id=request.tenant_id, actor=request.user, obj=acc)
        return Response({"state": "on"})


class ConnectIn(serializers.Serializer):
    platform = serializers.SlugField(max_length=30)


class SocialAccountsView(SocialAPIView):
    required_permissions = {"POST": "org.manage"}

    @extend_schema(request=ConnectIn, responses=dict)
    def post(self, request):
        s = ConnectIn(data=request.data)
        s.is_valid(raise_exception=True)
        # back to the address this person is signed in on: a company's own address, or the platform's
        root = f"https://{request.get_host()}/dashboard" if getattr(request, "domain_tenant_id", None) else settings.QASSA["PUBLIC_ADMIN_URL"].rstrip("/")
        once = secrets.token_urlsafe(24)        # kept in the session on the server; the browser first sees it when it comes back
        back = f"{root}/social?once={once}"
        with client.slot():
            url = str(client.company("accounts.connect", 25, platform=s.validated_data["platform"], return_url=back).get("url") or "")
        if not url.startswith("https://"):
            raise client.SocialUnavailable()
        request.session[ASKED] = [request.tenant_id, int(time.time()), s.validated_data["platform"], once]
        audit("social.connect", tenant_id=request.tenant_id, actor=request.user, object_type="SocialAccount", data=dict(s.validated_data))
        return Response({"url": url})


class ConfirmIn(serializers.Serializer):
    account_id = serializers.RegexField(r"^[A-Za-z0-9_-]+$", max_length=64)
    once = serializers.CharField(max_length=64)


class SocialConfirmView(SocialAPIView):
    """A link to connect an account may be opened by someone else, whose account would land here. So the new account works only after
    the browser that approved it comes back with its number and our one-time value, in the same session and company that asked."""
    required_permissions = {"POST": "org.manage"}

    @extend_schema(request=ConfirmIn, responses=dict)
    def post(self, request):
        s = ConfirmIn(data=request.data)
        s.is_valid(raise_exception=True)
        tenant_id, at, platform, once = request.session.get(ASKED) or (0, 0, "", "")
        if tenant_id != request.tenant_id or time.time() - at > ASKED_SECONDS or not secrets.compare_digest(once.encode(), s.validated_data["once"].encode()):
            raise DomainError(code="social_connect_again")
        with client.slot():
            acc = client.company("accounts.confirm", 45, "account", account_id=s.validated_data["account_id"], platform=platform)["account"]
        request.session.pop(ASKED, None)
        audit("social.connected", tenant_id=request.tenant_id, actor=request.user, object_type="SocialAccount", object_id=s.validated_data["account_id"], data={"platform": platform})
        return Response({k: acc.get(k) for k in LINKS})


class SocialAccountView(SocialAPIView):
    required_permissions = {"DELETE": "org.manage"}

    @extend_schema(responses={204: None})
    def delete(self, request, ref):
        with client.slot():
            client.company("accounts.disconnect", 25, account_id=ref)
        audit("social.disconnect", tenant_id=request.tenant_id, actor=request.user, object_type="SocialAccount", object_id=ref)
        return Response(status=204)


class WriteIn(serializers.Serializer):
    idea = serializers.CharField(max_length=1000)
    language = serializers.ChoiceField(choices=[("ar", "ar"), ("en", "en")], default="ar")
    tone = serializers.ChoiceField(choices=[("friendly", "friendly"), ("formal", "formal"), ("short", "short")], default="friendly")


class SocialWriteView(SocialAPIView):
    throttle_scope = "social_ai"         # the slowest call

    @extend_schema(request=WriteIn, responses=dict)
    def post(self, request):
        s = WriteIn(data=request.data)
        s.is_valid(raise_exception=True)
        with client.slot():
            return Response({"text": client.company("ai.write", 45, "text", business=request.membership.tenant.name[:500], **s.validated_data)["text"]})


class SocialMediaView(SocialAPIView):
    parser_classes = [MultiPartParser]

    @extend_schema(request={"multipart/form-data": OpenApiTypes.OBJECT}, responses=dict)
    def post(self, request):
        f = request.FILES.get("file")
        if f is None or not 0 < f.size <= IMAGE_BYTES:
            raise DomainError(code="social_bad_image")
        picture = to_jpeg(f, side=2048, quality=88)
        with client.slot():
            d = client.company("media.upload", 45, "url", data=base64.b64encode(picture).decode())
        return Response({"id": d["id"], "url": d["url"]}, status=201)


class PostIn(serializers.Serializer):
    text = serializers.CharField(max_length=5000)
    account_ids = serializers.ListField(child=serializers.CharField(max_length=64), min_length=1, max_length=20)
    media_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=10, default=list)
    at = serializers.DateTimeField(required=False, allow_null=True, default=None)     # empty: now


class SocialPostsView(SocialAPIView):
    @extend_schema(request=PostIn, responses=dict)
    def post(self, request):
        key = request.headers.get("Idempotency-Key") or ""
        if not 0 < len(key) <= 80:
            raise DomainError(code="idempotency_key_required")
        s = PostIn(data=request.data)
        s.is_valid(raise_exception=True)
        v, at = s.validated_data, s.validated_data["at"]
        when = {"when": "schedule", "time": at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")} if at else {"when": "now"}
        with client.slot():
            # the service keeps the key and answers a repeat with the first result
            post = client.company("posts.create", 45, request_id=key, text=v["text"], account_ids=v["account_ids"], media_ids=v["media_ids"], **when)["post"]
        audit("social.post", tenant_id=request.tenant_id, actor=request.user, object_type="SocialPost", object_id=post["id"], data={**when, "accounts": len(v["account_ids"])})
        return Response(post, status=201)


class SocialPostView(SocialAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, ref):
        with client.slot():
            client.company("posts.delete", 25, post_id=ref)
        audit("social.post_cancelled", tenant_id=request.tenant_id, actor=request.user, object_type="SocialPost", object_id=ref)
        return Response(status=204)
