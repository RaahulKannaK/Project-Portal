# Coordinate-preserving annotations for dynamic mentor review documents.
# TiDB may retain the table after an interrupted deployment even when Django
# did not record this migration. Make the database operation safe to retry.
from django.db import migrations, models


def create_table_if_missing(apps, schema_editor):
    model = apps.get_model("allocation", "ReviewDocumentRemark")
    table_name = model._meta.db_table
    existing_tables = set(schema_editor.connection.introspection.table_names())
    if table_name not in existing_tables:
        schema_editor.create_model(model)


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0093_expand_cloudinary_url_fields"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    create_table_if_missing,
                    reverse_code=migrations.RunPython.noop,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="ReviewDocumentRemark",
                    fields=[
                        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                        ("team_name", models.CharField(max_length=255)),
                        ("mentor_name", models.CharField(max_length=255)),
                        ("review_stage", models.CharField(max_length=10)),
                        ("document_key", models.CharField(max_length=100)),
                        ("heading", models.CharField(max_length=255)),
                        ("remark", models.TextField()),
                        ("color", models.CharField(default="#ffe066", max_length=20)),
                        ("coordinates", models.TextField(blank=True, default="{}")),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        ("updated_at", models.DateTimeField(auto_now=True)),
                    ],
                    options={
                        "ordering": ("id",),
                        "unique_together": {("team_name", "mentor_name", "review_stage", "document_key", "heading")},
                    },
                ),
            ],
        ),
    ]
