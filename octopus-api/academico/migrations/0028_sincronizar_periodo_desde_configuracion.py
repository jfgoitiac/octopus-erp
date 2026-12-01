from django.db import migrations


def sincronizar_periodos_existentes(apps, schema_editor):
    """Crea automáticamente el PeriodoEscolar basado en ConfiguracionSistema
    para cada sede activa que aún no lo tenga registrado al desplegar."""
    PeriodoEscolar = apps.get_model('academico', 'PeriodoEscolar')
    ConfiguracionSistema = apps.get_model('secretaria', 'ConfiguracionSistema')
    Sede = apps.get_model('multisede', 'Sede')

    config_global = ConfiguracionSistema.objects.first()

    for sede in Sede.objects.filter(activa=True).select_related('configuracion').order_by('id'):
        cfg = sede.configuracion if sede.configuracion_id else config_global
        if not cfg:
            continue

        nombre = (cfg.periodo_escolar_activo or '').strip()
        inicio = cfg.fecha_inicio_ano_escolar
        fin = cfg.fecha_fin_ano_escolar
        if not nombre or not inicio or not fin or fin < inicio:
            continue

        if PeriodoEscolar.objects.filter(sede_id=sede.id, nombre=nombre).exists():
            continue

        solapado = PeriodoEscolar.objects.filter(
            sede_id=sede.id,
            fecha_inicio__lte=fin,
            fecha_fin__gte=inicio,
        ).exists()
        if solapado:
            continue

        ya_hay_activo = PeriodoEscolar.objects.filter(
            sede_id=sede.id, estado='activo'
        ).exists()
        PeriodoEscolar.objects.create(
            sede_id=sede.id,
            nombre=nombre,
            fecha_inicio=inicio,
            fecha_fin=fin,
            estado='planificado' if ya_hay_activo else 'activo',
        )


class Migration(migrations.Migration):
    dependencies = [
        ('academico', '0027_integridad_horarios_fase5'),
        ('secretaria', '0033_inscripcion_grado_inscripcion_periodo'),
    ]

    operations = [
        migrations.RunPython(sincronizar_periodos_existentes, migrations.RunPython.noop),
    ]
