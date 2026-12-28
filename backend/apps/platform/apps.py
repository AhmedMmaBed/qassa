from django.apps import AppConfig


class PlatformConfig(AppConfig):
    name = "apps.platform"
    label = "platform"

    def ready(self):
        from apps.platform.services import coolify, leads  # noqa: F401  register the outbox handlers
