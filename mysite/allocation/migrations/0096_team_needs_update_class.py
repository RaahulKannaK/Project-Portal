from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0095_announcement_review_scope"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="needs_update_class",
            field=models.BooleanField(default=False),
        ),
    ]
