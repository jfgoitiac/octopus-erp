from django.db import migrations, models


def habilitar_inicio_incompleto_existentes(apps, schema_editor):
    CouncilConfiguration = apps.get_model('consejo_evaluacion', 'CouncilConfiguration')
    CouncilConfiguration.objects.filter(permitir_inicio_incompleto=False).update(
        permitir_inicio_incompleto=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('consejo_evaluacion', '0002_alter_councilconfiguration_politica_aprobacion_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='councilconfiguration',
            name='permitir_inicio_incompleto',
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name='historicalcouncilconfiguration',
            name='permitir_inicio_incompleto',
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(
            habilitar_inicio_incompleto_existentes,
            migrations.RunPython.noop,
        ),
    ]
