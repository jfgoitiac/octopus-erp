from django.db import migrations


def reconciliar_sede_alumnos_docentes(apps, schema_editor):
    """En instalaciones de una sola sede, asigna la sede principal a todos los
    Alumno, Docente, Materia, Asistencia y Pago que aún tengan sede_id=NULL.

    Evita el descalce entre Materia.sede_id=<sede_principal> y Alumno/Docente
    con sede_id=NULL que bloqueaba el pase de lista, notas, boletines,
    incidentes y asignación de materias."""
    Sede = apps.get_model('multisede', 'Sede')
    sedes_activas = list(Sede.objects.filter(activa=True).order_by('id')[:2])
    if len(sedes_activas) != 1:
        return

    sede_id = sedes_activas[0].id
    for app_label, model_name in (
        ('secretaria', 'Alumno'),
        ('academico', 'Docente'),
        ('academico', 'Materia'),
        ('academico', 'Asistencia'),
        ('cobranza', 'Pago'),
    ):
        modelo = apps.get_model(app_label, model_name)
        modelo.objects.filter(sede__isnull=True).update(sede_id=sede_id)


class Migration(migrations.Migration):
    dependencies = [
        ('academico', '0030_reconciliar_grados_lapsos_materias_periodo'),
        ('cobranza', '0009_pago_sede'),
    ]

    operations = [
        migrations.RunPython(reconciliar_sede_alumnos_docentes, migrations.RunPython.noop),
    ]
