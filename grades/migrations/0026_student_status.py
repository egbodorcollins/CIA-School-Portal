from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grades', '0025_passwordresetrequest'),
    ]

    operations = [
        migrations.AddField(
            model_name='student',
            name='status',
            field=models.CharField(
                choices=[('active', 'Active'), ('left', 'Left school'), ('expelled', 'Expelled')],
                db_index=True,
                default='active',
                max_length=12,
            ),
        ),
    ]
