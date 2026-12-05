"""Servicios de dominio para Boletines de Media General (Fase 2+).

Consume ``calificaciones.py`` como fuente canónica de notas y aplica las
excepciones ``N/E`` (No Evaluado) sin transformarlas jamás en cero.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q

from multisede.models import Sede

from . import calificaciones
from .models import (
    ExcepcionNoEvaluado,
    Materia,
    ObservacionBoletin,
    OrdenMateriaBoletin,
)


def obtener_materias_activas_grado(periodo, grado):
    """Lista materias activas del grado combinando FK ``grado`` y ``grado_seccion`` legacy."""
    es_multisede = Sede.objects.filter(activa=True).count() > 1
    q_fk = Q(grado=grado)
    q_sede_legacy = (
        Q(sede_id=periodo.sede_id)
        if es_multisede
        else (Q(sede_id=periodo.sede_id) | Q(sede__isnull=True))
    )
    q_legacy = (
        Q(grado__isnull=True)
        & Q(grado_seccion__iexact=grado.nombre)
        & (Q(periodo=periodo) | Q(periodo__isnull=True))
        & q_sede_legacy
    )
    return (
        Materia.objects.filter(activa=True)
        .filter(q_fk | q_legacy)
        .select_related('docente')
        .order_by('nombre', 'id')
    )


def obtener_materias_visibles_boletin(periodo, grado):
    """Retorna las materias activas visibles para el boletín respetando ``OrdenMateriaBoletin``."""
    materias = list(obtener_materias_activas_grado(periodo, grado))
    ordenes_map = {
        om.materia_id: om
        for om in OrdenMateriaBoletin.objects.filter(periodo=periodo, grado=grado)
    }

    configuradas = []
    no_configuradas = []
    for mat in materias:
        om = ordenes_map.get(mat.id)
        if om is not None:
            if not om.visible:
                continue
            configuradas.append((om.orden, mat))
        else:
            no_configuradas.append(mat)

    configuradas.sort(key=lambda par: (par[0], par[1].nombre.lower(), par[1].id))
    no_configuradas.sort(key=lambda mat: (mat.nombre.lower(), mat.id))
    return [mat for _, mat in configuradas] + no_configuradas


def obtener_alumnos_seccion(periodo, grado):
    """Retorna ``Alumno`` activos de la sección/sede ordenados por apellido y nombre.

    Prioriza ``Inscripcion`` del período; si no existen inscripciones registradas
    para la sección, aplica fallback a ``grado_seccion__iexact=grado.nombre``
    compatibilizando instalaciones single-sede y multi-sede.
    """
    from secretaria.models import Alumno, Inscripcion

    es_multisede = Sede.objects.filter(activa=True).count() > 1
    q_sede = (
        Q(sede_id=periodo.sede_id)
        if es_multisede
        else (Q(sede_id=periodo.sede_id) | Q(sede__isnull=True))
    )

    insc_ids = list(
        Inscripcion.objects.filter(
            Q(periodo=periodo, grado=grado)
            | (
                Q(grado__isnull=True)
                & (Q(periodo=periodo) | Q(periodo__isnull=True, periodo_escolar=periodo.nombre))
                & Q(grado_seccion__iexact=grado.nombre)
                & q_sede
            )
        )
        .values_list('alumno_id', flat=True)
        .distinct()
    )

    if insc_ids:
        return (
            Alumno.objects.filter(activo=True, id__in=insc_ids)
            .filter(q_sede)
            .order_by('apellido', 'nombre', 'id')
        )

    return (
        Alumno.objects.filter(activo=True, grado_seccion__iexact=grado.nombre)
        .filter(q_sede)
        .order_by('apellido', 'nombre', 'id')
    )


def tiene_excepcion_ne(excepciones_activas, materia_id, alumno_id) -> bool:
    """True si existe una excepción N/E activa para ``(materia_id, alumno_id)`` o ``(materia_id, None)``."""
    for exc in excepciones_activas:
        if isinstance(exc, dict):
            if not exc.get('activa', True):
                continue
            exc_mat = exc.get('materia_id')
            exc_alu = exc.get('alumno_id')
        else:
            if not getattr(exc, 'activa', True):
                continue
            exc_mat = getattr(exc, 'materia_id', None)
            exc_alu = getattr(exc, 'alumno_id', None)

        if exc_mat == materia_id and (exc_alu is None or exc_alu == alumno_id):
            return True
    return False


def calcular_promedio_con_ne(resultados_materias):
    """Calcula el promedio a 2 decimales (``ROUND_HALF_UP``) excluyendo ``N/E``.

    Excluye estrictamente materias con ``es_no_evaluado=True``,
    ``cuenta_para_promedio=False``, literales o sin valor numérico.
    Nunca transforma ``N/E`` en ``0``.
    """
    valores = []
    for item in resultados_materias:
        if item.get('es_no_evaluado'):
            continue
        if item.get('cuenta_para_promedio', True) is False:
            continue
        if item.get('tipo') == 'literal':
            continue

        valor = item.get('definitiva')
        if valor is None:
            valor = item.get('valor_provisional')
        if valor is None:
            valor = item.get('valor')
        if valor is None:
            continue

        valores.append(Decimal(str(valor)))

    if not valores:
        return None

    promedio = sum(valores) / Decimal(len(valores))
    return promedio.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _resultado_calificacion_completo(resultado):
    if resultado.get('estado') not in ('completo', 'cerrado'):
        return False
    if resultado.get('inconsistencias'):
        return False
    if resultado.get('tipo') == 'literal':
        return (
            resultado.get('definitiva_literal') is not None
            or resultado.get('valor_literal_provisional') is not None
        )
    return (
        resultado.get('definitiva') is not None
        or resultado.get('valor_provisional') is not None
    )


def evaluar_completitud_seccion(periodo, grado, lapso) -> dict:
    """Evalúa completitud de notas (con excepciones N/E) y observaciones para la sección."""
    alumnos = list(obtener_alumnos_seccion(periodo, grado))
    materias = obtener_materias_visibles_boletin(periodo, grado)
    excepciones_activas = list(
        ExcepcionNoEvaluado.objects.filter(
            periodo=periodo,
            grado=grado,
            lapso=lapso,
            activa=True,
        ).only('id', 'materia_id', 'alumno_id', 'activa')
    )

    total_estudiantes = len(alumnos)
    total_esperadas = total_estudiantes * len(materias)
    completas = 0
    con_excepcion_ne = 0
    notas_faltantes = []

    for alumno in alumnos:
        alumno_nombre = f'{alumno.apellido}, {alumno.nombre}'
        for materia in materias:
            if tiene_excepcion_ne(excepciones_activas, materia.id, alumno.id):
                con_excepcion_ne += 1
                continue

            resultado = calificaciones.calcular_calificacion(alumno, materia, lapso)
            if _resultado_calificacion_completo(resultado):
                completas += 1
            else:
                notas_faltantes.append({
                    'alumno_id': alumno.id,
                    'alumno_nombre': alumno_nombre,
                    'materia_id': materia.id,
                    'materia_nombre': materia.nombre,
                    'estado': resultado['estado'],
                    'inconsistencias': list(resultado['inconsistencias']),
                })

    porcentaje_notas = (
        round((completas + con_excepcion_ne) / total_esperadas * 100, 2)
        if total_esperadas
        else (100.0 if total_estudiantes > 0 else 0.0)
    )

    observaciones_map = {
        obs.alumno_id: obs
        for obs in ObservacionBoletin.objects.filter(
            periodo=periodo,
            grado=grado,
            lapso=lapso,
            alumno_id__in=[a.id for a in alumnos],
        ).only('id', 'alumno_id', 'estado', 'texto')
    }

    obs_listas = 0
    obs_borrador = 0
    obs_faltantes = []

    for alumno in alumnos:
        obs = observaciones_map.get(alumno.id)
        if obs is not None and obs.estado == 'listo':
            obs_listas += 1
        else:
            if obs is not None and obs.estado == 'borrador':
                obs_borrador += 1
            obs_faltantes.append({
                'alumno_id': alumno.id,
                'alumno_nombre': f'{alumno.apellido}, {alumno.nombre}',
                'estado': obs.estado if obs is not None else 'sin_observacion',
            })

    porcentaje_obs = (
        round(obs_listas / total_estudiantes * 100, 2)
        if total_estudiantes
        else 0.0
    )

    listo_para_boletin = (
        len(notas_faltantes) == 0
        and len(obs_faltantes) == 0
        and total_estudiantes > 0
    )

    return {
        'periodo_id': periodo.id,
        'grado_id': grado.id,
        'grado_nombre': grado.nombre,
        'lapso_id': lapso.id,
        'lapso_nombre': lapso.nombre,
        'total_estudiantes': total_estudiantes,
        'total_materias_visibles': len(materias),
        'excepciones_ne_activas': len(excepciones_activas),
        'listo_para_boletin': listo_para_boletin,
        'notas': {
            'total_esperadas': total_esperadas,
            'completas': completas,
            'con_excepcion_ne': con_excepcion_ne,
            'faltantes_count': len(notas_faltantes),
            'porcentaje_completo': porcentaje_notas,
            'faltantes': notas_faltantes,
        },
        'observaciones': {
            'total_estudiantes': total_estudiantes,
            'listas': obs_listas,
            'en_borrador': obs_borrador,
            'faltantes_count': len(obs_faltantes),
            'porcentaje_listo': porcentaje_obs,
            'faltantes': obs_faltantes,
        },
    }
