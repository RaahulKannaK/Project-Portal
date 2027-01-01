# Coordinate-preserving annotations for dynamic mentor review documents.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0093_expand_cloudinary_url_fields"),
    ]

    operations = [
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
    ]
