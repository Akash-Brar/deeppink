from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("distribution", "0010_remove_hostedimage_image_hostedimage_content_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="EntryDelivery",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("recipient_id", models.URLField(max_length=500)),
                ("recipient_host", models.URLField(max_length=500)),
                ("delivered_at", models.DateTimeField(auto_now_add=True)),
                ("last_attempt_at", models.DateTimeField(auto_now=True)),
                ("entry", models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="deliveries", to="distribution.entry")),
            ],
            options={
                "unique_together": {("entry", "recipient_id")},
            },
        ),
        migrations.AddIndex(
            model_name="entrydelivery",
            index=models.Index(fields=["recipient_id"], name="distributio_recipie_b2e6f7_idx"),
        ),
    ]
