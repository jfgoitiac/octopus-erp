"""Servicio canónico de calificaciones.

Ningún consumidor debe decidir por su cuenta si gana ``Nota`` o un plan.
Este módulo resuelve la autoridad persistida y expone un contrato uniforme,
manteniendo los valores parciales separados de una definitiva cerrada.
"""

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Prefetch, Q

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


def _calcular_aportes_externos(alumno, materia, lapso):
    """Calcula aportes externos activos (ej. EREC) para un alumno en una materia numérica."""
    aportes_lista = []
    valores_sumables = []
    evaluados_ext = 0
    esperados_ext = 0

    if materia.tipo_evaluacion != 'numerica':
        return aportes_lista, valores_sumables, evaluados_ext, esperados_ext

    for aportante in _aportantes_activas_queryset(materia, lapso):
        plan_aporte = PlanEvaluacion.objects.filter(
            materia=aportante, lapso=lapso,
        ).prefetch_related(
            Prefetch(
                'bloques__items__notas',
                queryset=NotaItemEvaluacion.objects.filter(alumno=alumno),
            )
        ).first()
        if not plan_aporte:
            continue

        bloques_aporte = list(plan_aporte.bloques.all())
        presupuesto_plan = sum(
            (b.total_puntos or Decimal('0')) for b in bloques_aporte
        )
        modo_proporcional = (
            aportante.puntos_aporte_externo is not None
            and aportante.puntos_aporte_externo > 0
        )
        valores_bloques_aportante = []

        for bloque in bloques_aporte:
            items_aporte = list(bloque.items.all())
            notas_aporte = {
                nota.item_id: nota for item in items_aporte for nota in item.notas.all()
            }
            esperados_ext += len(items_aporte)
            evaluados_ext += len(notas_aporte)
            numericos = [
                (Decimal(str(notas_aporte[item.id].valor_numerico)), item.valor_maximo)
                for item in items_aporte
                if item.id in notas_aporte
                and notas_aporte[item.id].valor_numerico is not None
            ]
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
    """Retorna la configuración autoritativa, sin inferir por existencia.

    Un plan vacío o recién creado no desplaza notas legacy. La activación
    ocurre exclusivamente al persistir ``ConfiguracionCalificacion.motor``.
    """
    return ConfiguracionCalificacion.objects.filter(
        materia=materia, lapso=lapso,
    ).first()


def validar_configuracion(materia, lapso):
    inconsistencias = []
    config = resolver_fuente(materia, lapso)
    tiene_legacy = Nota.objects.filter(materia=materia, lapso=lapso).exists()
    plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).prefetch_related(
        'bloques__items'
    ).first()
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
        aportantes = _aportantes_activas_queryset(materia, lapso).filter(
            planes_evaluacion__lapso=lapso,
        ).prefetch_related('planes_evaluacion__bloques')
        for aportante in aportantes:
            plan_aporte = next(
                (p for p in aportante.planes_evaluacion.all() if p.lapso_id == lapso.id),
                None,
            )
            if plan_aporte:
                presupuesto += presupuesto_aporte_externo(aportante, lapso, plan_aporte=plan_aporte)
        if presupuesto > ESCALA_MAXIMA:
            inconsistencias.append('presupuesto_supera_20')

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
            resultado['aprobado'] = resultado['definitiva'] >= UMBRAL_APROBATORIO
    return resultado


def _calcular_legacy(alumno, materia, lapso, config, inconsistencias):
    resultado = _base_resultado(materia, lapso, 'legacy', 'sin_datos', inconsistencias)
    esperadas = config.evaluaciones_esperadas or 4
    nota = Nota.objects.filter(alumno=alumno, materia=materia, lapso=lapso).first()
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
    aportes_lista, valores_ext, _, _ = _calcular_aportes_externos(alumno, materia, lapso)
    resultado['aportes_externos'] = aportes_lista
    if valores or valores_ext:
        base_legacy = (sum(valores) / len(valores)) if valores else Decimal('0')
        total_ext = sum(valores_ext) if valores_ext else Decimal('0')
        resultado['valor_provisional'] = _decimal(min(base_legacy + total_ext, ESCALA_MAXIMA))
    return _finalizar(resultado, lapso, evaluadas == esperadas)


def _calcular_plan(alumno, materia, lapso, config, inconsistencias):
    resultado = _base_resultado(materia, lapso, 'plan', 'sin_datos', inconsistencias)
    plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).prefetch_related(
        Prefetch('bloques__items__notas', queryset=NotaItemEvaluacion.objects.filter(alumno=alumno))
    ).first()
    if plan is None:
        resultado['inconsistencias'].append('plan_inexistente')
        return resultado

    items = [item for bloque in plan.bloques.all() for item in bloque.items.all()]
    esperados = len(items)
    notas = {
        nota.item_id: nota
        for item in items for nota in item.notas.all()
    }
    evaluados = len(notas)
    resultado['progreso'] = {
        'evaluados': evaluados,
        'esperados': esperados,
        'porcentaje': round(evaluados / esperados * 100, 2) if esperados else 0,
    }

    valores_bloques = []
    letras_bloques = []
    for bloque in plan.bloques.all():
        items_bloque = list(bloque.items.all())
        detalle = []
        numericos = []
        letras = []
        for item in items_bloque:
            nota = notas.get(item.id)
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

    # Los aportes externos consumen el mismo presupuesto de 20 y forman parte
    # de la completitud, nunca se suman fuera del contrato canónico.
    if materia.tipo_evaluacion == 'numerica':
        aportes_lista, valores_ext, evaluados_ext, esperados_ext = _calcular_aportes_externos(
            alumno, materia, lapso,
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


def calcular_calificacion(alumno, materia, lapso):
    config = resolver_fuente(materia, lapso)
    inconsistencias = validar_configuracion(materia, lapso)
    if config is None or config.motor is None:
        return _base_resultado(materia, lapso, None, 'sin_configuracion', inconsistencias)
    if config.motor == 'legacy':
        return _calcular_legacy(alumno, materia, lapso, config, inconsistencias)
    return _calcular_plan(alumno, materia, lapso, config, inconsistencias)


def calcular_calificaciones_seccion(materia, lapso):
    from secretaria.models import Alumno

    alumnos = Alumno.objects.filter(grado_seccion=materia.grado_seccion, sede_id=materia.sede_id)
    return [calcular_calificacion(alumno, materia, lapso) | {
        'alumno_id': alumno.id,
        'alumno_nombre': f'{alumno.nombre} {alumno.apellido}',
    } for alumno in alumnos.order_by('apellido', 'nombre')]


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

