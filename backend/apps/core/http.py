"""Shared settings for server-to-server HTTP calls."""

# Sent on every outbound call. urllib's default ("Python-urllib/3.x") is refused by Cloudflare's browser integrity
# check (403, error 1010), which looks exactly like a rejected API key.
USER_AGENT = "QassaPOS/1.0"
