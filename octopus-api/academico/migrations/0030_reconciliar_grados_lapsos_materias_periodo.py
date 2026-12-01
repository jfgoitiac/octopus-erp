from django.db import migrations
from django.db.models import Max, Min, Q


def reconciliar_grados_lapsos_materias(apps, schema_editor):
    """Completa la vinculación de GradoSeccion, Lapso, Materia y registros
    académicos legacy que quedaron sin periodo_id/grado_id porque 0022 corrió
    antes de que existiera la Sede/PeriodoEscolar en producción."""
    PeriodoEscolar = apps.get_model('academico', 'PeriodoEscolar')
    GradoSeccion = apps.get_model('academico', 'GradoSeccion')
    Lapso = apps.get_model('academico', 'Lapso')
    Materia = apps.get_model('academico', 'Materia')
    Nota = apps.get_model('academico', 'Nota')
    Asistencia = apps.get_model('academico', 'Asistencia')
    HorarioClase = apps.get_model('academico', 'HorarioClase')
    PaqueteHorario = apps.get_model('academico', 'PaqueteHorario')
    ConfiguracionGrado = apps.get_model('secretaria', 'ConfiguracionGrado')
    Alumno = apps.get_model('secretaria', 'Alumno')
    Inscripcion = apps.get_model('secretaria', 'Inscripcion')

    periodos = list(PeriodoEscolar.objects.all().order_by('-fecha_inicio', 'id'))
    if not periodos:
        return

    def asegurar_grado(periodo, nombre):
        limpio = (nombre or '').strip()
        if not limpio:
            return None
        existente = GradoSeccion.objects.filter(
            periodo_id=periodo.id, nombre__iexact=limpio
        ).first()
        if existente:
            return existente
        codigo_base = limpio.upper()[:50]
        codigo = codigo_base
        sufijo = 1
        while GradoSeccion.objects.filter(periodo_id=periodo.id, codigo=codigo).exists():
            sufijo += 1
            etiqueta = f'_{sufijo}'
            codigo = f'{codigo_base[:50 - len(etiqueta)]}{etiqueta}'
        grado, _ = GradoSeccion.objects.get_or_create(
            periodo_id=periodo.id,
            nombre=limpio,
            defaults={'codigo': codigo, 'activo': True},
        )
        return grado

    # 1. Crear GradoSeccion en cada PeriodoEscolar a partir de ConfiguracionGrado,
    #    Materia y Alumno para que los selectores de Grado/Año nunca queden vacíos.
    nombres_grado = []
    vistos = set()
    for fuente in (
        ConfiguracionGrado.objects.order_by('grado_seccion').values_list('grado_seccion', flat=True),
        Materia.objects.values_list('grado_seccion', flat=True).distinct(),
        Alumno.objects.filter(activo=True).exclude(grado_seccion='').values_list('grado_seccion', flat=True).distinct(),
    ):
        for nombre in fuente:
            limpio = (nombre or '').strip()
            if limpio and limpio.lower() not in vistos:
                vistos.add(limpio.lower())
                nombres_grado.append(limpio)

    for periodo in periodos:
        for nombre in nombres_grado:
            asegurar_grado(periodo, nombre)

    periodo_activo = next((p for p in periodos if p.estado == 'activo'), periodos[0])

    # 2. Reconciliar Lapsos sin periodo_id
    for lapso in Lapso.objects.filter(periodo__isnull=True):
        nombre_lapso_periodo = (lapso.periodo_escolar or '').strip()
        destino = PeriodoEscolar.objects.filter(nombre=nombre_lapso_periodo).first() if nombre_lapso_periodo else None
        if not destino and nombre_lapso_periodo:
            rango = Lapso.objects.filter(periodo_escolar=nombre_lapso_periodo).aggregate(
                inicio=Min('fecha_inicio'), fin=Max('fecha_fin')
            )
            inicio, fin = rango['inicio'], rango['fin']
            if inicio and fin and fin >= inicio:
                solapado = PeriodoEscolar.objects.filter(
                    sede_id=periodo_activo.sede_id,
                    fecha_inicio__lte=fin,
                    fecha_fin__gte=inicio,
                ).exists()
                if not solapado:
                    destino = PeriodoEscolar.objects.create(
                        sede_id=periodo_activo.sede_id,
                        nombre=nombre_lapso_periodo,
                        fecha_inicio=inicio,
                        fecha_fin=fin,
                        estado='cerrado',
                    )
                    for nombre in nombres_grado:
                        asegurar_grado(destino, nombre)
        if not destino:
            destino = periodo_activo
        lapso.periodo_id = destino.id
        lapso.save(update_fields=['periodo'])

    # 3. Reconciliar Materias sin periodo_id o grado_id hacia el período activo
    for materia in Materia.objects.filter(Q(periodo__isnull=True) | Q(grado__isnull=True)):
        periodo_obj = (
            PeriodoEscolar.objects.filter(pk=materia.periodo_id).first()
            if materia.periodo_id
            else periodo_activo
        )
        grado_obj = asegurar_grado(periodo_obj, materia.grado_seccion)
        cambios = []
        if materia.sede_id is None:
            materia.sede_id = periodo_obj.sede_id
            cambios.append('sede')
        if materia.periodo_id is None:
            materia.periodo_id = periodo_obj.id
            cambios.append('periodo')
        if grado_obj and materia.grado_id is None:
            materia.grado_id = grado_obj.id
            cambios.append('grado')
        if cambios:
            materia.save(update_fields=cambios)

    # 4. Reconciliar PaqueteHorario sin periodo_id
    for paquete in PaqueteHorario.objects.filter(periodo__isnull=True):
        destino = (
            PeriodoEscolar.objects.filter(nombre=(paquete.periodo_escolar or '').strip()).first()
            or periodo_activo
        )
        cambios = ['periodo']
        paquete.periodo_id = destino.id
        if paquete.sede_id is None:
            paquete.sede_id = destino.sede_id
            cambios.append('sede')
        paquete.save(update_fields=cambios)

    # 5. Reconciliar Inscripcion, Nota, Asistencia y HorarioClase sin periodo_id/grado_id
    for insc in Inscripcion.objects.filter(Q(periodo__isnull=True) | Q(grado__isnull=True)):
        destino = (
            PeriodoEscolar.objects.filter(nombre=(insc.periodo_escolar or '').strip()).first()
            or periodo_activo
        )
        cambios = []
        if insc.periodo_id is None:
            insc.periodo_id = destino.id
            cambios.append('periodo')
        if insc.grado_id is None:
            alumno = Alumno.objects.filter(pk=insc.alumno_id).first()
            grado_txt = (alumno.grado_seccion if alumno else '') or ''
            grado_obj = asegurar_grado(destino, grado_txt)
            if grado_obj:
                insc.grado_id = grado_obj.id
                cambios.append('grado')
        if cambios:
            insc.save(update_fields=cambios)

    for nota in Nota.objects.filter(periodo__isnull=True).select_related('lapso'):
        if nota.lapso_id and nota.lapso.periodo_id:
            nota.periodo_id = nota.lapso.periodo_id
            nota.save(update_fields=['periodo'])

    for asist in Asistencia.objects.filter(Q(periodo__isnull=True) | Q(grado__isnull=True)).select_related('alumno'):
        cambios = []
        if asist.sede_id is None:
            asist.sede_id = periodo_activo.sede_id
            cambios.append('sede')
        if asist.periodo_id is None:
            asist.periodo_id = periodo_activo.id
            cambios.append('periodo')
        if asist.grado_id is None and asist.alumno_id and asist.alumno.grado_seccion:
            grado_obj = asegurar_grado(periodo_activo, asist.alumno.grado_seccion)
            if grado_obj:
                asist.grado_id = grado_obj.id
                cambios.append('grado')
        if cambios:
            asist.save(update_fields=cambios)

    for horario in HorarioClase.objects.filter(Q(periodo__isnull=True) | Q(grado__isnull=True)).select_related('materia'):
        cambios = []
        if horario.periodo_id is None and horario.materia_id and horario.materia.periodo_id:
            horario.periodo_id = horario.materia.periodo_id
            cambios.append('periodo')
        if horario.grado_id is None and horario.materia_id and horario.materia.grado_id:
            horario.grado_id = horario.materia.grado_id
            cambios.append('grado')
        if cambios:
            horario.save(update_fields=cambios)


class Migration(migrations.Migration):
    dependencies = [
        ('academico', '0029_asegurar_sede_y_periodo_principal'),
    ]

    operations = [
        migrations.RunPython(reconciliar_grados_lapsos_materias, migrations.RunPython.noop),
    ]
