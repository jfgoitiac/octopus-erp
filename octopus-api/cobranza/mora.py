"""
Fuente de verdad ÚNICA para el cálculo de morosidad.

Antes existían dos criterios distintos y divergentes:
  - La lista de morosos (ListaMorososView) calculaba la mora en tiempo real
    desde las mensualidades, considerando meses anteriores + mes actual vencido.
  - La tarea Celery (verificar_solvencia_estudiantil_automatica) solo miraba
    la mensualidad del mes actual y persistía Alumno.estatus_financiero.

Resultado: un alumno podía aparecer como MOROSO en el módulo de cobranza y
SOLVENTE en el módulo de alumnos (que leía el campo persistido y desactualizado).

Este módulo centraliza la regla para que morosos, la tarea Celery y las vistas
de alumnos usen exactamente el mismo criterio.

Criterio de MORA (alumno activo, no becado):
  - Deuda de mensualidad: cualquier mensualidad sin pagar cuya fecha de
    vencimiento (`fecha_vencimiento_mensualidad`: la congelada en la cuota o,
    en cuotas antiguas, el dia_limite_pago del alumno) ya llegó o pasó.
  - Deuda de inscripción: cualquier cuota de inscripción sin pagar (no tiene
    fecha límite propia, se considera vencida desde que se genera).
  - Deuda de solvencia: cualquier cuota de solvencia sin pagar con monto > 0
    (igual que inscripción, no tiene fecha límite propia). Se cuenta aparte
    en `monto_solvencia_adeudado` — no se suma a `monto_adeudado` — para que
    morosos y su exportación puedan mostrarla como un renglón separado.
  - Deuda de proyecto de inversión: es por REPRESENTANTE, no por alumno, así
    que se evalúa contra `alumno.representante`. Cualquier cuota impaga o
    parcialmente abonada (pagado=False) cuenta como mora. Se cuenta aparte en
    `monto_proyecto_inversion_adeudado` (saldo real, no el monto bruto) por
    el mismo motivo que la deuda de solvencia.
"""
import calendar
from datetime import date
from decimal import Decimal

from django.db.models import (
    F, Q, Exists, OuterRef, Sum, Count, Subquery,
    DateField, DecimalField, IntegerField, BooleanField, Case, When, Value,
)
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from .models import CuotaInscripcion, CuotaProyectoInversion, CuotaSolvencia, Mensualidad


def _hoy(hoy=None):
    return hoy or timezone.localdate()


# Mismo valor por defecto que Alumno.dia_limite_pago y generar_mensualidades.
DIA_LIMITE_POR_DEFECTO = 5


def fecha_vencimiento_mensualidad(mensualidad):
    """
    Fecha de vencimiento ÚNICA de una mensualidad, compartida por mora,
    ciclos de Cobranza Inteligente, recargos y reportes. Usa la fecha
    congelada al generar la cuota (Mensualidad.fecha_vencimiento); para
    cuotas antiguas sin ella, el día límite del alumno acotado al mes.
    """
    if mensualidad.fecha_vencimiento:
        return mensualidad.fecha_vencimiento
    dia_limite = getattr(mensualidad.alumno, 'dia_limite_pago', None) or DIA_LIMITE_POR_DEFECTO
    dia = min(dia_limite, calendar.monthrange(mensualidad.anio, mensualidad.mes)[1])
    return date(mensualidad.anio, mensualidad.mes, dia)


def q_mensualidad_vencida(hoy, prefijo=''):
    """
    Q de mensualidad impaga y ya vencida a `hoy` (vence el mismo día del
    vencimiento), equivalente en SQL a `fecha_vencimiento_mensualidad(m) <= hoy`.
    `prefijo` permite aplicarlo desde otro modelo (p. ej. 'mensualidad__').
    """
    p = prefijo
    es_ultimo_dia_mes = hoy.day == calendar.monthrange(hoy.year, hoy.month)[1]
    if es_ultimo_dia_mes:
        # En el último día del mes (ej. 28 feb), cualquier dia_limite_pago
        # acotado al mes (29, 30, 31) coincide con hoy.day.
        mes_actual_vencido = Q(**{f'{p}anio': hoy.year, f'{p}mes': hoy.month})
    else:
        dia_cond = Q(**{f'{p}alumno__dia_limite_pago__lte': hoy.day})
        if DIA_LIMITE_POR_DEFECTO <= hoy.day:
            dia_cond |= Q(**{f'{p}alumno__dia_limite_pago__isnull': True})
        mes_actual_vencido = Q(**{f'{p}anio': hoy.year, f'{p}mes': hoy.month}) & dia_cond

    sin_fecha = Q(**{f'{p}fecha_vencimiento__isnull': True}) & (
        Q(**{f'{p}anio__lt': hoy.year})
        | Q(**{f'{p}anio': hoy.year, f'{p}mes__lt': hoy.month})
        | mes_actual_vencido
    )
    return Q(**{f'{p}pagado': False}) & (Q(**{f'{p}fecha_vencimiento__lte': hoy}) | sin_fecha)


def _condicion_mora(hoy):
    """
    Devuelve (deuda_mensualidad, deuda_inscripcion, deuda_solvencia,
    deuda_proyecto_inversion) como expresiones para anotar sobre un queryset
    de Alumno. OuterRef('pk') referencia al Alumno; deuda_proyecto_inversion
    usa OuterRef('representante') porque esa cuota es por representante, no
    por alumno.
    """
    deuda_mensualidad = Exists(
        Mensualidad.objects.filter(alumno=OuterRef('pk')).filter(q_mensualidad_vencida(hoy))
    )

    deuda_inscripcion = Exists(
        CuotaInscripcion.objects.filter(
            alumno=OuterRef('pk'),
            pagado=False,
        )
    )

    deuda_solvencia = Exists(
        CuotaSolvencia.objects.filter(
            alumno=OuterRef('pk'),
            pagado=False,
            monto_usd__gt=0,
        )
    )

    deuda_proyecto_inversion = Exists(
        CuotaProyectoInversion.objects.filter(
            representante=OuterRef('representante'),
            pagado=False,
            tipo_concepto__bloquea_inscripcion=True,
        )
    )

    return deuda_mensualidad, deuda_inscripcion, deuda_solvencia, deuda_proyecto_inversion


def annotate_en_mora(alumno_qs, hoy=None):
    """
    Anota `en_mora` (BooleanField) sobre un queryset de Alumno según el criterio
    canónico. NO excluye becados: quien decide qué hacer con 'becado' es el
    consumidor (la tarea Celery los excluye; el serializer conserva la etiqueta).
    """
    hoy = _hoy(hoy)
    deuda_mensualidad, deuda_inscripcion, deuda_solvencia, deuda_proyecto_inversion = _condicion_mora(hoy)
    from .saldos_recargos_convenio import penalidades_pendientes
    deuda_penalidad = Exists(penalidades_pendientes(hoy).filter(alumno_imputado_id=OuterRef('pk')))
    return alumno_qs.annotate(
        en_mora=Case(
            When(
                deuda_mensualidad | deuda_inscripcion | deuda_solvencia | deuda_proyecto_inversion | deuda_penalidad,
                then=Value(True),
            ),
            default=Value(False),
            output_field=BooleanField(),
        )
    )


def annotate_mora_detalle(alumno_qs, hoy=None):
    """
    Como annotate_en_mora pero además anota `monto_adeudado`, `meses_adeudados`
    y `monto_solvencia_adeudado`. `monto_adeudado` suma las mensualidades ya
    vencidas (`q_mensualidad_vencida`: el mismo criterio que decide `en_mora`,
    así que la cuota del mes que aún no vence no infla la deuda) más cuotas de
    inscripción impagas.
    `meses_adeudados` cuenta solo mensualidades, ya que la inscripción no es una
    deuda mensual. `monto_solvencia_adeudado` va aparte, sin sumarse a
    `monto_adeudado`, para mostrarse como renglón separado en morosos.
    Usado por la lista de morosos y su exportación a Excel.
    """
    hoy = _hoy(hoy)
    alumno_qs = annotate_en_mora(alumno_qs, hoy)

    overdue_q = q_mensualidad_vencida(hoy)
    zero_dec = Value(Decimal('0.00'), output_field=DecimalField(max_digits=10, decimal_places=2))
    debt_subq = (
        Mensualidad.objects.filter(alumno=OuterRef('pk')).filter(overdue_q)
        .values('alumno').annotate(t=Sum(Greatest(F('monto_usd') - F('monto_pagado'), zero_dec))).values('t')[:1]
    )
    count_subq = (
        Mensualidad.objects.filter(alumno=OuterRef('pk')).filter(overdue_q)
        .values('alumno').annotate(c=Count('id')).values('c')[:1]
    )
    anio_min_subq = (
        Mensualidad.objects.filter(alumno=OuterRef('pk')).filter(overdue_q)
        .order_by('anio', 'mes').values('anio')[:1]
    )
    mes_min_subq = (
        Mensualidad.objects.filter(alumno=OuterRef('pk')).filter(overdue_q)
        .order_by('anio', 'mes').values('mes')[:1]
    )
    venc_min_subq = (
        Mensualidad.objects.filter(alumno=OuterRef('pk')).filter(overdue_q)
        .order_by('anio', 'mes').values('fecha_vencimiento')[:1]
    )
    inscripcion_subq = (
        CuotaInscripcion.objects.filter(alumno=OuterRef('pk'), pagado=False)
        .values('alumno').annotate(t=Sum(Greatest(F('monto_usd') - F('monto_pagado'), zero_dec))).values('t')[:1]
    )
    solvencia_subq = (
        CuotaSolvencia.objects.filter(alumno=OuterRef('pk'), pagado=False, monto_usd__gt=0)
        .values('alumno').annotate(t=Sum(Greatest(F('monto_usd') - F('monto_pagado'), zero_dec))).values('t')[:1]
    )
    # Incluye TODOS los cargos especiales bloqueantes (tipo_concepto__bloquea_inscripcion=True),
    # exactamente el mismo criterio que `_condicion_mora`, evitando alumnos marcados en mora
    # con monto $0.00 cuando adeudan un TipoCargoEspecial distinto de "Proyecto de Inversión".
    proyecto_inversion_subq = (
        CuotaProyectoInversion.objects.filter(
            representante=OuterRef('representante'), pagado=False,
            tipo_concepto__bloquea_inscripcion=True,
        )
        .annotate(saldo=Greatest(F('monto_usd') - F('monto_pagado'), zero_dec))
        .values('representante').annotate(t=Sum('saldo')).values('t')[:1]
    )
    return alumno_qs.annotate(
        monto_adeudado=Coalesce(
            Subquery(debt_subq, output_field=DecimalField(max_digits=10, decimal_places=2)),
            Decimal('0.00'),
        ) + Coalesce(
            Subquery(inscripcion_subq, output_field=DecimalField(max_digits=10, decimal_places=2)),
            Decimal('0.00'),
        ),
        meses_adeudados=Coalesce(
            Subquery(count_subq, output_field=IntegerField()),
            0,
        ),
        monto_solvencia_adeudado=Coalesce(
            Subquery(solvencia_subq, output_field=DecimalField(max_digits=10, decimal_places=2)),
            Decimal('0.00'),
        ),
        monto_proyecto_inversion_adeudado=Coalesce(
            Subquery(proyecto_inversion_subq, output_field=DecimalField(max_digits=10, decimal_places=2)),
            Decimal('0.00'),
        ),
        _anio_mensualidad_mas_antigua=Subquery(anio_min_subq, output_field=IntegerField()),
        _mes_mensualidad_mas_antigua=Subquery(mes_min_subq, output_field=IntegerField()),
        _venc_mensualidad_mas_antigua=Subquery(venc_min_subq, output_field=DateField()),
    )


def enriquecer_monto_adeudado_con_recargo(alumnos, hoy=None):
    """
    Suma el recargo por pago tardío (cobranza/recargos.py) a `monto_adeudado`
    de una lista/queryset YA MATERIALIZADA de alumnos anotados con
    `annotate_mora_detalle`. Mutación en memoria del atributo anotado, NO se
    persiste en BD — `monto_adeudado` no es un campo real del modelo, es una
    anotación de queryset que muere con la request.

    DECISIÓN DELIBERADA (no un bug): el criterio de MORA (`en_mora`,
    `dias_atraso`) es independiente del recargo — no se toca aquí. Un
    alumno puede estar en mora sin tener aún recargo (ver docstring de
    cobranza/recargos.py::resolver_recargo). El recargo solo afecta el
    MONTO adeudado, nunca si el alumno está o no en mora.

    Agrega también `monto_adeudado_capital` (el monto_adeudado original,
    antes de sumarle el recargo) para quien necesite mostrar el desglose
    capital/recargo por separado.
    """
    from .recargos import calcular_recargos_para_alumnos

    hoy = _hoy(hoy)
    alumnos = list(alumnos)
    if not alumnos:
        return alumnos

    from .saldos_recargos_convenio import saldos_penalidades_por_alumno
    penalidades = saldos_penalidades_por_alumno([a.id for a in alumnos], hoy)
    recargos_por_alumno = calcular_recargos_para_alumnos([a.id for a in alumnos], hoy)
    for a in alumnos:
        capital = a.monto_adeudado
        a.monto_adeudado_capital = capital
        a.monto_penalidades_convenio = penalidades.get(a.id, Decimal('0.00'))
        recargo_normal = Decimal('0.00') if getattr(a, '_solo_penalidades_convenio', False) else recargos_por_alumno.get(a.id, Decimal('0.00'))
        a.monto_adeudado = capital + recargo_normal + a.monto_penalidades_convenio
    return alumnos


def calcular_dias_atraso(alumno, hoy=None):
    """
    Días transcurridos desde el vencimiento de la mensualidad impaga más
    antigua hasta hoy, con la misma fecha que `fecha_vencimiento_mensualidad`
    (la congelada en la cuota o, si no la tiene, el día límite del alumno).

    Requiere que `alumno` provenga de un queryset anotado con
    `annotate_mora_detalle` (usa `_anio_mensualidad_mas_antigua` y
    `_mes_mensualidad_mas_antigua`). Si la mora es solo por inscripción,
    solvencia o proyecto de inversión (sin mensualidades vencidas), no hay
    fecha de vencimiento de mensualidad que medir y devuelve 0.
    """
    hoy = _hoy(hoy)
    anio = getattr(alumno, '_anio_mensualidad_mas_antigua', None)
    mes = getattr(alumno, '_mes_mensualidad_mas_antigua', None)
    if not anio or not mes:
        return 0
    vencimiento = getattr(alumno, '_venc_mensualidad_mas_antigua', None)
    if not vencimiento:
        dia = min(alumno.dia_limite_pago or DIA_LIMITE_POR_DEFECTO, calendar.monthrange(anio, mes)[1])
        vencimiento = date(anio, mes, dia)
    return max((hoy - vencimiento).days, 0)


def estatus_financiero_actual(alumno):
    """
    Estado a mostrar para un Alumno que ya trae la anotación `en_mora`.
    Conserva la etiqueta 'becado'; en cualquier otro caso deriva de `en_mora`.
    Si el alumno no fue anotado, cae al campo persistido (compatibilidad).
    """
    if alumno.estatus_financiero == 'becado':
        return 'becado'
    en_mora = getattr(alumno, 'en_mora', None)
    if en_mora is None:
        return alumno.estatus_financiero
    return 'mora' if en_mora else 'solvente'


def sincronizar_estatus_alumno(alumno, hoy=None):
    """
    Recalcula el estatus con el criterio canónico y lo persiste si cambió.
    Usar tras registrar/aprobar un pago: antes se asignaba 'solvente' a ciegas,
    dejando solvente a alumnos que aún debían meses anteriores (divergencia
    entre módulos hasta la corrida nocturna de Celery). Devuelve el estatus.
    """
    if alumno.estatus_financiero == 'becado':
        return 'becado'

    from secretaria.models import Alumno
    anotado = annotate_en_mora(Alumno.todos.filter(pk=alumno.pk), hoy).first()
    nuevo = 'mora' if (anotado and anotado.en_mora) else 'solvente'
    if alumno.estatus_financiero != nuevo:
        alumno.estatus_financiero = nuevo
        alumno.save(update_fields=['estatus_financiero'])
    return nuevo
