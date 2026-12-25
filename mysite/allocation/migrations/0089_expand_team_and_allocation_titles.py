from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0088_importjob"),
    ]

    operations = [
        migrations.AlterField(
            model_name="team",
            name="project_title",
            field=models.CharField(blank=True, max_length=255, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name="allocationresult",
            name="team_name",
            field=models.CharField(max_length=255),
        ),
    ]