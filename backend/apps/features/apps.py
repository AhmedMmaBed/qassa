from django.apps import AppConfig


def _changed(sender, **kw):
    if sender._meta.app_label == "features" or sender.__name__ in ("Subscription", "Plan"):
        from apps.tenancy.context import forget
        forget()


class FeaturesConfig(AppConfig):
    name = "apps.features"
    label = "features"

    def ready(self):
        from django.db.models.signals import post_delete, post_save
        for signal in (post_save, post_delete):      # what a request remembers about features ends with any change to them
            signal.connect(_changed, dispatch_uid=f"features-changed-{id(signal)}")
