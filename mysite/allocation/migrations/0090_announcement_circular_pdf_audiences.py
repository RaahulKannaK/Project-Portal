# Generated for optional announcement circular attachments and expanded audiences.
from django.db import migrations, models
import cloudinary_storage.storage


class Migration(migrations.Migration):
    dependencies = [
        ("allocation", "0089_expand_team_and_allocation_titles"),
    ]

    operations = [
        migrations.AddField(
            model_name="announcement",
            name="circular_pdf",
            field=models.FileField(
                blank=True,
                null=True,
                storage=cloudinary_storage.storage.MediaCloudinaryStorage(),
                upload_to="announcements/circulars/",
            ),
        ),
        migrations.AlterField(
            model_name="announcement",
            name="target_role",
            field=models.CharField(
                choices=[
                    ("student", "Students"),
                    ("mentor", "Mentors / Guides"),
                    ("hod", "HODs"),
                    ("both", "Students & Mentors"),
                    ("all", "Everyone"),
                ],
                max_length=20,
            ),
        ),
    ]
