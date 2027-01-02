from django.apps import AppConfig


class PlatformConfig(AppConfig):
    name = "apps.platform"
    label = "platform"

    def ready(self):
        from apps.platform.services import billing, coolify, leads, signup, site_chat, tickets  # noqa: F401  register the outbox handlers
