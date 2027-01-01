from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0091_reviewstage_reviewdocumentrequirement"),
    ]

    operations = [
        migrations.AlterField(
            model_name="projectfile",
            name="file_type",
            field=models.CharField(max_length=120),
        ),
    ]
