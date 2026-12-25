# Persistent import jobs allow large uploads to be processed in resumable batches.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0087_expand_student_registration_number"),
    ]

    operations = [
        migrations.CreateModel(
            name="ImportJob",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("import_type", models.CharField(max_length=20)),
                ("created_by", models.CharField(db_index=True, max_length=100)),
                ("payload", models.TextField()),
                ("mapping", models.TextField()),
                ("status", models.CharField(db_index=True, default="queued", max_length=20)),
                ("total_rows", models.PositiveIntegerField(default=0)),
                ("next_row", models.PositiveIntegerField(default=0)),
                ("imported", models.PositiveIntegerField(default=0)),
                ("skipped", models.PositiveIntegerField(default=0)),
                ("errors", models.TextField(default="[]")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
