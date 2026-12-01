from django.db import migrations


def asegurar_sede_y_periodo_principal(apps, schema_editor):
    """En instalaciones single-sede sin registro en multisede_sede, crea la
    Sede principal a partir de ConfiguracionSistema y asegura el PeriodoEscolar
    correspondiente al año escolar configurado."""
    PeriodoEscolar = apps.get_model('academico', 'PeriodoEscolar')
    ConfiguracionSistema = apps.get_model('secretaria', 'ConfiguracionSistema')
    Sede = apps.get_model('multisede', 'Sede')

    config_global = ConfiguracionSistema.objects.first()
    if not config_global:
        return

    sedes = list(Sede.objects.filter(activa=True).select_related('configuracion').order_by('id'))
    if not sedes:
        nombre_sede = (config_global.nombre_colegio or '').strip() or 'Sede Principal'
        sede_principal, _ = Sede.objects.get_or_create(
            nombre=nombre_sede,
            defaults={
                'rif': (config_global.rif or '').strip()[:20],
                'direccion': config_global.direccion_colegio or '',
                'telefono': (config_global.telefono_colegio or '').strip()[:20],
                'correo': config_global.correo_colegio or '',
                'municipio': (config_global.municipio or '').strip()[:100],
                'estado': (config_global.estado_colegio or '').strip()[:100],
                'activa': True,
                'configuracion_id': config_global.pk,
            },
        )
        if not sede_principal.activa:
            sede_principal.activa = True
            sede_principal.save(update_fields=['activa'])
        sedes = [sede_principal]

    for sede in sedes:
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
        ('academico', '0028_sincronizar_periodo_desde_configuracion'),
    ]

    operations = [
        migrations.RunPython(asegurar_sede_y_periodo_principal, migrations.RunPython.noop),
    ]
