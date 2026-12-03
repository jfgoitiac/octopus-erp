"""Fuente de verdad para el desglose de deudas y abonos de cobranza.

Las cuotas conservan ``monto_pagado`` como acumulado; las aplicaciones
persisten el origen de cada abono. Los consumidores nunca deben volver a
inferir un saldo desde el importe nominal de una relación M2M.
"""
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db.models import Min, Q, Sum

from .models import (
    AplicacionPago, CuotaInscripcion, CuotaProyectoInversion, CuotaSolvencia,
    LineaDescuentoPago, LineaRecargoPago, Mensualidad, Pago,
)

ZERO = Decimal('0.00')


def saldo_deuda(deuda):
    """Saldo no negativo de cualquier cuota compatible con monto_pagado."""
    return max(ZERO, (deuda.monto_usd or ZERO) - (deuda.monto_pagado or ZERO))


def estado_deuda(deuda):
    saldo = saldo_deuda(deuda)
    if saldo == ZERO:
        return 'saldada'
    if (deuda.monto_pagado or ZERO) > ZERO:
        return 'parcial'
    return 'pendiente'


def item_deuda(deuda, *, tipo=None, descripcion=None, alumno_nombre=None, hoy=None):
    """Contrato estable para recibos, APIs y avisos de cobro.

    Además de nominal/abonos/saldo, las mensualidades exponen su vencimiento
    real. Así los consumidores pueden distinguir un saldo pendiente de una
    deuda ya cobrable sin reconstruir la regla por su cuenta.
    """
    nominal = deuda.monto_usd or ZERO
    pagado = deuda.monto_pagado or ZERO
    saldo = saldo_deuda(deuda)
    item = {
        'id': deuda.id,
        'tipo': tipo or _tipo_deuda(deuda),
        'descripcion': descripcion or _descripcion(deuda),
        'alumno': alumno_nombre or _alumno_nombre(deuda),
        'monto_nominal_usd': nominal.quantize(Decimal('0.01')),
        'monto_pagado_usd': pagado.quantize(Decimal('0.01')),
        'saldo_pendiente_usd': saldo.quantize(Decimal('0.01')),
        'estado': estado_deuda(deuda),
    }
    if isinstance(deuda, Mensualidad):
        from django.utils import timezone
        from .mora import fecha_vencimiento_mensualidad

        hoy = hoy or timezone.localdate()
        vencimiento = fecha_vencimiento_mensualidad(deuda)
        item.update({
            'fecha_vencimiento': vencimiento,
            'vencida': saldo > ZERO and vencimiento <= hoy,
            'cobrable_por_whatsapp': saldo > ZERO and vencimiento <= hoy,
        })
    else:
        # Los otros conceptos abiertos que devuelve este contrato no tienen
        # fecha límite propia y la regla canónica los considera vencidos.
        # De los cargos especiales, el cobro por WhatsApp solo incluye los que
        # bloquean inscripción (los mismos que generan mora, ver
        # cobranza/mora.py::_condicion_mora y agrupar_morosos_por_representante).
        cobrable = saldo > ZERO
        if isinstance(deuda, CuotaProyectoInversion):
            cobrable = cobrable and bool(
                deuda.tipo_concepto_id and deuda.tipo_concepto.bloquea_inscripcion
            )
        item.update({
            'fecha_vencimiento': None,
            'vencida': saldo > ZERO,
            'cobrable_por_whatsapp': cobrable,
        })
    return item


def _tipo_deuda(deuda):
    if isinstance(deuda, Mensualidad):
        return 'mensualidad'
    if isinstance(deuda, CuotaInscripcion):
        return 'inscripcion'
    if isinstance(deuda, CuotaSolvencia):
        return 'solvencia'
    if isinstance(deuda, CuotaProyectoInversion):
        return 'proyecto_inversion'
    return deuda._meta.model_name


def _descripcion(deuda):
    if isinstance(deuda, Mensualidad):
        return f'{deuda.get_mes_display()} {deuda.anio}'
    if isinstance(deuda, CuotaInscripcion):
        return f'Inscripción {deuda.periodo_escolar}'
    if isinstance(deuda, CuotaSolvencia):
        return deuda.concepto or f'Solvencia {deuda.periodo_escolar}'
    if isinstance(deuda, CuotaProyectoInversion):
        return f'{deuda.tipo_concepto.nombre} {deuda.periodo_escolar}'
    return str(deuda)


def _alumno_nombre(deuda):
    if hasattr(deuda, 'alumno'):
        return f'{deuda.alumno.nombre} {deuda.alumno.apellido}'.strip()
    if hasattr(deuda, 'representante'):
        return f'{deuda.representante.nombre} {deuda.representante.apellido}'.strip()
    return ''


def registrar_aplicacion(pago, deuda, monto_abonado, monto_ajuste=ZERO):
    """Guarda la aplicación exacta de un pago, una sola vez por deuda.

    El caller mantiene el bloqueo ``select_for_update`` sobre la deuda. La
    restricción única protege además los reintentos de la misma operación.
    """
    monto_abonado = Decimal(str(monto_abonado or ZERO)).quantize(Decimal('0.01'))
    monto_ajuste = Decimal(str(monto_ajuste or ZERO)).quantize(Decimal('0.01'))
    if monto_abonado < ZERO or monto_ajuste < ZERO:
        raise ValueError('Una aplicación no puede tener montos negativos.')
    return AplicacionPago.objects.create(
        pago=pago,
        content_type=ContentType.objects.get_for_model(deuda, for_concrete_model=False),
        object_id=deuda.pk,
        monto_nominal_usd=(deuda.monto_usd or ZERO).quantize(Decimal('0.01')),
        monto_abonado_usd=monto_abonado,
        monto_ajuste_usd=monto_ajuste,
        saldo_resultante_usd=saldo_deuda(deuda).quantize(Decimal('0.01')),
    )


def aplicaciones_operacion(pago):
    """Aplicaciones del recibo/operación, incluso si se recibe un pago hermano."""
    principal = (
        pago.__class__.objects.filter(operacion_uuid=pago.operacion_uuid).order_by('id').first()
        if pago and pago.operacion_uuid else pago
    )
    if not principal:
        return []
    return list(AplicacionPago.objects.filter(
        pago=principal, anulada_en__isnull=True
    ).select_related('content_type').order_by('id'))


def revertir_aplicaciones_pago(pago, cuando):
    """Revierte exactamente los abonos de una operación anulada.

    Las aplicaciones se conservan marcadas como anuladas para auditoría. Esto
    sustituye el antiguo ``monto_pagado = 0`` que borraba abonos posteriores.
    """
    aplicaciones = list(AplicacionPago.objects.select_for_update().filter(
        pago=pago, anulada_en__isnull=True
    ).select_related('content_type'))
    for aplicacion in aplicaciones:
        modelo = aplicacion.content_type.model_class()
        deuda = modelo.objects.select_for_update().get(pk=aplicacion.object_id)
        reversion = aplicacion.monto_abonado_usd + aplicacion.monto_ajuste_usd
        deuda.monto_pagado = max(ZERO, deuda.monto_pagado - reversion)
        # Mensualidad y las cuotas derivan pagado/fecha_pago en save().
        # Dos modelos conservan compatibilidad para ``pagado=True`` legado;
        # al revertir hay que declarar explícitamente que no es ese caso.
        deuda.pagado = False
        deuda.save()
        aplicacion.anulada_en = cuando
        aplicacion.save(update_fields=['anulada_en'])
    return aplicaciones


def deudas_pendientes_alumno(alumno, hoy=None):
    """Items pendientes, con nominal, abonos acumulados y saldo real."""
    from django.utils import timezone
    hoy = hoy or timezone.localdate()
    mensualidades = Mensualidad.objects.filter(alumno=alumno, pagado=False).filter(
        Q(anio__lt=hoy.year) | Q(anio=hoy.year, mes__lte=hoy.month)
    ).select_related('alumno').order_by('anio', 'mes')
    items = [item_deuda(m, hoy=hoy) for m in mensualidades]
    items += [item_deuda(c, hoy=hoy) for c in CuotaInscripcion.objects.filter(alumno=alumno, pagado=False).select_related('alumno')]
    items += [item_deuda(c, hoy=hoy) for c in CuotaSolvencia.objects.filter(alumno=alumno, pagado=False, monto_usd__gt=0).select_related('alumno')]
    if alumno.representante_id:
        items += [item_deuda(c, hoy=hoy) for c in CuotaProyectoInversion.objects.filter(
            representante=alumno.representante, pagado=False
        ).select_related('representante', 'tipo_concepto')]
    return items


# ──────────────────────────────────────────────────────────────────────────────
# RESUMEN REAL DE OPERACIONES DE PAGO (CAPITAL + RECARGOS POR MORA − VUELTO)
# ──────────────────────────────────────────────────────────────────────────────

def _q2(valor):
    return Decimal(str(valor or ZERO)).quantize(Decimal('0.01'))


def recargo_cobrado_mensualidad(mensualidad):
    """Suma de recargos por mora (LineaRecargoPago) ya cobrados para esta
    mensualidad. Aprovecha prefetch_related('lineas_recargo') cuando existe."""
    prefetched = getattr(mensualidad, '_prefetched_objects_cache', {}).get('lineas_recargo')
    if prefetched is not None:
        return _q2(sum((linea.monto_usd for linea in prefetched), ZERO))
    total = (
        LineaRecargoPago.objects.filter(mensualidad_id=mensualidad.id)
        .aggregate(total=Sum('monto_usd'))['total']
    )
    return _q2(total)


def pago_principal_operacion(pago):
    """Primer Pago (menor id) de la operación (operacion_uuid)."""
    if not pago or not pago.operacion_uuid:
        return pago
    return (
        Pago.objects.filter(operacion_uuid=pago.operacion_uuid)
        .order_by('id')
        .first()
    ) or pago


def operaciones_principales_qs(pagos_qs):
    """Devuelve un QuerySet de Pago con una sola fila por operación
    (el pago principal de cada operacion_uuid), para que pagos con métodos
    mixtos no aparezcan fragmentados en listados o historiales."""
    principal_ids = (
        pagos_qs.order_by()
        .values('operacion_uuid')
        .annotate(principal_id=Min('id'))
        .values('principal_id')
    )
    return Pago.objects.filter(id__in=principal_ids)


def _construir_resumen_operacion(pagos_op, lineas_recargo, lineas_descuento):
    principal = pagos_op[0]
    monto_bruto = sum((p.monto_usd or ZERO for p in pagos_op), ZERO)

    vuelto_usd = sum((p.vuelto_usd or ZERO for p in pagos_op), ZERO)
    vuelto_ves = sum((p.vuelto_ves or ZERO for p in pagos_op), ZERO)
    tasa = principal.tasa_aplicada or ZERO
    vuelto_en_usd = vuelto_usd
    if vuelto_en_usd <= ZERO and vuelto_ves > ZERO and tasa > ZERO:
        vuelto_en_usd = (vuelto_ves / tasa).quantize(Decimal('0.01'))

    monto_neto = max(ZERO, monto_bruto - vuelto_en_usd)
    monto_recargo = sum((linea.monto_usd or ZERO for linea in lineas_recargo), ZERO)
    monto_descuento = sum((linea.monto_descontado_usd or ZERO for linea in lineas_descuento), ZERO)
    monto_capital = max(ZERO, monto_neto - monto_recargo)

    metodos = []
    for p in pagos_op:
        if p.metodo_pago and p.metodo_pago not in metodos:
            metodos.append(p.metodo_pago)

    return {
        'principal': principal,
        'monto_bruto_usd': _q2(monto_bruto),
        'vuelto_usd': _q2(vuelto_en_usd),
        'monto_neto_usd': _q2(monto_neto),
        'monto_recargo_usd': _q2(monto_recargo),
        'monto_descuento_usd': _q2(monto_descuento),
        'monto_capital_usd': _q2(monto_capital),
        'metodos_pago': metodos,
        'lineas_recargo': [
            {
                'nombre': linea.nombre,
                'monto_usd': _q2(linea.monto_usd),
                'mensualidad_id': linea.mensualidad_id,
            }
            for linea in lineas_recargo
        ],
    }


def resumen_operacion_pago(pago):
    """Fuente única de verdad de lo realmente pagado en una operación
    (consolidando métodos mixtos, recargos por mora y descontando vuelto)."""
    if not pago:
        return None
    if pago.operacion_uuid:
        pagos_op = list(Pago.objects.filter(operacion_uuid=pago.operacion_uuid).order_by('id'))
    else:
        pagos_op = [pago]
    if not pagos_op:
        pagos_op = [pago]
    principal = pagos_op[0]
    lineas_recargo = list(LineaRecargoPago.objects.filter(pago_id=principal.id).order_by('id'))
    lineas_descuento = list(LineaDescuentoPago.objects.filter(pago_id=principal.id).order_by('id'))
    return _construir_resumen_operacion(pagos_op, lineas_recargo, lineas_descuento)


def resumenes_operaciones_pagos(pagos):
    """Versión bulk sin N+1 de resumen_operacion_pago para listas de pagos.
    Retorna dict {operacion_uuid: resumen} (y clave pago.id como fallback)."""
    pagos = list(pagos)
    if not pagos:
        return {}
    uuids = list({p.operacion_uuid for p in pagos if p.operacion_uuid})
    pagos_por_uuid = {}
    if uuids:
        for p in Pago.objects.filter(operacion_uuid__in=uuids).order_by('id'):
            pagos_por_uuid.setdefault(p.operacion_uuid, []).append(p)

    principal_ids = []
    for p in pagos:
        grupo = pagos_por_uuid.get(p.operacion_uuid) or [p]
        principal_ids.append(grupo[0].id)
    principal_ids = list(set(principal_ids))

    recargos_por_pago = {}
    for linea in LineaRecargoPago.objects.filter(pago_id__in=principal_ids).order_by('id'):
        recargos_por_pago.setdefault(linea.pago_id, []).append(linea)

    descuentos_por_pago = {}
    for linea in LineaDescuentoPago.objects.filter(pago_id__in=principal_ids).order_by('id'):
        descuentos_por_pago.setdefault(linea.pago_id, []).append(linea)

    resultado = {}
    for p in pagos:
        clave = p.operacion_uuid or p.id
        if clave in resultado:
            continue
        grupo = pagos_por_uuid.get(p.operacion_uuid) or [p]
        principal = grupo[0]
        resultado[clave] = _construir_resumen_operacion(
            grupo,
            recargos_por_pago.get(principal.id, []),
            descuentos_por_pago.get(principal.id, []),
        )
    return resultado


def monto_cobrado_mensualidades_en_operacion(pago, mensualidad_ids):
    """Total real pagado por el representante en la operación de `pago`
    correspondiente a `mensualidad_ids` (abono a capital + recargo por mora).

    Usa AplicacionPago + LineaRecargoPago del pago principal. Para pagos
    legados sin aplicaciones ni líneas de recargo, devuelve el neto real de
    la operación.
    """
    if not pago:
        return ZERO
    ids = {int(mid) for mid in (mensualidad_ids or [])}
    principal = pago_principal_operacion(pago)
    abonos = [
        a.monto_abonado_usd
        for a in aplicaciones_operacion(principal)
        if a.content_type.model == 'mensualidad' and (not ids or a.object_id in ids)
    ]
    recargos_qs = LineaRecargoPago.objects.filter(pago_id=principal.id)
    if ids:
        recargos_qs = recargos_qs.filter(mensualidad_id__in=ids)
    recargos = list(recargos_qs.values_list('monto_usd', flat=True))
    if abonos or recargos:
        return _q2(sum(abonos, ZERO) + sum(recargos, ZERO))
    resumen = resumen_operacion_pago(principal)
    return resumen['monto_neto_usd'] if resumen else _q2(pago.monto_usd)
