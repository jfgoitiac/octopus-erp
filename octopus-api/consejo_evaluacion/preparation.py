"""Servicios de preparación del Consejo de Evaluación Digital (Fase F2).

Usa ``academico.calificaciones`` como única fuente de verdad para detectar
notas faltantes, inconsistencias y promedios provisionales, aplicando la escala,
umbral y redondeo definidos en ``CouncilConfiguration`` (cero reglas hardcodeadas).
"""

from decimal import Decimal, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP

from django.db import transaction
from rest_framework import status

from academico.calificaciones import calcular_calificacion, validar_configuracion
from academico.models import Asistencia, Materia
from secretaria.models import Alumno

from .models import (
    CouncilParticipant,
    CouncilStudent,
    EvaluationCouncil,
    GradeSnapshot,
)
from .services import registrar_auditoria
from .state_machine import ConsejoError, validar_transicion_consejo


ROUNDING_MAP = {
    'ROUND_HALF_UP': ROUND_HALF_UP,
    'ROUND_HALF_EVEN': ROUND_HALF_EVEN,
    'ROUND_DOWN': ROUND_DOWN,
    'ROUND_UP': ROUND_UP,
}


def cuantizar(valor, decimales, metodo_redondeo):
    if valor is None:
        return None
    dec = Decimal(str(valor))
    step = Decimal('1') if decimales == 0 else Decimal('10') ** (-int(decimales))
    rounding = ROUNDING_MAP.get(metodo_redondeo, ROUND_HALF_UP)
    return dec.quantize(step, rounding=rounding)


def _materias_elegibles_consejo(council, cfg):
    """Obtiene las materias activas de la sección según la configuración del consejo."""
    qs = Materia.objects.filter(
        sede_id=council.sede_id,
        grado_seccion__iexact=council.grado.nombre,
        activa=True,
    ).select_related('docente').order_by('nombre', 'id')

    # Si existen materias vinculadas explícitamente a este grado/período, priorizarlas
    qs_exacto = qs.filter(grado_id=council.grado_id)
    if qs_exacto.exists():
        qs = qs_exacto

    if not cfg.get('incluir_materias_literales', False):
        qs = qs.filter(tipo_evaluacion='numerica')
    if cfg.get('solo_materias_para_promedio', True):
        qs = qs.filter(cuenta_para_promedio=True)
    return list(qs)


def _alumnos_seccion(council):
    return list(
        Alumno.objects.filter(
            sede_id=council.sede_id,
            grado_seccion__iexact=council.grado.nombre,
        ).order_by('apellido', 'nombre', 'id')
    )


def _porcentaje_asistencia_lapso(alumno, lapso):
    qs = Asistencia.objects.filter(
        alumno=alumno,
        fecha__gte=lapso.fecha_inicio,
        fecha__lte=lapso.fecha_fin,
    )
    total = qs.count()
    if not total:
        return None
    presentes = qs.filter(presente=True).count()
    return cuantizar(Decimal(presentes) * Decimal('100') / Decimal(total), 2, 'ROUND_HALF_UP')


def _ordenar_filas_estudiantes(filas, orden_discusion):
    if orden_discusion == 'promedio_asc':
        filas.sort(key=lambda f: (f['promedio_original'] is None, f['promedio_original'] or Decimal('0'), f['apellido'], f['nombre']))
    elif orden_discusion == 'promedio_desc':
        filas.sort(key=lambda f: (f['promedio_original'] is None, -(f['promedio_original'] or Decimal('0')), f['apellido'], f['nombre']))
    elif orden_discusion == 'reprobadas_desc':
        filas.sort(key=lambda f: (-f['materias_reprobadas'], f['promedio_original'] or Decimal('0'), f['apellido'], f['nombre']))
    else:
        filas.sort(key=lambda f: (f['apellido'].lower(), f['nombre'].lower(), f['alumno'].id))
    return filas


def diagnosticar_preparacion_consejo(council):
    """Evalúa requisitos de preparación sin mutar base de datos."""
    cfg = council.configuracion_efectiva
    umbral = Decimal(str(cfg['umbral_aprobatorio']))
    decimales = int(cfg.get('decimales_calculo', 2))
    redondeo_nota = cfg.get('metodo_redondeo', 'ROUND_HALF_UP')
    redondeo_prom = cfg.get('redondeo_promedio', 'ROUND_HALF_UP')

    materias = _materias_elegibles_consejo(council, cfg)
    alumnos = _alumnos_seccion(council)

    inconsistencias_materias = []
    materias_incompletas = []
    notas_faltantes = []
    estudiantes_sin_evaluar = []
    filas_estudiantes = []

    aprobados_total = 0
    reprobados_total = 0
    sin_promedio_total = 0

    for materia in materias:
        inc = validar_configuracion(materia, council.lapso)
        if inc:
            inconsistencias_materias.append({
                'materia_id': materia.id,
                'materia_nombre': materia.nombre,
                'codigos': inc,
            })

    incompletas_por_materia = {m.id: 0 for m in materias}

    for alumno in alumnos:
        notas_alumno = []
        valores_promedio = []
        reprobadas = 0
        evaluadas_count = 0

        for materia in materias:
            res = calcular_calificacion(alumno, materia, council.lapso)
            valor_crudo = res['definitiva'] if res['definitiva'] is not None else res['valor_provisional']
            nota_val = cuantizar(valor_crudo, decimales, redondeo_nota) if valor_crudo is not None else None
            completo = res['estado'] in ('completo', 'cerrado')

            if not completo:
                incompletas_por_materia[materia.id] += 1
                notas_faltantes.append({
                    'alumno_id': alumno.id,
                    'alumno_nombre': f'{alumno.apellido}, {alumno.nombre}',
                    'materia_id': materia.id,
                    'materia_nombre': materia.nombre,
                    'estado': res['estado'],
                    'progreso': res['progreso'],
                })

            if nota_val is not None:
                evaluadas_count += 1
                if res['cuenta_para_promedio']:
                    valores_promedio.append(nota_val)
                if nota_val < umbral:
                    reprobadas += 1

            notas_alumno.append({
                'materia': materia,
                'resultado': res,
                'nota_original': nota_val,
                'nota_literal_original': res['definitiva_literal'] or res['valor_literal_provisional'],
            })

        if evaluadas_count == 0:
            estudiantes_sin_evaluar.append({
                'alumno_id': alumno.id,
                'alumno_nombre': f'{alumno.apellido}, {alumno.nombre}',
            })

        promedio = (
            cuantizar(sum(valores_promedio) / Decimal(len(valores_promedio)), decimales, redondeo_prom)
            if valores_promedio
            else None
        )
        if promedio is None:
            sin_promedio_total += 1
        elif reprobadas == 0 and promedio >= umbral:
            aprobados_total += 1
        else:
            reprobados_total += 1

        filas_estudiantes.append({
            'alumno': alumno,
            'apellido': alumno.apellido,
            'nombre': alumno.nombre,
            'promedio_original': promedio,
            'materias_reprobadas': reprobadas,
            'asistencia_porcentaje': _porcentaje_asistencia_lapso(alumno, council.lapso),
            'notas': notas_alumno,
        })

    for materia in materias:
        faltan = incompletas_por_materia[materia.id]
        if faltan > 0:
            materias_incompletas.append({
                'materia_id': materia.id,
                'materia_nombre': materia.nombre,
                'docente_id': materia.docente_id,
                'docente_nombre': materia.docente.nombre_completo if materia.docente else None,
                'alumnos_incompletos': faltan,
            })

    _ordenar_filas_estudiantes(filas_estudiantes, cfg.get('orden_discusion', 'apellido'))

    bloqueos = []
    if not materias:
        bloqueos.append('sin_materias_elegibles')
    if not alumnos:
        bloqueos.append('sin_estudiantes_en_seccion')
    if inconsistencias_materias:
        bloqueos.append('inconsistencias_configuracion_notas')
    if notas_faltantes:
        bloqueos.append('notas_faltantes')

    listo_para_iniciar = len(bloqueos) == 0
    puede_override = (
        bool(cfg.get('permitir_inicio_incompleto', True))
        and bool(materias)
        and bool(alumnos)
        and not inconsistencias_materias
    )

    return {
        'council_id': council.id,
        'estado': council.estado,
        'version': council.version,
        'listo_para_iniciar': listo_para_iniciar,
        'puede_override': puede_override,
        'bloqueos': bloqueos,
        'resumen': {
            'total_estudiantes': len(alumnos),
            'total_materias': len(materias),
            'aprobados': aprobados_total,
            'reprobados': reprobados_total,
            'sin_promedio': sin_promedio_total,
            'notas_faltantes': len(notas_faltantes),
            'materias_incompletas': len(materias_incompletas),
            'inconsistencias': len(inconsistencias_materias),
            'estudiantes_sin_evaluar': len(estudiantes_sin_evaluar),
        },
        'inconsistencias_materias': inconsistencias_materias,
        'materias_incompletas': materias_incompletas,
        'notas_faltantes': notas_faltantes,
        'estudiantes_sin_evaluar': estudiantes_sin_evaluar,
        'materias': [
            {
                'id': m.id,
                'nombre': m.nombre,
                'codigo': m.codigo,
                'tipo_evaluacion': m.tipo_evaluacion,
                'docente_id': m.docente_id,
                'docente_nombre': m.docente.nombre_completo if m.docente else None,
            }
            for m in materias
        ],
        'estudiantes_preview': [
            {
                'alumno_id': f['alumno'].id,
                'alumno_nombre': f"{f['apellido']}, {f['nombre']}",
                'promedio_original': str(f['promedio_original']) if f['promedio_original'] is not None else None,
                'materias_reprobadas': f['materias_reprobadas'],
                'asistencia_porcentaje': str(f['asistencia_porcentaje']) if f['asistencia_porcentaje'] is not None else None,
            }
            for f in filas_estudiantes
        ],
        '_filas_internas': filas_estudiantes,
        '_materias_internas': materias,
    }


@transaction.atomic
def preparar_consejo(council, *, usuario, override=False, justificacion='', ip_address=None):
    """Genera snapshot consistente de estudiantes/notas y pasa el consejo a ``preparado``."""
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    if council.estado not in ('borrador', 'preparado'):
        validar_transicion_consejo(council.estado, 'preparado')

    diagnostico = diagnosticar_preparacion_consejo(council)
    justificacion_limpia = str(justificacion or '').strip()

    if not diagnostico['listo_para_iniciar']:
        if not override:
            raise ConsejoError(
                'No se puede preparar el consejo: existen requisitos incompletos o inconsistencias.',
                codigo='REQUISITOS_INCOMPLETOS',
                http_status=status.HTTP_409_CONFLICT,
                detalles={
                    'bloqueos': diagnostico['bloqueos'],
                    'resumen': diagnostico['resumen'],
                    'puede_override': diagnostico['puede_override'],
                },
            )
        if not diagnostico['puede_override']:
            raise ConsejoError(
                'La configuración institucional no autoriza preparar un consejo con requisitos incompletos.',
                codigo='OVERRIDE_NO_PERMITIDO',
                http_status=status.HTTP_409_CONFLICT,
                detalles={'bloqueos': diagnostico['bloqueos']},
            )
        if not justificacion_limpia:
            raise ConsejoError(
                'Debe indicar una justificación auditable para preparar con notas incompletas.',
                codigo='JUSTIFICACION_REQUERIDA',
                http_status=status.HTTP_400_BAD_REQUEST,
            )

    # Reconstruir snapshot consistente (solo permitido en borrador/preparado, antes de iniciar sesión)
    council.students.all().delete()

    filas = diagnostico['_filas_internas']
    materias = diagnostico['_materias_internas']

    # Asegurar participación de docentes titulares de las materias de la sección
    for materia in materias:
        if materia.docente_id:
            part, _ = CouncilParticipant.objects.get_or_create(
                council=council,
                usuario_id=materia.docente_id,
                defaults={'rol_consejo': 'docente', 'presente': False, 'invitado_por': usuario},
            )
            part.materias_autorizadas.add(materia)

    for idx, fila in enumerate(filas, start=1):
        cs = CouncilStudent.objects.create(
            council=council,
            alumno=fila['alumno'],
            orden=idx,
            estado='pendiente',
            promedio_original=fila['promedio_original'],
            promedio_ajustado=fila['promedio_original'],
            materias_reprobadas_original=fila['materias_reprobadas'],
            materias_reprobadas_ajustado=fila['materias_reprobadas'],
            asistencia_porcentaje=fila['asistencia_porcentaje'],
            actualizado_por=usuario,
        )
        for nota_info in fila['notas']:
            res = nota_info['resultado']
            GradeSnapshot.objects.create(
                council_student=cs,
                materia=nota_info['materia'],
                fuente=res['fuente'] or 'sin_configuracion',
                tipo_evaluacion=res['tipo'],
                cuenta_para_promedio=res['cuenta_para_promedio'],
                estado_origen=res['estado'],
                nota_original=nota_info['nota_original'],
                nota_literal_original=nota_info['nota_literal_original'],
                progreso=res['progreso'],
                inconsistencias=res['inconsistencias'],
                desglose_origen=_serializar_desglose(res['desglose']),
            )

    estado_anterior = council.estado
    council.estado = 'preparado'
    council.notas_faltantes_override = bool(override and not diagnostico['listo_para_iniciar'])
    council.justificacion_override = justificacion_limpia if council.notas_faltantes_override else ''
    council.version += 1
    council.save(update_fields=[
        'estado', 'notas_faltantes_override', 'justificacion_override', 'version', 'actualizado_en',
    ])

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='consejo_preparado',
        entidad='EvaluationCouncil',
        entidad_id=council.id,
        datos_anteriores={'estado': estado_anterior},
        datos_nuevos={
            'estado': council.estado,
            'override': council.notas_faltantes_override,
            'justificacion_override': council.justificacion_override,
            'resumen': diagnostico['resumen'],
        },
        ip_address=ip_address,
    )

    diagnostico_publico = {k: v for k, v in diagnostico.items() if not k.startswith('_')}
    diagnostico_publico['estado'] = council.estado
    diagnostico_publico['version'] = council.version
    return council, diagnostico_publico


def _serializar_desglose(valor):
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, dict):
        return {k: _serializar_desglose(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_serializar_desglose(v) for v in valor]
    return valor
