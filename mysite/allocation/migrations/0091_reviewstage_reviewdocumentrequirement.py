def seed_default_review_stages(apps):
    Stage = apps.get_model("allocation", "ReviewStage")
    Requirement = apps.get_model("allocation", "ReviewDocumentRequirement")
    defaults = [
        ("Zeroth Review", "zeroth-review", ["PPT", "Abstract", "Base Paper"]),
        ("First Review", "first-review", ["PPT"]),
        ("Second Review", "second-review", ["PPT"]),
        ("Third Review", "third-review", ["PPT"]),
    ]
    for order, (name, slug, documents) in enumerate(defaults, start=1):
        stage, _ = Stage.objects.get_or_create(
            slug=slug, defaults={"name": name, "order": order * 10, "is_active": True}
        )
        for doc_order, document in enumerate(documents, start=1):
            key = document.lower().replace(" ", "-")
            Requirement.objects.get_or_create(
                stage=stage, key=key,
                defaults={
                    "name": document,
                    "is_required": True,
                    "is_active": True,
                    "order": doc_order * 10,
                    "allowed_extensions": "pdf,ppt,pptx,doc,docx",
                },
            )


from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("allocation", "0090_announcement_circular_pdf_audiences")]

    operations = [
        migrations.CreateModel(
            name="ReviewStage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=100, unique=True)),
                ("slug", models.SlugField(max_length=100, unique=True)),
                ("description", models.TextField(blank=True)),
                ("order", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["order", "id"]},
        ),
        migrations.CreateModel(
            name="ReviewDocumentRequirement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("key", models.SlugField(max_length=120)),
                ("is_required", models.BooleanField(default=True)),
                ("is_active", models.BooleanField(default=True)),
                ("order", models.PositiveIntegerField(default=0)),
                ("allowed_extensions", models.CharField(default="pdf,ppt,pptx,doc,docx", max_length=120)),
                ("stage", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="document_requirements", to="allocation.reviewstage")),
            ],
            options={"ordering": ["order", "id"]},
        ),
        migrations.RunPython(
            code=lambda apps, schema_editor: seed_default_review_stages(apps),
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="reviewdocumentrequirement",
            constraint=models.UniqueConstraint(fields=("stage", "key"), name="unique_review_document_key_per_stage"),
        ),
    ]
