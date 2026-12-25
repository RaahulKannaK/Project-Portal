# Generated for variable-length student registration identifiers.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("allocation", "0086_hod_hod_login"),
    ]

    operations = [
        migrations.AlterField(
            model_name="student",
            name="student_id",
            field=models.CharField(max_length=255, primary_key=True, serialize=False),
        ),
        migrations.AlterField(
            model_name="stu_login",
            name="username",
            field=models.CharField(max_length=255, unique=True),
        ),
    ]
