from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0094_review_document_remark"),
    ]

    operations = [
        migrations.AddField(
            model_name="announcement",
            name="review_stage",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="announcement",
            name="review_document_key",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
        migrations.AddField(
            model_name="announcement",
            name="review_document_name",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
    ]
