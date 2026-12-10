"""Servicio canónico de calificaciones.

Ningún consumidor debe decidir por su cuenta si gana ``Nota`` o un plan.
Este módulo resuelve la autoridad persistida y expone un contrato uniforme,
manteniendo los valores parciales separados de una definitiva cerrada.
"""

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q

from .models import (
    ConfiguracionCalificacion,
    Nota,
    NotaItemEvaluacion,
    PlanEvaluacion,
)


ESCALA_MAXIMA = Decimal('20')
UMBRAL_APROBATORIO = Decimal('10')
ORDEN_LITERAL = {'A': 0, 'B': 1, 'C': 2}


def _decimal(valor):
    if valor is None:
        return None
    return Decimal(str(valor)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _moda_conservadora(valores):
    if not valores:
        return None
    conteos = Counter(valores)
    maximo = max(conteos.values())
    empatadas = [letra for letra, cantidad in conteos.items() if cantidad == maximo]
    return max(empatadas, key=lambda letra: ORDEN_LITERAL[letra])


def _aportantes_activas_queryset(materia, lapso):
    """Materias activas del mismo contexto que aportan puntos (ej. EREC) en este lapso."""
    qs = materia.__class__.objects.filter(
        activa=True,
        sede_id=materia.sede_id,
        grado_seccion=materia.grado_seccion,
        aporta_a_todas_las_materias=True,
        tipo_evaluacion='numerica',
        configuraciones_calificacion__lapso=lapso,
        configuraciones_calificacion__motor='plan',
    ).exclude(pk=materia.pk)
    if materia.periodo_id:
        qs = qs.filter(periodo_id=materia.periodo_id)
    return qs


def presupuesto_aporte_externo(aportante, lapso, plan_aporte=None):
    """Puntos del presupuesto de 20 que consume una materia aportante en las demás."""
    if aportante.puntos_aporte_externo is not None and aportante.puntos_aporte_externo > 0:
        return Decimal(str(aportante.puntos_aporte_externo))
    if plan_aporte is None:
        plan_aporte = PlanEvaluacion.objects.filter(
            materia=aportante, lapso=lapso,
        ).prefetch_related('bloques').first()
    if not plan_aporte:
        return Decimal('0')
    return sum(
        (bloque.total_puntos or Decimal('0'))
        for bloque in plan_aporte.bloques.all()
    )


def _calcular_aportes_externos_desde_datos(
    alumno_id,
    materia,
    aportantes_bloques,
    notas_aportes_por_alumno_item,
):
    """Calcula aportes externos activos (ej. EREC) para un alumno usando datos precargados."""
    aportes_lista = []
    valores_sumables = []
    evaluados_ext = 0
    esperados_ext = 0

    if materia.tipo_evaluacion != 'numerica':
        return aportes_lista, valores_sumables, evaluados_ext, esperados_ext

    for aportante, bloques_aporte in aportantes_bloques:
        presupuesto_plan = sum(
            (b.total_puntos or Decimal('0')) for b, _ in bloques_aporte
        )
        modo_proporcional = (
            aportante.puntos_aporte_externo is not None
            and aportante.puntos_aporte_externo > 0
        )
        valores_bloques_aportante = []

        for bloque, items_aporte in bloques_aporte:
            esperados_ext += len(items_aporte)
            numericos = []
            for item in items_aporte:
                nota_aporte = notas_aportes_por_alumno_item.get((alumno_id, item.id))
                if nota_aporte is not None:
                    evaluados_ext += 1
                    if nota_aporte.valor_numerico is not None:
                        numericos.append((Decimal(str(nota_aporte.valor_numerico)), item.valor_maximo))
            valor = None
            peso = Decimal(str(bloque.total_puntos or 0))
            if numericos:
                valor = (
                    (
                        sum(v / Decimal(str(maximo)) for v, maximo in numericos)
                        / len(numericos) * peso
                        if all(maximo is not None and maximo > 0 for _, maximo in numericos)
                        else None
                    )
                    if bloque.modo == 'promedio'
                    else sum(v for v, _ in numericos)
                )
                if valor is not None:
                    valores_bloques_aportante.append(valor)
            if not modo_proporcional:
                if valor is not None:
                    valores_sumables.append(valor)
                aportes_lista.append({
                    'materia_id': aportante.id,
                    'materia_nombre': aportante.nombre,
                    'bloque_id': bloque.id,
                    'valor': _decimal(valor),
                })

        if modo_proporcional:
            tope_aporte = Decimal(str(aportante.puntos_aporte_externo))
            if valores_bloques_aportante:
                base = presupuesto_plan if presupuesto_plan > 0 else ESCALA_MAXIMA
                nota_aportante = sum(valores_bloques_aportante)
                valor_prop = min((nota_aportante / base) * tope_aporte, tope_aporte)
                valores_sumables.append(valor_prop)
            else:
                valor_prop = None
            aportes_lista.append({
                'materia_id': aportante.id,
                'materia_nombre': aportante.nombre,
                'bloque_id': None,
                'valor': _decimal(valor_prop),
            })

    return aportes_lista, valores_sumables, evaluados_ext, esperados_ext


def resolver_fuente(materia, lapso):
    """Retorna la configuración autoritativa, sin inferir por existencia de plan vacío.

    Un plan vacío o recién creado no desplaza notas legacy. Sin embargo, si no
    existen notas legacy con valor y el plan vigente ya tiene calificaciones
    cargadas (``NotaItemEvaluacion``), se sincroniza una configuración obsoleta
    (ausente, ``None`` o ``legacy``) a ``plan`` para que al borrar/reemplazar
    un plan no queden materias bloqueadas por un motor desactualizado.
    """
    config = ConfiguracionCalificacion.objects.filter(
        materia=materia, lapso=lapso,
    ).first()
    if config is not None and config.motor == 'plan':
        return config
    if (
        not tiene_notas_legacy_con_valor(materia, lapso)
        and NotaItemEvaluacion.objects.filter(
            item__bloque__plan__materia=materia,
            item__bloque__plan__lapso=lapso,
        ).exists()
    ):
        if config is None:
            config = ConfiguracionCalificacion.objects.create(
                materia=materia, lapso=lapso, motor='plan', origen='captura_plan',
            )
        else:
            config.motor = 'plan'
            config.origen = 'captura_plan'
            config.save(update_fields=['motor', 'origen', 'actualizado_en'])
    return config


def tiene_notas_legacy_con_valor(materia, lapso):
    """True solo si existe al menos una Nota legacy con alguna evaluación cargada.

    Las filas de ``Nota`` cuyas cuatro evaluaciones fueron borradas/limpiadas a
    ``None`` no representan una fuente legacy activa y no deben bloquear la
    activación ni la validez de un ``PlanEvaluacion``.
    """
    return Nota.objects.filter(materia=materia, lapso=lapso).filter(
        Q(evaluacion_1__isnull=False)
        | Q(evaluacion_2__isnull=False)
        | Q(evaluacion_3__isnull=False)
        | Q(evaluacion_4__isnull=False)
    ).exists()


def _validar_configuracion_con_contexto(materia, lapso, config, tiene_legacy, plan, aportantes_planes):
    inconsistencias = []
    tiene_plan = bool(plan and any(b.items.all() for b in plan.bloques.all()))

    if config is None or config.motor is None:
        inconsistencias.append('fuente_sin_resolver')
    if tiene_legacy and plan is not None:
        inconsistencias.append('coexistencia_legacy_plan')
    if config and config.motor == 'plan' and not tiene_plan:
        inconsistencias.append('plan_vacio')

    if plan and materia.tipo_evaluacion == 'numerica':
        presupuesto = Decimal('0')
        for bloque in plan.bloques.all():
            items = list(bloque.items.all())
            if bloque.total_puntos is None:
                inconsistencias.append(f'bloque_{bloque.id}_sin_peso')
                continue
            peso = Decimal(str(bloque.total_puntos))
            presupuesto += peso
            if bloque.modo == 'puntos':
                maximos = [i.valor_maximo for i in items]
                if any(v is None for v in maximos) or sum((v or Decimal('0')) for v in maximos) != peso:
                    inconsistencias.append(f'bloque_{bloque.id}_maximos_no_coinciden')
            elif any(i.valor_maximo is None or i.valor_maximo <= 0 for i in items):
                inconsistencias.append(f'bloque_{bloque.id}_maximos_requeridos')
        for aportante, plan_aporte in aportantes_planes:
            presupuesto += presupuesto_aporte_externo(aportante, lapso, plan_aporte=plan_aporte)
        if presupuesto > ESCALA_MAXIMA:
            inconsistencias.append('presupuesto_supera_20')

    return inconsistencias


def _cargar_contexto_seccion(materia, lapso):
    """Carga una sola vez la configuración, plan y materias aportantes de la sección."""
    config = resolver_fuente(materia, lapso)
    tiene_legacy = tiene_notas_legacy_con_valor(materia, lapso)
    plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).prefetch_related(
        'bloques__items'
    ).first()

    aportantes_planes = []
    if materia.tipo_evaluacion == 'numerica':
        aportantes = list(_aportantes_activas_queryset(materia, lapso).distinct())
        if aportantes:
            planes_aportantes = {
                p.materia_id: p
                for p in PlanEvaluacion.objects.filter(
                    materia_id__in=[a.id for a in aportantes],
                    lapso=lapso,
                ).prefetch_related('bloques__items')
            }
            for aportante in aportantes:
                plan_aporte = planes_aportantes.get(aportante.id)
                if plan_aporte is not None:
                    aportantes_planes.append((aportante, plan_aporte))

    inconsistencias = _validar_configuracion_con_contexto(
        materia, lapso, config, tiene_legacy, plan, aportantes_planes
    )
    return config, plan, aportantes_planes, inconsistencias


def validar_configuracion(materia, lapso):
    _, _, _, inconsistencias = _cargar_contexto_seccion(materia, lapso)
    return inconsistencias


def validar_captura(item, alumno, *, valor_numerico=None, valor_letra=None):
    """Valida una captura sin depender del serializer o de la interfaz."""
    errores = []
    materia = item.bloque.plan.materia
    if (valor_numerico is None) == (valor_letra is None):
        errores.append('debe_informar_exactamente_un_valor')
    if materia.tipo_evaluacion == 'numerica':
        if valor_letra is not None:
            errores.append('materia_numerica_no_acepta_letra')
        if valor_numerico is not None:
            valor = Decimal(str(valor_numerico))
            if valor < 0:
                errores.append('valor_negativo')
            if item.valor_maximo is not None and valor > item.valor_maximo:
                errores.append('valor_supera_maximo')
    elif valor_numerico is not None:
        errores.append('materia_literal_no_acepta_numero')
    if valor_letra is not None and valor_letra not in ORDEN_LITERAL:
        errores.append('letra_invalida')
    if alumno.grado_seccion != materia.grado_seccion:
        errores.append('alumno_fuera_de_seccion')
    if alumno.sede_id != materia.sede_id:
        errores.append('alumno_fuera_de_sede')
    return errores


def _base_resultado(materia, lapso, fuente, estado, inconsistencias):
    return {
        'materia_id': materia.id,
        'lapso_id': lapso.id,
        'fuente': fuente,
        'tipo': materia.tipo_evaluacion,
        'estado': estado,
        'progreso': {'evaluados': 0, 'esperados': 0, 'porcentaje': 0},
        'valor_provisional': None,
        'valor_literal_provisional': None,
        'definitiva': None,
        'definitiva_literal': None,
        'aprobado': None,
        'cuenta_para_promedio': materia.cuenta_para_promedio,
        'inconsistencias': inconsistencias,
        'desglose': [],
        'aportes_externos': [],
    }


def _finalizar(resultado, lapso, completo):
    if not resultado['progreso']['evaluados']:
        resultado['estado'] = 'sin_datos'
    elif completo:
        resultado['estado'] = 'cerrado' if not lapso.activo else 'completo'
    else:
        resultado['estado'] = 'en_progreso'

    # Una definitiva solo existe cuando el lapso está cerrado y la captura
    # está completa. Mientras tanto el valor es explícitamente provisional.
    if resultado['estado'] == 'cerrado':
        if resultado['tipo'] == 'literal':
            resultado['definitiva_literal'] = resultado['valor_literal_provisional']
            resultado['aprobado'] = resultado['definitiva_literal'] in ('A', 'B')
        else:
            resultado['definitiva'] = resultado['valor_provisional']
            resultado['aprobado'] = (
                resultado['definitiva'] >= UMBRAL_APROBATORIO
                if resultado['definitiva'] is not None else None
            )
    return resultado


def _calcular_legacy_desde_nota(
    alumno_id,
    nota,
    materia,
    lapso,
    config,
    aportantes_bloques,
    notas_aportes_por_alumno_item,
    inconsistencias,
):
    resultado = _base_resultado(materia, lapso, 'legacy', 'sin_datos', list(inconsistencias))
    esperadas = config.evaluaciones_esperadas or 4
    valores = []
    for indice in range(1, esperadas + 1):
        valor = getattr(nota, f'evaluacion_{indice}', None) if indice <= 4 and nota else None
        resultado['desglose'].append({'evaluacion': indice, 'valor': _decimal(valor)})
        if valor is not None:
            valores.append(Decimal(str(valor)))
    evaluadas = len(valores)
    resultado['progreso'] = {
        'evaluados': evaluadas,
        'esperados': esperadas,
        'porcentaje': round(evaluadas / esperadas * 100, 2) if esperadas else 0,
    }
    aportes_lista, valores_ext, _, _ = _calcular_aportes_externos_desde_datos(
        alumno_id, materia, aportantes_bloques, notas_aportes_por_alumno_item,
    )
    resultado['aportes_externos'] = aportes_lista
    if valores or valores_ext:
        base_legacy = (sum(valores) / len(valores)) if valores else Decimal('0')
        total_ext = sum(valores_ext) if valores_ext else Decimal('0')
        resultado['valor_provisional'] = _decimal(min(base_legacy + total_ext, ESCALA_MAXIMA))
    return _finalizar(resultado, lapso, evaluadas == esperadas)


def _calcular_plan_desde_datos(
    alumno_id,
    materia,
    lapso,
    plan,
    bloques_con_items,
    notas_por_alumno_item,
    aportantes_bloques,
    notas_aportes_por_alumno_item,
    inconsistencias,
):
    resultado = _base_resultado(materia, lapso, 'plan', 'sin_datos', list(inconsistencias))
    if plan is None:
        resultado['inconsistencias'].append('plan_inexistente')
        return resultado

    esperados = sum(len(items_bloque) for _, items_bloque in bloques_con_items)
    evaluados = 0
    valores_bloques = []
    letras_bloques = []
    for bloque, items_bloque in bloques_con_items:
        detalle = []
        numericos = []
        letras = []
        for item in items_bloque:
            nota = notas_por_alumno_item.get((alumno_id, item.id))
            if nota is not None:
                evaluados += 1
            valor_num = nota.valor_numerico if nota else None
            valor_letra = nota.valor_letra if nota else None
            detalle.append({
                'item_id': item.id, 'nombre': item.nombre,
                'valor_numerico': _decimal(valor_num), 'valor_letra': valor_letra,
            })
            if valor_num is not None:
                numericos.append((Decimal(str(valor_num)), item.valor_maximo))
            if valor_letra:
                letras.append(valor_letra)

        bloque_data = {'bloque_id': bloque.id, 'nombre': bloque.nombre, 'items': detalle}
        if materia.tipo_evaluacion == 'literal':
            valor = _moda_conservadora(letras)
            bloque_data['valor_letra'] = valor
            if valor:
                letras_bloques.append(valor)
        else:
            valor = None
            peso = Decimal(str(bloque.total_puntos or 0))
            if numericos:
                if bloque.modo == 'promedio':
                    normalizados = [
                        valor_item / Decimal(str(maximo))
                        for valor_item, maximo in numericos
                        if maximo is not None and maximo > 0
                    ]
                    valor = (
                        sum(normalizados) / len(normalizados) * peso
                        if len(normalizados) == len(numericos) else None
                    )
                else:
                    valor = sum(valor_item for valor_item, _ in numericos)
                if valor is not None:
                    valores_bloques.append(valor)
            bloque_data['valor'] = _decimal(valor)
        resultado['desglose'].append(bloque_data)

    resultado['progreso'] = {
        'evaluados': evaluados,
        'esperados': esperados,
        'porcentaje': round(evaluados / esperados * 100, 2) if esperados else 0,
    }

    # Los aportes externos consumen el mismo presupuesto de 20 y forman parte
    # de la completitud, nunca se suman fuera del contrato canónico.
    if materia.tipo_evaluacion == 'numerica':
        aportes_lista, valores_ext, evaluados_ext, esperados_ext = _calcular_aportes_externos_desde_datos(
            alumno_id, materia, aportantes_bloques, notas_aportes_por_alumno_item,
        )
        resultado['aportes_externos'].extend(aportes_lista)
        valores_bloques.extend(valores_ext)
        esperados += esperados_ext
        evaluados += evaluados_ext
        resultado['progreso'] = {
            'evaluados': evaluados,
            'esperados': esperados,
            'porcentaje': round(evaluados / esperados * 100, 2) if esperados else 0,
        }

    if materia.tipo_evaluacion == 'literal':
        resultado['valor_literal_provisional'] = _moda_conservadora(letras_bloques)
    elif valores_bloques:
        resultado['valor_provisional'] = _decimal(sum(valores_bloques))
    return _finalizar(resultado, lapso, bool(esperados) and evaluados == esperados)


def calcular_calificaciones_para_alumnos(materia, lapso, alumnos):
    """Calcula el resultado canónico para un conjunto de alumnos en O(1) queries."""
    alumnos_list = list(alumnos)
    if not alumnos_list:
        return {}

    alumno_ids = [alumno.id for alumno in alumnos_list]
    config, plan, aportantes_planes, inconsistencias = _cargar_contexto_seccion(materia, lapso)

    if config is None or config.motor is None:
        return {
            alumno_id: _base_resultado(materia, lapso, None, 'sin_configuracion', list(inconsistencias))
            for alumno_id in alumno_ids
        }

    aportantes_bloques = [
        (aportante, [(bloque, list(bloque.items.all())) for bloque in plan_aporte.bloques.all()])
        for aportante, plan_aporte in aportantes_planes
    ]
    aporte_item_ids = [
        item.id
        for _, bloques_aporte in aportantes_bloques
        for _, items_aporte in bloques_aporte
        for item in items_aporte
    ]
    notas_aportes_por_alumno_item = (
        {
            (nota.alumno_id, nota.item_id): nota
            for nota in NotaItemEvaluacion.objects.filter(
                item_id__in=aporte_item_ids,
                alumno_id__in=alumno_ids,
            )
        }
        if aporte_item_ids else {}
    )

    if config.motor == 'legacy':
        notas_por_alumno = {
            nota.alumno_id: nota
            for nota in Nota.objects.filter(
                materia=materia,
                lapso=lapso,
                alumno_id__in=alumno_ids,
            )
        }
        return {
            alumno_id: _calcular_legacy_desde_nota(
                alumno_id,
                notas_por_alumno.get(alumno_id),
                materia,
                lapso,
                config,
                aportantes_bloques,
                notas_aportes_por_alumno_item,
                inconsistencias,
            )
            for alumno_id in alumno_ids
        }

    bloques_con_items = (
        [(bloque, list(bloque.items.all())) for bloque in plan.bloques.all()]
        if plan is not None else []
    )
    item_ids = [item.id for _, items in bloques_con_items for item in items]
    notas_por_alumno_item = (
        {
            (nota.alumno_id, nota.item_id): nota
            for nota in NotaItemEvaluacion.objects.filter(
                item_id__in=item_ids,
                alumno_id__in=alumno_ids,
            )
        }
        if item_ids else {}
    )

    return {
        alumno_id: _calcular_plan_desde_datos(
            alumno_id,
            materia,
            lapso,
            plan,
            bloques_con_items,
            notas_por_alumno_item,
            aportantes_bloques,
            notas_aportes_por_alumno_item,
            inconsistencias,
        )
        for alumno_id in alumno_ids
    }


def calcular_calificacion(alumno, materia, lapso):
    return calcular_calificaciones_para_alumnos(materia, lapso, [alumno])[alumno.id]


def calcular_calificaciones_seccion(materia, lapso, alumnos=None):
    from secretaria.models import Alumno

    if alumnos is None:
        alumnos_list = list(
            Alumno.objects.filter(
                grado_seccion=materia.grado_seccion,
                sede_id=materia.sede_id,
            ).order_by('apellido', 'nombre')
        )
    else:
        alumnos_list = list(alumnos)
    if not alumnos_list:
        return []
    resultados_map = calcular_calificaciones_para_alumnos(materia, lapso, alumnos_list)
    return [
        resultados_map[alumno.id] | {
            'alumno_id': alumno.id,
            'alumno_nombre': f'{alumno.nombre} {alumno.apellido}',
        }
        for alumno in alumnos_list
    ]


_Q_NOTA_LEGACY_CON_DATOS = (
    Q(evaluacion_1__isnull=False)
    | Q(evaluacion_2__isnull=False)
    | Q(evaluacion_3__isnull=False)
    | Q(evaluacion_4__isnull=False)
    | ~Q(observaciones='')
)


def tiene_notas_legacy_reales(materia, lapso):
    """True si existe al menos una nota clásica con evaluaciones u observaciones reales."""
    return Nota.objects.filter(
        materia=materia, lapso=lapso,
    ).filter(_Q_NOTA_LEGACY_CON_DATOS).exists()


def limpiar_notas_legacy_vacias(materia, lapso):
    """Elimina filas placeholder de Nota sin ninguna evaluación ni observación."""
    return Nota.objects.filter(
        materia=materia,
        lapso=lapso,
        evaluacion_1__isnull=True,
        evaluacion_2__isnull=True,
        evaluacion_3__isnull=True,
        evaluacion_4__isnull=True,
        observaciones='',
    ).delete()[0]


def resumen_fuentes_calificacion(materia, lapso):
    """Describe el estado de las fuentes (clásica vs plan) para una materia y lapso."""
    config = resolver_fuente(materia, lapso)
    inconsistencias = validar_configuracion(materia, lapso)

    notas_qs = Nota.objects.filter(materia=materia, lapso=lapso)
    registros_legacy = notas_qs.count()
    alumnos_legacy_con_notas = notas_qs.filter(
        Q(evaluacion_1__isnull=False)
        | Q(evaluacion_2__isnull=False)
        | Q(evaluacion_3__isnull=False)
        | Q(evaluacion_4__isnull=False)
    ).count()

    plan = PlanEvaluacion.objects.filter(
        materia=materia, lapso=lapso,
    ).prefetch_related('bloques__items').first()
    bloques_count = 0
    items_count = 0
    notas_plan_count = 0
    if plan is not None:
        bloques = list(plan.bloques.all())
        bloques_count = len(bloques)
        items_count = sum(len(b.items.all()) for b in bloques)
        notas_plan_count = NotaItemEvaluacion.objects.filter(
            item__bloque__plan=plan,
        ).count()

    inconsistencias_plan = [
        inc for inc in inconsistencias
        if inc not in ('fuente_sin_resolver', 'coexistencia_legacy_plan')
    ]
    tiene_legacy = registros_legacy > 0
    tiene_plan_con_items = plan is not None and items_count > 0
    motor_activo = config.motor if config else None
    requiere_reconciliacion = (
        motor_activo is None and tiene_legacy and plan is not None
    )

    return {
        'materia_id': materia.id,
        'materia_nombre': materia.nombre,
        'grado_seccion': materia.grado_seccion,
        'lapso_id': lapso.id,
        'lapso_nombre': str(lapso),
        'motor_activo': motor_activo,
        'origen': config.origen if config else None,
        'requiere_reconciliacion': requiere_reconciliacion,
        'inconsistencias': inconsistencias,
        'legacy': {
            'disponible': tiene_legacy,
            'alumnos_con_notas': alumnos_legacy_con_notas,
            'registros_totales': registros_legacy,
            'puede_activar': tiene_legacy,
        },
        'plan': {
            'disponible': plan is not None,
            'bloques': bloques_count,
            'items': items_count,
            'notas_cargadas': notas_plan_count,
            'puede_activar': tiene_plan_con_items,
            'inconsistencias': inconsistencias_plan,
        },
    }


def reparar_plan_para_activacion(materia, lapso):
    """Completa valor_maximo=20 en ítems de bloques promedio que quedaron en NULL."""
    if materia.tipo_evaluacion != 'numerica':
        return 0
    from .models import ItemEvaluacion
    return ItemEvaluacion.objects.filter(
        bloque__plan__materia=materia,
        bloque__plan__lapso=lapso,
        bloque__modo='promedio',
    ).filter(
        Q(valor_maximo__isnull=True) | Q(valor_maximo__lte=0)
    ).update(valor_maximo=ESCALA_MAXIMA)


@transaction.atomic
def reconciliar_fuente_calificacion(
    materia,
    lapso,
    motor,
    *,
    origen='reconciliacion_manual',
    auto_reparar=False,
    permitir_ajustes=False,
):
    """Activa explícitamente el motor canónico ('legacy' o 'plan') para materia+lapso.

    Preserva los datos de la otra fuente como respaldo sombra y revierte
    atómicamente si el motor elegido mantiene inconsistencias bloqueantes.
    """
    if motor not in ('legacy', 'plan'):
        raise ValueError("El motor debe ser 'legacy' o 'plan'.")

    if motor == 'legacy' and not Nota.objects.filter(materia=materia, lapso=lapso).exists():
        raise ValueError('No existen notas legacy para seleccionar esa fuente.')
    if motor == 'plan' and not PlanEvaluacion.objects.filter(
        materia=materia, lapso=lapso, bloques__items__isnull=False,
    ).exists():
        raise ValueError('No existe un plan con ítems para seleccionar esa fuente.')

    if motor == 'plan' and auto_reparar:
        reparar_plan_para_activacion(materia, lapso)

    config, _ = ConfiguracionCalificacion.objects.update_or_create(
        materia=materia,
        lapso=lapso,
        defaults={'motor': motor, 'origen': origen},
    )
    inconsistencias = set(validar_configuracion(materia, lapso))
    # La coexistencia es precisamente el caso que esta reconciliación resuelve:
    # los datos sombra se preservan, pero solo una fuente queda autorizada.
    inconsistencias.discard('coexistencia_legacy_plan')
    if permitir_ajustes and motor == 'plan':
        # Permitir activar el plan aunque el docente deba ajustar pesos después
        # (evita dejar bloqueada toda la materia sin poder entrar a corregir).
        inconsistencias = {
            inc for inc in inconsistencias
            if inc != 'presupuesto_supera_20' and not inc.endswith('_maximos_no_coinciden')
        }
    if inconsistencias:
        raise ValueError(
            'La fuente no puede activarse mientras existan inconsistencias: '
            + ', '.join(sorted(inconsistencias))
        )
    return config

