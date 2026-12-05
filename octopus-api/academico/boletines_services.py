"""Servicios de dominio para Boletines de Media General (Fase 2+).

Consume ``calificaciones.py`` como fuente canónica de notas y aplica las
excepciones ``N/E`` (No Evaluado) sin transformarlas jamás en cero.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q
from django.utils import timezone

from multisede.models import Sede
from secretaria.models import ConfiguracionSistema

from . import calificaciones
from .boletines_serializers import serializar_configuracion_boletin
from .models import (
    Asistencia,
    AuditoriaLoteBoletin,
    ConfiguracionBoletin,
    ExcepcionNoEvaluado,
    Lapso,
    LoteBoletin,
    LoteBoletinEstudiante,
    Materia,
    ObservacionBoletin,
    OrdenMateriaBoletin,
    VersionLoteBoletin,
)


ESTADOS_LOTE_EDITABLES = frozenset({'borrador', 'incompleto', 'listo', 'reabierto'})


def redondear_entero_half_up(valor: Decimal) -> int:
    """Redondea ``valor`` al entero más cercano usando ``ROUND_HALF_UP``."""
    return int(Decimal(str(valor)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def calcular_posiciones_competitivas(
    promedios: dict[int, Decimal | None],
) -> dict[int, int | None]:
    """Asigna posición competitiva (``1, 1, 3``) ordenando promedios descendentemente.

    Los estudiantes con promedio ``None`` conservan posición ``None``.
    """
    resultado: dict[int, int | None] = {alumno_id: None for alumno_id in promedios}
    validos = [
        (alumno_id, Decimal(str(prom)))
        for alumno_id, prom in promedios.items()
        if prom is not None
    ]
    validos.sort(key=lambda par: (-par[1], par[0]))

    posicion_actual = 0
    ultimo_valor = None
    for indice, (alumno_id, valor) in enumerate(validos, start=1):
        if ultimo_valor is None or valor != ultimo_valor:
            posicion_actual = indice
            ultimo_valor = valor
        resultado[alumno_id] = posicion_actual

    return resultado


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


def _construir_indice_excepciones_ne(excepciones_activas) -> set[tuple]:
    """Construye índice ``set`` de ``(materia_id, alumno_id)`` para lookup O(1)."""
    indice: set[tuple] = set()
    for exc in excepciones_activas:
        if isinstance(exc, dict):
            if not exc.get('activa', True):
                continue
            indice.add((exc.get('materia_id'), exc.get('alumno_id')))
        else:
            if not getattr(exc, 'activa', True):
                continue
            indice.add((getattr(exc, 'materia_id', None), getattr(exc, 'alumno_id', None)))
    return indice


def _tiene_excepcion_en_indice(indice_ne: set[tuple], materia_id, alumno_id) -> bool:
    return (materia_id, alumno_id) in indice_ne or (materia_id, None) in indice_ne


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


def evaluar_completitud_seccion(
    periodo,
    grado,
    lapso,
    *,
    alumnos_override=None,
    devolver_cache: bool = False,
):
    """Evalúa completitud de notas (con excepciones N/E) y observaciones para la sección.

    Cuando ``devolver_cache=True`` retorna ``(checklist, cache_resultados)`` donde
    ``cache_resultados[(alumno_id, materia_id)]`` guarda el resultado canónico ya
    calculado para el lapso actual, evitando recálculos redundantes.
    """
    alumnos = (
        list(alumnos_override)
        if alumnos_override is not None
        else list(obtener_alumnos_seccion(periodo, grado))
    )
    materias = obtener_materias_visibles_boletin(periodo, grado)
    excepciones_activas = list(
        ExcepcionNoEvaluado.objects.filter(
            periodo=periodo,
            grado=grado,
            lapso=lapso,
            activa=True,
        ).only('id', 'materia_id', 'alumno_id', 'activa')
    )
    indice_ne = _construir_indice_excepciones_ne(excepciones_activas)

    total_estudiantes = len(alumnos)
    total_esperadas = total_estudiantes * len(materias)
    completas = 0
    con_excepcion_ne = 0
    notas_faltantes = []
    cache_resultados: dict[tuple[int, int], dict] = {}

    for alumno in alumnos:
        alumno_nombre = f'{alumno.apellido}, {alumno.nombre}'
        for materia in materias:
            if _tiene_excepcion_en_indice(indice_ne, materia.id, alumno.id):
                con_excepcion_ne += 1
                continue

            resultado = calificaciones.calcular_calificacion(alumno, materia, lapso)
            if devolver_cache:
                cache_resultados[(alumno.id, materia.id)] = resultado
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
        else (100.0 if (total_estudiantes > 0 and len(materias) > 0) else 0.0)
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
        and len(materias) > 0
    )

    checklist = {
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
    if devolver_cache:
        return checklist, cache_resultados
    return checklist


def sincronizar_estudiantes_lote(lote: LoteBoletin) -> None:
    """Sincroniza la matrícula de un lote editable con los alumnos activos de la sección.

    - No modifica lotes aprobados o publicados (preserva inmutabilidad).
    - Agrega nuevos alumnos activos de la sección con ``incluido=True``.
    - Excluye automáticamente filas ``incluido=True`` cuyo ``alumno.activo`` pasó a ``False``.
    """
    if lote.estado not in ESTADOS_LOTE_EDITABLES:
        return

    alumnos_activos = list(obtener_alumnos_seccion(lote.periodo, lote.grado))
    existentes = list(
        LoteBoletinEstudiante.objects.filter(lote=lote).select_related('alumno')
    )
    existentes_ids = {est.alumno_id for est in existentes}

    nuevos = [
        LoteBoletinEstudiante(lote=lote, alumno=alumno, incluido=True)
        for alumno in alumnos_activos
        if alumno.id not in existentes_ids
    ]
    if nuevos:
        LoteBoletinEstudiante.objects.bulk_create(nuevos, ignore_conflicts=True)

    ahora = timezone.now()
    for est in existentes:
        if est.incluido and not est.alumno.activo:
            est.incluido = False
            if not (est.motivo_exclusion or '').strip():
                est.motivo_exclusion = 'Estudiante retirado del plantel.'
            if est.excluido_en is None:
                est.excluido_en = ahora
            est.save(update_fields=['incluido', 'motivo_exclusion', 'excluido_en'])


def _obtener_alumnos_incluidos_lote(lote: LoteBoletin):
    qs = lote.estudiantes.filter(incluido=True).select_related('alumno')
    if lote.estado in ESTADOS_LOTE_EDITABLES:
        qs = qs.filter(alumno__activo=True)
    return [
        est.alumno
        for est in qs.order_by('alumno__apellido', 'alumno__nombre', 'id')
    ]


def recalcular_estado_lote(lote: LoteBoletin, *, devolver_cache: bool = False):
    """Recalcula el checklist de los estudiantes incluidos y actualiza el estado editable del lote."""
    if lote.estado in ESTADOS_LOTE_EDITABLES:
        sincronizar_estudiantes_lote(lote)

    alumnos_incluidos = _obtener_alumnos_incluidos_lote(lote)
    if devolver_cache:
        checklist, cache_resultados = evaluar_completitud_seccion(
            lote.periodo,
            lote.grado,
            lote.lapso,
            alumnos_override=alumnos_incluidos,
            devolver_cache=True,
        )
    else:
        checklist = evaluar_completitud_seccion(
            lote.periodo,
            lote.grado,
            lote.lapso,
            alumnos_override=alumnos_incluidos,
        )
        cache_resultados = None

    if lote.estado in ('borrador', 'incompleto', 'listo'):
        nuevo_estado = (
            'listo'
            if (checklist['listo_para_boletin'] and len(alumnos_incluidos) >= 1)
            else 'incompleto'
        )
        if lote.estado != nuevo_estado:
            lote.estado = nuevo_estado
            lote.save(update_fields=['estado', 'actualizado_en'])

    if devolver_cache:
        return checklist, cache_resultados
    return checklist


def _resolver_datos_colegio(lote: LoteBoletin) -> dict:
    sede = lote.sede if lote.sede_id else None
    config_sistema = None
    if sede is not None and sede.configuracion_id:
        config_sistema = sede.configuracion
    if config_sistema is None:
        config_sistema = ConfiguracionSistema.objects.first()

    if config_sistema is not None:
        return {
            'nombre_colegio': config_sistema.nombre_colegio or (sede.nombre if sede else ''),
            'rif': config_sistema.rif or (sede.rif if sede else ''),
            'direccion': config_sistema.direccion_colegio or (sede.direccion if sede else ''),
            'telefono': config_sistema.telefono_colegio or (sede.telefono if sede else ''),
            'correo': config_sistema.correo_colegio or (sede.correo if sede else ''),
            'municipio': config_sistema.municipio or (sede.municipio if sede else ''),
            'estado': config_sistema.estado_colegio or (sede.estado if sede else ''),
            'periodo_escolar': lote.periodo.nombre,
            'sede_nombre': sede.nombre if sede else '',
        }

    return {
        'nombre_colegio': sede.nombre if sede else '',
        'rif': sede.rif if sede else '',
        'direccion': sede.direccion if sede else '',
        'telefono': sede.telefono if sede else '',
        'correo': sede.correo if sede else '',
        'municipio': sede.municipio if sede else '',
        'estado': sede.estado if sede else '',
        'periodo_escolar': lote.periodo.nombre,
        'sede_nombre': sede.nombre if sede else '',
    }


def _resolver_lapsos_periodo(lote: LoteBoletin):
    lapsos_db = list(
        Lapso.objects.filter(periodo=lote.periodo).order_by('fecha_inicio', 'id')
    )
    if not lapsos_db:
        lapsos_db = list(
            Lapso.objects.filter(
                periodo__isnull=True, periodo_escolar=lote.periodo.nombre
            ).order_by('fecha_inicio', 'id')
        )

    if not any(lap.id == lote.lapso_id for lap in lapsos_db):
        lapsos_db.append(lote.lapso)
        lapsos_db.sort(key=lambda lap: (lap.fecha_inicio, lap.id))

    nombres_por_defecto = {1: '1er Lapso', 2: '2do Lapso', 3: '3er Lapso'}
    lapso_numero = next(
        (idx for idx, lap in enumerate(lapsos_db, start=1) if lap.id == lote.lapso_id),
        1,
    )

    total_slots = max(3, len(lapsos_db))
    slots = []
    for numero in range(1, total_slots + 1):
        lap_obj = lapsos_db[numero - 1] if numero <= len(lapsos_db) else None
        nombre = (
            lap_obj.nombre
            if lap_obj is not None
            else nombres_por_defecto.get(numero, f'{numero}to Lapso')
        )
        slots.append({
            'numero': numero,
            'id': lap_obj.id if lap_obj is not None else None,
            'nombre': nombre,
            'etiqueta_corta': f'L{numero}',
            'futuro': numero > lapso_numero,
            'es_actual': numero == lapso_numero,
            'obj': lap_obj,
        })
    return lapso_numero, slots


def _obtener_ajustes_consejo_lapso(lote: LoteBoletin, lapso_obj, alumno_ids):
    if not alumno_ids or lapso_obj is None:
        return {}
    try:
        from consejo_evaluacion.models import EvaluationCouncil, GradeAdjustment
    except ImportError:
        return {}

    consejo_cerrado = (
        EvaluationCouncil.objects.filter(
            estado='cerrado',
            sede_id=lote.sede_id,
            periodo=lote.periodo,
            lapso=lapso_obj,
        )
        .filter(Q(grado=lote.grado) | Q(grado__nombre__iexact=lote.grado.nombre))
        .order_by('-cerrado_en', '-id')
        .first()
    )
    if consejo_cerrado is None:
        return {}

    return {
        (aj.council_student.alumno_id, aj.snapshot.materia_id): aj
        for aj in GradeAdjustment.objects.filter(
            council_student__council=consejo_cerrado,
            council_student__alumno_id__in=alumno_ids,
            publicado=True,
        ).select_related('snapshot', 'council_student')
    }


def _resumen_asistencia_alumnos(alumno_ids, lapso):
    resumen = {
        aid: {
            'inasistencias': 0,
            'retardos': 0,
            'dias_presentes': 0,
            'total_dias': 0,
        }
        for aid in alumno_ids
    }
    if not alumno_ids:
        return resumen

    registros = Asistencia.objects.filter(
        alumno_id__in=alumno_ids,
        fecha__gte=lapso.fecha_inicio,
        fecha__lte=lapso.fecha_fin,
    ).only('alumno_id', 'estado', 'presente')

    for reg in registros:
        data = resumen[reg.alumno_id]
        data['total_dias'] += 1
        if reg.estado == 'R':
            data['retardos'] += 1
            if reg.presente:
                data['dias_presentes'] += 1
        elif reg.estado in ('A', 'J') or (reg.estado is None and not reg.presente):
            data['inasistencias'] += 1
        else:
            data['dias_presentes'] += 1

    return resumen


def construir_datos_pdf_lote(
    lote: LoteBoletin,
    *,
    checklist_override: dict | None = None,
    cache_lapso_actual: dict | None = None,
) -> dict:
    """Construye el payload canónico completo para vista previa y generación de PDF del lote."""
    config_boletin = (
        ConfiguracionBoletin.objects.select_related('actualizado_por')
        .filter(sede_id=lote.sede_id, nivel=lote.nivel)
        .first()
    )
    if config_boletin is None and lote.sede_id is not None:
        config_boletin = (
            ConfiguracionBoletin.objects.select_related('actualizado_por')
            .filter(sede__isnull=True, nivel=lote.nivel)
            .first()
        )
    configuracion = serializar_configuracion_boletin(
        config_boletin, sede_id=lote.sede_id, nivel=lote.nivel
    )
    colegio = _resolver_datos_colegio(lote)
    lapso_numero, lapsos_slots = _resolver_lapsos_periodo(lote)
    materias = obtener_materias_visibles_boletin(lote.periodo, lote.grado)

    alumnos_incluidos = _obtener_alumnos_incluidos_lote(lote)
    alumno_ids = [a.id for a in alumnos_incluidos]
    if checklist_override is not None:
        checklist = checklist_override
    else:
        checklist, cache_generada = evaluar_completitud_seccion(
            lote.periodo,
            lote.grado,
            lote.lapso,
            alumnos_override=alumnos_incluidos,
            devolver_cache=True,
        )
        if cache_lapso_actual is None:
            cache_lapso_actual = cache_generada

    excepciones_por_lapso: dict[int, set[tuple]] = {}
    ajustes_por_lapso = {}
    for slot in lapsos_slots:
        if slot['futuro'] or slot['obj'] is None:
            continue
        lap_obj = slot['obj']
        excepciones_por_lapso[lap_obj.id] = _construir_indice_excepciones_ne(
            ExcepcionNoEvaluado.objects.filter(
                periodo=lote.periodo,
                grado=lote.grado,
                lapso=lap_obj,
                activa=True,
            ).only('id', 'materia_id', 'alumno_id', 'activa')
        )
        ajustes_por_lapso[lap_obj.id] = _obtener_ajustes_consejo_lapso(
            lote, lap_obj, alumno_ids
        )

    observaciones_map = {
        obs.alumno_id: obs.texto
        for obs in ObservacionBoletin.objects.filter(
            periodo=lote.periodo,
            grado=lote.grado,
            lapso=lote.lapso,
            alumno_id__in=alumno_ids,
        ).only('alumno_id', 'texto')
    }
    asistencia_map = _resumen_asistencia_alumnos(alumno_ids, lote.lapso)

    estudiantes_payload = []
    promedios_dec_map: dict[int, Decimal | None] = {}

    for alumno in alumnos_incluidos:
        materias_rows = []
        definitivas_para_promedio = []

        for materia in materias:
            celdas = {}
            valores_num_cursados = []
            letras_cursadas = []
            cursados_count = 0
            ne_count = 0

            for slot in lapsos_slots:
                numero = slot['numero']
                if slot['futuro'] or slot['obj'] is None:
                    celdas[numero] = ''
                    continue

                cursados_count += 1
                lap_obj = slot['obj']
                indice_ne = excepciones_por_lapso.get(lap_obj.id, set())
                if _tiene_excepcion_en_indice(indice_ne, materia.id, alumno.id):
                    celdas[numero] = 'N/E'
                    ne_count += 1
                    continue

                canonico = None
                if cache_lapso_actual is not None and lap_obj.id == lote.lapso_id:
                    canonico = cache_lapso_actual.get((alumno.id, materia.id))
                if canonico is None:
                    canonico = calificaciones.calcular_calificacion(alumno, materia, lap_obj)
                ajuste = ajustes_por_lapso.get(lap_obj.id, {}).get((alumno.id, materia.id))

                if materia.tipo_evaluacion == 'literal':
                    val_letra = (
                        canonico['definitiva_literal']
                        if canonico['definitiva_literal'] is not None
                        else canonico['valor_literal_provisional']
                    )
                    if val_letra is not None:
                        celdas[numero] = val_letra
                        letras_cursadas.append(val_letra)
                    else:
                        celdas[numero] = ''
                else:
                    if ajuste is not None:
                        val_num = ajuste.nota_ajustada
                    elif canonico['definitiva'] is not None:
                        val_num = canonico['definitiva']
                    else:
                        val_num = canonico['valor_provisional']

                    if val_num is not None:
                        entero = redondear_entero_half_up(Decimal(str(val_num)))
                        celdas[numero] = str(entero)
                        valores_num_cursados.append(Decimal(entero))
                    else:
                        celdas[numero] = ''

            es_no_evaluado = False
            definitiva_str = ''
            definitiva_num = None
            aprobado = None

            if materia.tipo_evaluacion == 'literal':
                if letras_cursadas:
                    definitiva_str = letras_cursadas[-1]
                    aprobado = definitiva_str in ('A', 'B')
                elif cursados_count > 0 and ne_count == cursados_count:
                    definitiva_str = 'N/E'
                    es_no_evaluado = True
            else:
                if valores_num_cursados:
                    prom_mat = sum(valores_num_cursados) / Decimal(len(valores_num_cursados))
                    def_entero = redondear_entero_half_up(prom_mat)
                    definitiva_str = str(def_entero)
                    definitiva_num = Decimal(def_entero)
                    aprobado = definitiva_num >= calificaciones.UMBRAL_APROBATORIO
                elif cursados_count > 0 and ne_count == cursados_count:
                    definitiva_str = 'N/E'
                    es_no_evaluado = True

            if (
                materia.cuenta_para_promedio
                and materia.tipo_evaluacion == 'numerica'
                and not es_no_evaluado
                and definitiva_num is not None
            ):
                definitivas_para_promedio.append(definitiva_num)

            materias_rows.append({
                'materia_id': materia.id,
                'codigo': materia.codigo,
                'nombre': materia.nombre,
                'tipo_evaluacion': materia.tipo_evaluacion,
                'cuenta_para_promedio': materia.cuenta_para_promedio,
                'lapso_1': celdas.get(1, ''),
                'lapso_2': celdas.get(2, ''),
                'lapso_3': celdas.get(3, ''),
                'definitiva': definitiva_str,
                'es_no_evaluado': es_no_evaluado,
                'aprobado': aprobado,
            })

        if definitivas_para_promedio:
            prom_est = (
                sum(definitivas_para_promedio) / Decimal(len(definitivas_para_promedio))
            ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            prom_est_str = f'{prom_est:.2f}'
        else:
            prom_est = None
            prom_est_str = None

        promedios_dec_map[alumno.id] = prom_est

        estudiantes_payload.append({
            'alumno_id': alumno.id,
            'nombre': alumno.nombre,
            'apellido': alumno.apellido,
            'nombre_completo': f'{alumno.apellido}, {alumno.nombre}',
            'cedula_escolar': alumno.cedula_escolar or '',
            'materias': materias_rows,
            'promedio_estudiante': prom_est_str,
            'posicion': None,
            'asistencia': asistencia_map[alumno.id],
            'observacion': observaciones_map.get(alumno.id, ''),
        })

    posiciones = calcular_posiciones_competitivas(promedios_dec_map)
    for est in estudiantes_payload:
        est['posicion'] = posiciones.get(est['alumno_id'])

    promedios_validos = [p for p in promedios_dec_map.values() if p is not None]
    if promedios_validos:
        prom_sec = (
            sum(promedios_validos) / Decimal(len(promedios_validos))
        ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        promedio_seccion_str = f'{prom_sec:.2f}'
    else:
        promedio_seccion_str = None

    lapsos_payload = [
        {
            'numero': slot['numero'],
            'id': slot['id'],
            'nombre': slot['nombre'],
            'etiqueta_corta': slot['etiqueta_corta'],
            'futuro': slot['futuro'],
            'es_actual': slot['es_actual'],
        }
        for slot in lapsos_slots
    ]

    return {
        'lote': {
            'id': lote.id,
            'sede_id': lote.sede_id,
            'periodo_id': lote.periodo_id,
            'periodo_nombre': lote.periodo.nombre,
            'grado_id': lote.grado_id,
            'grado_nombre': lote.grado.nombre,
            'lapso_id': lote.lapso_id,
            'lapso_nombre': lote.lapso.nombre,
            'lapso_numero': lapso_numero,
            'nivel': lote.nivel,
            'estado': lote.estado,
            'version_actual': lote.version_actual,
        },
        'colegio': colegio,
        'configuracion': configuracion,
        'lapsos': lapsos_payload,
        'resumen_seccion': {
            'total_incluidos': len(estudiantes_payload),
            'total_excluidos': lote.estudiantes.filter(incluido=False).count(),
            'promedio_seccion': promedio_seccion_str,
        },
        'checklist': checklist,
        'estudiantes': estudiantes_payload,
    }


def registrar_auditoria_lote(
    lote: LoteBoletin,
    accion: str,
    usuario,
    *,
    version: VersionLoteBoletin | None = None,
    motivo: str = '',
    detalle: dict | None = None,
) -> AuditoriaLoteBoletin:
    """Registra un evento inmutable en ``AuditoriaLoteBoletin``."""
    return AuditoriaLoteBoletin.objects.create(
        lote=lote,
        version=version,
        accion=accion,
        usuario=usuario,
        motivo=motivo or '',
        detalle=detalle or {},
    )
