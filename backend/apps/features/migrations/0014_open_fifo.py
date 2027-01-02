"""First in, first out can be given to a company. It is in no plan and no activity, so it stays off until the platform grants it; the company's owner
then chooses, with its own accountant."""
from django.db import migrations


def is_active(on):
    return lambda apps, schema_editor: apps.get_model("features", "Feature").objects.filter(code="fifo_costing").update(is_active=on)


class Migration(migrations.Migration):
    dependencies = [("features", "0013_fifo_costing")]
    operations = [migrations.RunPython(is_active(True), is_active(False))]
