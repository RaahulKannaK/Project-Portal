# Coordinate-preserving annotations for dynamic mentor review documents.
# The table may already exist in TiDB after an interrupted earlier deployment.
# Keep Django's migration state in sync without dropping or recreating that data.
from django.db import migrations, models


def create_table_if_missing(apps, schema_editor):
    table_name = "allocation_reviewdocumentremark"
    existing_tables = set(schema_editor.connection.introspection.table_names())
    if table_name in existing_tables:
        return

    # RunPython receives the *pre-migration* app registry, so this model must
    # be built here rather than fetched with apps.get_model().
    attrs = {
        "__module__": "allocation.models",
        "id": models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
        "team_name": models.CharField(max_length=255),
        "mentor_name": models.CharField(max_length=255),
        "review_stage": models.CharField(max_length=10),
        "document_key": models.CharField(max_length=100),
        "heading": models.CharField(max_length=255),
        "remark": models.TextField(),
        "color": models.CharField(max_length=20, default="#ffe066"),
        "coordinates": models.TextField(default="{}", blank=True),
        "created_at": models.DateTimeField(auto_now_add=True),
        "updated_at": models.DateTimeField(auto_now=True),
        "Meta": type("Meta", (), {
            "app_label": "allocation",
            "db_table": table_name,
            "ordering": ("id",),
            "unique_together": {("team_name", "mentor_name", "review_stage", "document_key", "heading")},
        }),
    }
    model = type("ReviewDocumentRemark", (models.Model,), attrs)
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
