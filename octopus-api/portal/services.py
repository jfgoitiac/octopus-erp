"""
Servicios de dominio del portal de representantes.

Un ``ComprobantePago`` se APRUEBA registrando el pago en caja
(``cobranza.views.RegistrarPagoView`` con ``comprobante_portal_id``): ver
``bloquear_comprobante_para_caja`` y ``aprobar_comprobante_en_caja``. El
panel solo lo RECHAZA (``resolver_comprobante``).
"""
from decimal import Decimal
import logging

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import AvisoPortal, ComprobantePago

logger = logging.getLogger(__name__)


class ComprobanteNoEncontrado(Exception):
    pass


class ComprobanteYaProcesado(Exception):
    def __init__(self, estatus, pago_id=None, operacion_uuid=None):
        super().__init__(estatus)
        self.estatus = estatus
        self.pago_id = pago_id
        self.operacion_uuid = str(operacion_uuid) if operacion_uuid else None


class ComprobanteDeOtroAlumno(Exception):
    """La mensualidad del comprobante no es de ninguno de los alumnos del pago."""


class ComprobanteConMensualidadesFaltantes(Exception):
    """Caja intentó aprobar sin incluir todas las mensualidades respaldadas."""

    def __init__(self, mensualidad_ids):
        super().__init__(mensualidad_ids)
        self.mensualidad_ids = mensualidad_ids


class OperacionPagoNoEncontrada(Exception):
    pass


class OperacionPagoIncompatible(Exception):
    """La operación de pago no es compatible con el comprobante o ya está vinculada."""

    def __init__(self, mensaje, codigo='operacion_incompatible', detalles=None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo
        self.detalles = detalles or {}


# Métodos sin banco ni referencia bancaria (el dinero se entrega en físico).
_METODOS_EFECTIVO = {'efectivo', 'efectivo_ves'}


def filtrar_comprobantes_por_sede(usuario, queryset):
    """Acota un queryset de ComprobantePago a las sedes permitidas al usuario."""
    from cobranza.permissions import sedes_permitidas_ids

    sede_ids = sedes_permitidas_ids(usuario)
    if sede_ids is None:
        return queryset
    if not sede_ids:
        return queryset.none()
    return queryset.filter(
        Q(mensualidad__alumno__sede_id__in=sede_ids)
        | Q(mensualidades__alumno__sede_id__in=sede_ids)
    ).exclude(
        Q(mensualidad__alumno__sede_id__isnull=False)
        & ~Q(mensualidad__alumno__sede_id__in=sede_ids)
    ).distinct()


def comprobante_en_sede_permitida(usuario, comprobante):
    """True si TODAS las mensualidades del comprobante están en sedes permitidas."""
    from cobranza.permissions import sedes_permitidas_ids

    sede_ids = sedes_permitidas_ids(usuario)
    if sede_ids is None:
        return True
    if not sede_ids:
        return False
    permitidas = set(sede_ids)
    mensualidades = comprobante.mensualidades_incluidas()
    return all(m.alumno.sede_id in permitidas for m in mensualidades)


def bloquear_comprobante_para_caja(comprobante_id, alumno_ids, mensualidad_ids=None, usuario=None):
    """
    Bloquea (``select_for_update``) el comprobante del portal que va a procesar
    un registro de pago en caja. Debe llamarse DENTRO del atomic de
    ``RegistrarPagoView`` y antes de crear los pagos: el bloqueo dura hasta el
    commit, así dos cajeros no pueden procesar el mismo comprobante.
    Lanza ``ComprobanteNoEncontrado`` / ``ComprobanteYaProcesado`` /
    ``ComprobanteDeOtroAlumno`` / ``ComprobanteConMensualidadesFaltantes``.
    """
    try:
        comprobante = ComprobantePago.objects.select_for_update().select_related(
            'mensualidad__alumno', 'pago',
        ).prefetch_related('mensualidades__alumno').get(pk=comprobante_id)
    except ComprobantePago.DoesNotExist:
        raise ComprobanteNoEncontrado()
    if usuario is not None and not comprobante_en_sede_permitida(usuario, comprobante):
        raise ComprobanteNoEncontrado()
    if comprobante.estatus != 'pendiente':
        raise ComprobanteYaProcesado(
            comprobante.estatus,
            pago_id=comprobante.pago_id,
            operacion_uuid=comprobante.pago.operacion_uuid if comprobante.pago_id else None,
        )
    mensualidades = comprobante.mensualidades_incluidas()
    if not {m.alumno_id for m in mensualidades}.issubset(set(alumno_ids)):
        raise ComprobanteDeOtroAlumno()
    if mensualidad_ids is not None:
        faltantes = sorted(
            {m.id for m in mensualidades} - {int(mid) for mid in mensualidad_ids}
        )
        if faltantes:
            raise ComprobanteConMensualidadesFaltantes(faltantes)
    return comprobante


def aprobar_comprobante_en_caja(comprobante, pagos_creados, usuario):
    """
    Marca aprobado el comprobante (ya bloqueado por
    ``bloquear_comprobante_para_caja``) con el pago que lo procesó. Corre en el
    MISMO atomic que crea los pagos: si el registro falla, el comprobante
    sigue pendiente. Copia referencia, método y banco de la primera línea
    bancaria (para mostrarlos en el portal y en la lista de revisión); los
    montos, la fecha y la tasa viven en el Pago, no se duplican aquí.
    """
    comprobante.estatus = 'aprobado'
    comprobante.pago = pagos_creados[0]
    comprobante.revisado_por = usuario if getattr(usuario, 'pk', None) else None
    comprobante.fecha_revision = timezone.now()
    comprobante.origen_resolucion = 'caja'
    linea_bancaria = next(
        (p for p in pagos_creados if p.metodo_pago not in _METODOS_EFECTIVO), None,
    )
    if linea_bancaria is not None:
        # '' → None: la UniqueConstraint de referencia trata NULL como distinto.
        comprobante.referencia_bancaria = linea_bancaria.referencia or None
        comprobante.metodo_pago = linea_bancaria.metodo_pago
        comprobante.banco_receptor_id = linea_bancaria.banco_receptor_id
    comprobante.save()
    return comprobante


def advertencias_hash(comprobante):
    """Chequeo de solo lectura: ¿el mismo archivo ya fue aprobado antes?"""
    if not comprobante.hash_archivo:
        return []
    dup_hash = ComprobantePago.objects.filter(
        hash_archivo=comprobante.hash_archivo,
        estatus='aprobado',
    ).exclude(pk=comprobante.pk).select_related('mensualidad').first()
    if not dup_hash:
        return []
    return [
        f"ALERTA: El archivo de este comprobante es idéntico al del "
        f"comprobante #{dup_hash.pk} que ya fue aprobado "
        f"({dup_hash.mensualidad.get_mes_display()} {dup_hash.mensualidad.anio}). "
        "Podría ser el mismo documento presentado dos veces."
    ]


def advertencia_mensualidad_saldada(comprobante):
    """
    Un comprobante pendiente cuya mensualidad ya quedó saldada por otra vía
    (pago en caja sin enlazar el comprobante, saldo a favor, ajuste manual):
    el portal solo bloquea subir comprobantes de mensualidades ya pagadas, no
    que se paguen después. No se resuelve solo porque no se puede saber si el
    archivo respalda ese pago o es un pago adicional; se avisa al revisor.
    """
    from cobranza.deudas import saldo_deuda
    if comprobante.estatus != 'pendiente':
        return []
    advertencias = []
    for mensualidad in comprobante.mensualidades_incluidas():
        if saldo_deuda(mensualidad) > 0:
            continue
        fecha = (
            f' el {timezone.localtime(mensualidad.fecha_pago):%d/%m/%Y}'
            if mensualidad.fecha_pago else ''
        )
        advertencias.append(
            f'{mensualidad.get_mes_display()} {mensualidad.anio} de '
            f'{mensualidad.alumno.nombre} {mensualidad.alumno.apellido} ya está '
            f'saldada por un pago registrado{fecha} sin enlazar este comprobante. '
            'Verifica si el archivo corresponde a ese pago antes de procesarlo.'
        )
    return advertencias


def resolver_comprobante(comprobante_id, usuario, observaciones='', motivo_rechazo=None):
    """
    Rechaza un comprobante pendiente (panel). Aprobar se hace registrando el
    pago en caja: ver ``bloquear_comprobante_para_caja`` /
    ``aprobar_comprobante_en_caja``.

    ``motivo_rechazo`` (MotivoRechazo) y/o ``observaciones``: el texto que ve el
    representante es el del motivo + el detalle. Guarda quién y cuándo revisó.
    Lanza ``ComprobanteNoEncontrado`` / ``ComprobanteYaProcesado``.
    """
    with transaction.atomic():
        # select_for_update() + re-chequeo de estatus: evita que un rechazo
        # pise un pago que caja está registrando en paralelo.
        try:
            comprobante = ComprobantePago.objects.select_for_update().select_related(
                'mensualidad__alumno'
            ).get(id=comprobante_id)
        except ComprobantePago.DoesNotExist:
            raise ComprobanteNoEncontrado()

        if comprobante.estatus != 'pendiente':
            raise ComprobanteYaProcesado(comprobante.estatus)

        if motivo_rechazo is not None:
            detalle = (observaciones or '').strip()
            observaciones = motivo_rechazo.texto + (f'\n{detalle}' if detalle else '')
            comprobante.motivo_rechazo = motivo_rechazo

        comprobante.estatus = 'rechazado'
        comprobante.observaciones = observaciones
        comprobante.origen_resolucion = 'rechazo'
        comprobante.revisado_por = usuario if getattr(usuario, 'pk', None) else None
        comprobante.fecha_revision = timezone.now()
        comprobante.save()

    return comprobante


def _es_sufijo_referencia_valido(ref_a, ref_b, min_len=6):
    """True si dos referencias distintas coinciden por sufijo exacto >= min_len."""
    if not ref_a or not ref_b or ref_a == ref_b:
        return False
    corta, larga = (ref_a, ref_b) if len(ref_a) < len(ref_b) else (ref_b, ref_a)
    if len(corta) < min_len:
        return False
    return larga.endswith(corta)


def _evaluar_operacion_para_comprobante(comprobante, filas_pago, mensualidades_comp):
    """
    Construye el dict serializable de una operación de Pago (agrupada por
    ``operacion_uuid``) evaluando su compatibilidad con ``comprobante``.
    """
    from cobranza.models import AplicacionPago
    from pagos_comunes.referencias import normalizar_referencia

    filas = sorted(filas_pago, key=lambda p: p.id)
    principal = filas[0]
    op_uuid = principal.operacion_uuid

    mens_ids_comp = {m.id for m in mensualidades_comp}
    alumno_ids_comp = {m.alumno_id for m in mensualidades_comp}
    rep_ids_comp = {m.alumno.representante_id for m in mensualidades_comp}

    anulada = any(p.estatus == 'anulado' or p.anulado_en is not None for p in filas)

    # Mensualidades cubiertas por la operación (cualquier fila comparte el M2M).
    mens_cubiertas = {}
    for p in filas:
        for m in p.mensualidades_pagadas.all():
            mens_cubiertas[m.id] = m
    mens_ids_op = set(mens_cubiertas.keys())
    rep_ids_op = {p.alumno.representante_id for p in filas}
    rep_ids_op |= {m.alumno.representante_id for m in mens_cubiertas.values()}

    diferencias = []
    if anulada:
        diferencias.append('La operación de pago está anulada.')
    if not rep_ids_comp.issubset(rep_ids_op):
        diferencias.append('El representante de la operación no coincide con el del comprobante.')
    faltantes = sorted(mens_ids_comp - mens_ids_op)
    if faltantes:
        diferencias.append(
            f'La operación no cubre {len(faltantes)} de las mensualidades del comprobante.'
        )

    # Referencia bancaria del comprobante (si es legado y tiene referencia).
    ref_comp = normalizar_referencia(comprobante.referencia_bancaria)
    lineas_bancarias = [p for p in filas if p.metodo_pago not in _METODOS_EFECTIVO]
    coincide_referencia = False
    referencia_linea_sufijo = None
    if ref_comp:
        for linea in lineas_bancarias:
            if comprobante.metodo_pago and linea.metodo_pago != comprobante.metodo_pago:
                continue
            if (
                comprobante.banco_receptor_id
                and linea.banco_receptor_id != comprobante.banco_receptor_id
            ):
                continue
            ref_linea = normalizar_referencia(linea.referencia)
            if ref_linea == ref_comp:
                coincide_referencia = True
                break
            if not referencia_linea_sufijo and _es_sufijo_referencia_valido(ref_comp, ref_linea):
                referencia_linea_sufijo = ref_linea
        if not coincide_referencia and not referencia_linea_sufijo:
            diferencias.append(
                f'La referencia del comprobante ({ref_comp}) no coincide con ninguna línea '
                'bancaria de esta operación.'
            )

    # Otro comprobante activo ya enlazado a alguna fila de esta operación.
    otro_comp = (
        ComprobantePago.objects.filter(
            pago_id__in=[p.id for p in filas],
            estatus__in=['pendiente', 'aprobado'],
        )
        .exclude(pk=comprobante.pk)
        .first()
    )
    if otro_comp:
        diferencias.append(
            f'Esta operación ya está vinculada al comprobante #{otro_comp.id}.'
        )

    # Aplicaciones contables de la operación.
    aplicaciones_qs = (
        AplicacionPago.objects.select_related('content_type')
        .filter(pago_id__in=[p.id for p in filas], anulada_en__isnull=True)
        .order_by('id')
    )
    aplicaciones = [
        {
            'id': app.id,
            'tipo': app.content_type.model if app.content_type_id else '',
            'objeto_id': app.object_id,
            'monto_abonado_usd': str(Decimal(app.monto_abonado_usd).quantize(Decimal('0.01'))),
            'monto_ajuste_usd': str(Decimal(app.monto_ajuste_usd).quantize(Decimal('0.01'))),
        }
        for app in aplicaciones_qs
    ]

    diferencias_duras = list(diferencias)
    requiere_confirmacion_referencia = bool(
        ref_comp and not coincide_referencia and referencia_linea_sufijo and not diferencias_duras
    )
    if requiere_confirmacion_referencia:
        corta_len = min(len(ref_comp), len(referencia_linea_sufijo))
        diferencias.append(
            f'Coincidencia parcial de referencia: {ref_comp} vs. {referencia_linea_sufijo} '
            f'(últimos {corta_len} dígitos). Requiere confirmación manual y nota de auditoría.'
        )

    total_usd = sum((p.monto_usd for p in filas), Decimal('0.00'))
    total_ves = sum((p.monto_ves for p in filas), Decimal('0.00'))

    return {
        'operacion_uuid': str(op_uuid),
        'pago_id': principal.id,
        'factura_id': principal.factura_id,
        'fecha_pago': principal.fecha_pago,
        'estatus': 'anulado' if anulada else principal.estatus,
        'anulado': anulada,
        'total_usd': str(total_usd.quantize(Decimal('0.01'))),
        'total_ves': str(total_ves.quantize(Decimal('0.01'))),
        'total_lineas': len(filas),
        'lineas': [
            {
                'id': p.id,
                'factura_id': p.factura_id,
                'metodo_pago': p.metodo_pago,
                'banco_receptor_id': p.banco_receptor_id,
                'banco_receptor_nombre': p.banco_receptor.nombre if p.banco_receptor_id else None,
                'referencia': p.referencia or '',
                'monto_usd': str(Decimal(p.monto_usd).quantize(Decimal('0.01'))),
                'monto_ves': str(Decimal(p.monto_ves).quantize(Decimal('0.01'))),
            }
            for p in filas
        ],
        'mensualidades': [
            {
                'id': m.id,
                'mes': m.mes,
                'mes_nombre': m.get_mes_display(),
                'anio': m.anio,
                'alumno_id': m.alumno_id,
                'alumno': f'{m.alumno.nombre} {m.alumno.apellido}',
            }
            for m in sorted(mens_cubiertas.values(), key=lambda x: (x.anio, x.mes, x.alumno_id))
        ],
        'aplicaciones': aplicaciones,
        'cubre_todas_mensualidades': len(faltantes) == 0,
        'cubre_todos_alumnos': alumno_ids_comp.issubset(
            {p.alumno_id for p in filas} | {m.alumno_id for m in mens_cubiertas.values()}
        ),
        'coincide_referencia': coincide_referencia,
        'referencia_linea_sufijo': referencia_linea_sufijo,
        'requiere_confirmacion_referencia': requiere_confirmacion_referencia,
        'permite_vinculo_confirmado': requiere_confirmacion_referencia,
        'vinculado_a_otro_comprobante_id': otro_comp.id if otro_comp else None,
        'compatible': len(diferencias) == 0,
        'diferencias': diferencias,
    }


def buscar_operaciones_compatibles(comprobante, usuario, query=''):
    """
    Busca operaciones de ``cobranza.Pago`` (agrupadas por ``operacion_uuid``)
    dentro del alcance de sede del usuario que podrían corresponder a
    ``comprobante``.
    """
    from cobranza.models import Pago
    from cobranza.permissions import filtrar_por_sede
    from pagos_comunes.referencias import normalizar_referencia

    mensualidades_comp = comprobante.mensualidades_incluidas()
    mens_ids = [m.id for m in mensualidades_comp]
    rep_ids = list({m.alumno.representante_id for m in mensualidades_comp})

    q_limpia = (query or '').strip()
    ref_norm = normalizar_referencia(q_limpia)
    ref_comp = normalizar_referencia(comprobante.referencia_bancaria)

    base_qs = filtrar_por_sede(
        usuario,
        Pago.objects.select_related('alumno__representante', 'banco_receptor').prefetch_related(
            'mensualidades_pagadas__alumno'
        ),
        campo='sede',
    )

    filtro = Q(mensualidades_pagadas__id__in=mens_ids)
    if ref_comp:
        filtro |= Q(referencia__iexact=ref_comp)
    if q_limpia:
        filtro |= (
            Q(referencia__iexact=ref_norm)
            | Q(referencia__icontains=q_limpia)
            | Q(factura_id__icontains=q_limpia)
        )
    elif rep_ids:
        filtro |= Q(alumno__representante_id__in=rep_ids)

    uuids = list(
        base_qs.filter(filtro).values_list('operacion_uuid', flat=True).distinct()[:40]
    )
    if not uuids:
        return {
            'operaciones': [],
            'coincidencias_compatibles': 0,
            'es_ambigua': False,
        }

    # Cargar TODAS las filas de cada operación candidata (dentro del alcance de sede).
    filas_qs = base_qs.filter(operacion_uuid__in=uuids).order_by('-fecha_pago', 'id')
    por_operacion = {}
    for p in filas_qs:
        por_operacion.setdefault(p.operacion_uuid, []).append(p)

    operaciones = [
        _evaluar_operacion_para_comprobante(comprobante, filas, mensualidades_comp)
        for filas in por_operacion.values()
    ]
    # Orden: compatibles primero, luego por referencia coincidente y más recientes.
    operaciones.sort(
        key=lambda op: (
            not op['compatible'],
            not op['coincide_referencia'],
            op['anulado'],
            -(op['fecha_pago'].timestamp() if op['fecha_pago'] else 0),
        )
    )
    compatibles = sum(1 for op in operaciones if op['compatible'])
    return {
        'operaciones': operaciones,
        'coincidencias_compatibles': compatibles,
        'es_ambigua': compatibles > 1,
    }


def vincular_comprobante_a_pago_existente(
    comprobante_id,
    pago_id,
    usuario,
    observaciones='',
    canal_evidencia='portal',
    confirmar_referencia_parcial=False,
):
    """
    Vincula un ``ComprobantePago`` pendiente a una operación de ``cobranza.Pago``
    ya registrada, sin crear pagos, movimientos, aplicaciones, cambios de saldo
    ni correlativos nuevos.

    Devuelve ``(comprobante, pago_principal, idempotente)``.
    """
    from cobranza.models import Pago
    from cobranza.permissions import filtrar_por_sede
    from pagos_comunes.referencias import normalizar_referencia
    from usuarios.models import LogAuditoria

    if canal_evidencia not in ('portal', 'correo'):
        canal_evidencia = 'portal'

    with transaction.atomic():
        try:
            comprobante = (
                ComprobantePago.objects.select_for_update()
                .select_related('mensualidad__alumno__representante', 'pago')
                .prefetch_related('mensualidades__alumno__representante')
                .get(pk=comprobante_id)
            )
        except ComprobantePago.DoesNotExist:
            raise ComprobanteNoEncontrado()

        if not comprobante_en_sede_permitida(usuario, comprobante):
            raise ComprobanteNoEncontrado()

        pago_objetivo = (
            filtrar_por_sede(
                usuario,
                Pago.objects.select_for_update().select_related('alumno__representante'),
                campo='sede',
            )
            .filter(pk=pago_id)
            .first()
        )
        if pago_objetivo is None:
            raise OperacionPagoNoEncontrada()

        filas = list(
            Pago.objects.select_for_update()
            .select_related('alumno__representante', 'banco_receptor')
            .prefetch_related('mensualidades_pagadas__alumno')
            .filter(operacion_uuid=pago_objetivo.operacion_uuid)
            .order_by('id')
        )
        principal = filas[0]

        # Idempotencia: reintento sobre el mismo comprobante ya vinculado a la
        # misma operación => devolver 200 sin repetir efectos ni avisos.
        if (
            comprobante.estatus == 'aprobado'
            and comprobante.pago_id
            and comprobante.pago.operacion_uuid == principal.operacion_uuid
        ):
            return comprobante, principal, True

        if comprobante.estatus != 'pendiente':
            raise ComprobanteYaProcesado(
                comprobante.estatus,
                pago_id=comprobante.pago_id,
                operacion_uuid=comprobante.pago.operacion_uuid if comprobante.pago_id else None,
            )

        mensualidades_comp = comprobante.mensualidades_incluidas()
        eval_op = _evaluar_operacion_para_comprobante(comprobante, filas, mensualidades_comp)
        obs_limpia = (observaciones or '').strip()
        vinculo_por_sufijo = False
        if not eval_op['compatible']:
            if eval_op.get('requiere_confirmacion_referencia'):
                if not confirmar_referencia_parcial or not obs_limpia:
                    raise OperacionPagoIncompatible(
                        'La referencia coincide parcialmente por sufijo. Marca la confirmación '
                        'manual y escribe una nota interna de auditoría para vincular.',
                        codigo='confirmacion_referencia_requerida',
                        detalles={'diferencias': eval_op['diferencias']},
                    )
                vinculo_por_sufijo = True
            else:
                raise OperacionPagoIncompatible(
                    ' '.join(eval_op['diferencias']),
                    codigo='operacion_anulada' if eval_op['anulado'] else 'operacion_incompatible',
                    detalles={'diferencias': eval_op['diferencias']},
                )

        linea_bancaria = next(
            (p for p in filas if p.metodo_pago not in _METODOS_EFECTIVO), None,
        )
        # Si el comprobante no tenía referencia/banco/método, copiarlos desde
        # la línea bancaria SOLO si no colisiona con otro comprobante activo.
        if linea_bancaria is not None and not comprobante.referencia_bancaria:
            ref_linea = normalizar_referencia(linea_bancaria.referencia) or None
            if ref_linea:
                colision = ComprobantePago.objects.filter(
                    referencia_bancaria=ref_linea,
                    metodo_pago=linea_bancaria.metodo_pago,
                    banco_receptor_id=linea_bancaria.banco_receptor_id,
                    estatus__in=['pendiente', 'aprobado'],
                ).exclude(pk=comprobante.pk).exists()
                if not colision:
                    comprobante.referencia_bancaria = ref_linea
                    comprobante.metodo_pago = linea_bancaria.metodo_pago
                    comprobante.banco_receptor_id = linea_bancaria.banco_receptor_id
        elif linea_bancaria is not None:
            comprobante.referencia_bancaria = normalizar_referencia(comprobante.referencia_bancaria)

        comprobante.estatus = 'aprobado'
        comprobante.pago = principal
        comprobante.revisado_por = usuario if getattr(usuario, 'pk', None) else None
        comprobante.fecha_revision = timezone.now()
        comprobante.origen_resolucion = 'vinculacion_previa'
        comprobante.canal_evidencia = canal_evidencia
        if obs_limpia:
            comprobante.observaciones = (
                f'{comprobante.observaciones}\n{obs_limpia}'
                if comprobante.observaciones
                else obs_limpia
            )
        try:
            comprobante.save()
        except IntegrityError:
            raise OperacionPagoIncompatible(
                'No se pudo vincular porque la referencia ya está reservada por otro comprobante activo.',
                codigo='conflicto_referencia_comprobante',
            )

        LogAuditoria.objects.create(
            usuario=usuario,
            accion='VINCULACION_COMPROBANTE_PAGO_EXISTENTE',
            modulo='COBRANZA',
            detalles={
                'comprobante_portal_id': comprobante.id,
                'pago_id': principal.id,
                'factura_id': principal.factura_id,
                'operacion_uuid': str(principal.operacion_uuid),
                'canal_evidencia': canal_evidencia,
                'observaciones': obs_limpia,
                'mensualidad_ids': [m.id for m in mensualidades_comp],
                'referencia': comprobante.referencia_bancaria,
                'confirmacion_referencia_parcial': vinculo_por_sufijo,
                'referencia_pago': eval_op.get('referencia_linea_sufijo') if vinculo_por_sufijo else None,
            },
        )

    return comprobante, principal, False


def crear_aviso_comprobante(comprobante):
    """Crea el AvisoPortal (bandeja del portal) del comprobante resuelto con el
    texto de PlantillaAviso. Síncrono: es una sola fila y no depende de Celery.
    Devuelve el aviso, o None si el representante no tiene usuario de portal."""
    from notificaciones.plantillas_aviso import renderizar_aviso, valores_comprobante
    from notificaciones.services import _usuario_portal_de

    if comprobante.estatus not in ('aprobado', 'rechazado'):
        return None
    usuario_portal = _usuario_portal_de(comprobante.mensualidad.alumno.representante)
    if not usuario_portal:
        return None
    clave = f'comprobante_{comprobante.estatus}'
    titulo, cuerpo = renderizar_aviso(clave, valores_comprobante(comprobante))
    return AvisoPortal.objects.create(
        usuario_portal=usuario_portal, tipo=clave,
        titulo=titulo[:255], cuerpo=cuerpo, url='/portal',
    )


def notificar_comprobante_resuelto(comprobante):
    """
    Avisos al representante tras rechazar (panel) o aprobar (caja) su
    comprobante. Best-effort y FUERA del atomic de dinero: el aviso de bandeja
    se crea aquí mismo y el push (y el email, si fue rechazado) se encola; si
    algo falla, la revisión ya quedó en BD y solo se registra el error (mismo
    criterio que notificar_pago_aprobado). Al aprobar NO manda correo: caja ya
    envía el de "pago confirmado" con el recibo.
    """
    try:
        crear_aviso_comprobante(comprobante)
    except Exception as exc:
        logger.error(
            'Comprobante #%s %s pero no se pudo crear el aviso del portal: %s',
            comprobante.id, comprobante.estatus, exc,
        )
    try:
        from notificaciones.tasks import task_notificar_comprobante_resuelto
        task_notificar_comprobante_resuelto.delay(comprobante.id)
    except Exception as exc:
        logger.error(
            'Comprobante #%s %s pero falló el encolado del push/email al '
            'representante: %s', comprobante.id, comprobante.estatus, exc,
        )
