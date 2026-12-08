import django.db.models.deletion
import simple_history.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('academico', '0027_integridad_horarios_fase5'),
        ('secretaria', '0033_inscripcion_grado_inscripcion_periodo'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AjusteConsejoEvaluacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('acumulada_original', models.DecimalField(decimal_places=2, max_digits=5)),
                ('acumulada_ajustada', models.PositiveSmallIntegerField()),
                ('ajuste', models.SmallIntegerField(default=0)),
                ('definitiva', models.PositiveSmallIntegerField()),
                ('observacion', models.TextField()),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
                ('alumno', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ajustes_consejo', to='secretaria.alumno')),
                ('creado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ajustes_consejo_creados', to=settings.AUTH_USER_MODEL)),
                ('lapso', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ajustes_consejo', to='academico.lapso')),
                ('materia', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='ajustes_consejo', to='academico.materia')),
            ],
            options={'ordering': ['materia_id', 'alumno__apellido', 'alumno__nombre']},
        ),
        migrations.CreateModel(
            name='HistoricalAjusteConsejoEvaluacion',
            fields=[
                ('id', models.BigIntegerField(blank=True, db_index=True, verbose_name='ID')),
                ('acumulada_original', models.DecimalField(decimal_places=2, max_digits=5)),
                ('acumulada_ajustada', models.PositiveSmallIntegerField()),
                ('ajuste', models.SmallIntegerField(default=0)),
                ('definitiva', models.PositiveSmallIntegerField()),
                ('observacion', models.TextField()),
                ('creado_en', models.DateTimeField(blank=True, editable=False)),
                ('actualizado_en', models.DateTimeField(blank=True, editable=False)),
                ('history_id', models.AutoField(primary_key=True, serialize=False)),
                ('history_date', models.DateTimeField(db_index=True)),
                ('history_change_reason', models.CharField(max_length=100, null=True)),
                ('history_type', models.CharField(choices=[('+', 'Created'), ('~', 'Changed'), ('-', 'Deleted')], max_length=1)),
                ('alumno', models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='secretaria.alumno')),
                ('creado_por', models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('history_user', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('lapso', models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='academico.lapso')),
                ('materia', models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name='+', to='academico.materia')),
            ],
            options={'verbose_name': 'historical ajuste consejo evaluacion', 'verbose_name_plural': 'historical ajuste consejo evaluacions', 'ordering': ('-history_date',), 'get_latest_by': ('history_date',)},
            bases=(simple_history.models.HistoricalChanges, models.Model),
        ),
        migrations.AddConstraint(model_name='ajusteconsejoevaluacion', constraint=models.UniqueConstraint(fields=('alumno', 'materia', 'lapso'), name='academico_ajuste_consejo_unico')),
        migrations.AddConstraint(model_name='ajusteconsejoevaluacion', constraint=models.CheckConstraint(condition=models.Q(('acumulada_ajustada__gte', 0), ('acumulada_ajustada__lte', 20)), name='academico_consejo_acumulada_rango')),
        migrations.AddConstraint(model_name='ajusteconsejoevaluacion', constraint=models.CheckConstraint(condition=models.Q(('definitiva__gte', 0), ('definitiva__lte', 20)), name='academico_consejo_definitiva_rango')),
    ]
