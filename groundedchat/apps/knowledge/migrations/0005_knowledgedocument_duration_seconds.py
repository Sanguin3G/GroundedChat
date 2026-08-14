from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("knowledge", "0004_knowledge_graph"),
    ]

    operations = [
        migrations.AddField(
            model_name="knowledgedocument",
            name="duration_seconds",
            field=models.FloatField(blank=True, null=True),
        ),
    ]
