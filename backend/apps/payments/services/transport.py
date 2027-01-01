"""One way out to the payment companies: JSON answers, a time limit, and an error of ours when they cannot be reached."""
import json
import urllib.error
import urllib.request

from apps.core.errors import DomainError
from apps.core.http import USER_AGENT


class GatewayUnavailable(DomainError):
    status_code = 424   # not 502: Cloudflare replaces an origin 502/504 with its own page and the code is lost
    code = "gateway_unavailable"


def send(method, url, headers, data: bytes | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, method=method, data=data, headers={"Accept": "application/json", "Content-Type": "application/json",
                                                                         "User-Agent": USER_AGENT, **headers})
    try:
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected -- URL from trusted gateway settings/DB, not user input (server-to-server)
        with urllib.request.urlopen(req, timeout=20) as res:  # nosec B310 -- URL from trusted gateway settings/DB, not user input
            return res.status, _object(res.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, _object(e.read())
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise GatewayUnavailable(message=str(e)[:200])


def _object(raw: bytes) -> dict:
    d = json.loads(raw or b"{}")
    return d if isinstance(d, dict) else {}
