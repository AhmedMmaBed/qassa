"""The visitor's own address behind Cloudflare and our proxies.

`kuw1.com` is served through Cloudflare, so the address our first proxy saw is Cloudflare's, shared by many visitors. Cloudflare
puts the visitor's in CF-Connecting-IP and overwrites whatever the visitor sent under that name. The header is therefore believed
only when the address our proxy saw is one of Cloudflare's; anyone who reaches the server directly is known by their own address."""
import ipaddress

from rest_framework.throttling import BaseThrottle

from apps.core.throttling import AtomicScopedRateThrottle

# https://www.cloudflare.com/ips-v4 and ips-v6 (December 2026). A range missing here only makes its visitors share one limit.
CLOUDFLARE = [ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20",
    "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13",
    "131.0.72.0/22", "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32", "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32")]


def _address(raw):
    try:
        return ipaddress.ip_address((raw or "").strip())
    except ValueError:
        return None


def visitor_ip(request) -> str | None:
    seen = _address(BaseThrottle().get_ident(request)) or _address(request.META.get("REMOTE_ADDR"))
    if seen and any(seen in net for net in CLOUDFLARE if net.version == seen.version):
        seen = _address(request.META.get("HTTP_CF_CONNECTING_IP")) or seen
    return str(seen) if seen else None


class VisitorRateThrottle(AtomicScopedRateThrottle):
    """Counts by the visitor's own address; an IPv6 visitor holds a whole /64, so that is what is counted."""
    def get_ident(self, request):
        ip = _address(visitor_ip(request))
        if ip is None:
            return "unknown"
        return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)
