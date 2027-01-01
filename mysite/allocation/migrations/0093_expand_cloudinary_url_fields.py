# Generated for longer Cloudinary delivery URLs.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0092_expand_projectfile_type_for_dynamic_requirements"),
    ]

    operations = [
        migrations.AlterField(
            model_name="projectfile",
            name="cloudinary_url",
            field=models.URLField(max_length=2048),
        ),
        migrations.AlterField(
            model_name="projectremarks",
            name="cloudinary_url",
            field=models.URLField(max_length=2048),
        ),
    ]
