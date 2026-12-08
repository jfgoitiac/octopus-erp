from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academico', '0036_intervencion_calificacion'),
    ]

    operations = [
        migrations.AddField(
            model_name='materia',
            name='puntos_aporte_externo',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True),
        ),
    ]
