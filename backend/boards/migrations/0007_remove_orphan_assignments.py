from django.db import migrations
from django.db.models import Exists, OuterRef


def remove_orphan_assignments(apps, schema_editor):
    # assignments left behind by members removed before this fix
    AssignedTask = apps.get_model("boards", "AssignedTask")
    UserBoard = apps.get_model("boards", "UserBoard")
    still_member = UserBoard.objects.filter(user=OuterRef("user"), board=OuterRef("task__board"))
    AssignedTask.objects.exclude(Exists(still_member)).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("boards", "0006_task_description_blank"),
    ]

    operations = [
        migrations.RunPython(remove_orphan_assignments, migrations.RunPython.noop),
    ]
