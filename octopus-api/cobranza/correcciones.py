"""
Módulo "Corrección de Pagos".

Tres flujos de negocio relacionados pero distintos:

- Función A (corregir_pago): un pago ya existente se registró con datos
  incorrectos (ej. método de pago equivocado). Se corrige IN-PLACE — no se
  anula ni se recrea. `HistoricalRecords` (Pago.history) ya deja constancia
  de quién/cuándo/qué cambió, así que no hace falta ningún campo nuevo de
  enlace ni de auditoría manual.

- Función B (cargar_pago_retroactivo): el dinero se recibió en el pasado
  (ej. marzo) pero se está cargando al sistema hoy. Se crea un Pago nuevo
  con `fecha_pago` explícito igual a la fecha real en que se recibió el
  dinero, reutilizando la misma lógica de cálculo que ya usa
  RegistrarPagoView (tasa BCV vigente al momento de la carga, no un
  histórico de tasas).

- Función C (anular_pago): el pago nunca debió contarse (reverso bancario,
  error de caja, duplicado). Marca `estatus='anulado'` — no se borra el
  registro (auditoría) — y revierte a "pendiente" cada mensualidad/cuota
  que este pago había marcado como pagada, para que vuelva a aparecer como
  deuda real. Libera también el número de referencia (la unique constraint
  de Pago solo aplica a estatus completado/en_revision).

Las tres comparten dos guardas:
  - No se puede tocar un período ya cerrado y validado por el director
    (fecha_en_cierre_validado).
  - Requieren un `motivo` explícito que se antepone a `observaciones`.
"""
import re
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import CierreCaja, CuotaSolvencia, Pago, TasaCambio
from .solvencia import periodo_activo

CAMPOS_EDITABLES_CORRECCION = ('metodo_pago', 'referencia', 'numero_lote', 'banco_receptor')

# Campos de monto: requieren rol admin/director/sistemas (chequeado en la vista
# vía IsSystemAdminOrDirector) y solo se pueden tocar si el pago está ligado a
# lo sumo a UNA "cuota" en total, contando las 4 M2M — ver `elegibilidad_monto()`.
CAMPOS_EDITABLES_CORRECCION_MONTO = ('monto_usd', 'cuota_monto_pagado', 'cuota_monto_usd', 'cuotas')


def fecha_en_cierre_validado(usuario, fecha):
    """
    True si `fecha` (un datetime) cae dentro del rango cubierto por algún
    CierreCaja de `usuario` que ya fue validado por el director.

    El rango cubierto por un cierre va desde el fecha_cierre del cierre
    INMEDIATAMENTE ANTERIOR de ese mismo usuario (exclusivo) hasta su propio
    fecha_cierre (inclusive). Si es el primer cierre del usuario, el rango
    arranca al inicio del día calendario (hora local) de ese cierre —
    mismo criterio que usa CierreCaja.save() (ver models.py línea ~517).
    """
    if timezone.is_naive(fecha):
        fecha = timezone.make_aware(fecha)

    cierres = list(
        CierreCaja.objects.filter(usuario_cierre=usuario).order_by('fecha_cierre')
    )

    anterior = None
    for cierre in cierres:
        fin_rango = cierre.fecha_cierre
        if anterior is not None:
            inicio_rango = anterior.fecha_cierre
        else:
            inicio_rango = timezone.localtime(fin_rango).replace(
                hour=0, minute=0, second=0, microsecond=0
            )

        if cierre.validado_por_director and inicio_rango < fecha <= fin_rango:
            return True

        anterior = cierre

    return False


def fecha_dentro_periodo_activo(fecha):
    """
    Verifica que `fecha` no sea posterior al fin del período escolar activo
    (ConfiguracionSistema.periodo_escolar_activo, ej. "2025-2026" -> hasta el
    31-ago-2026). Devuelve (bool, mensaje_error|None).

    Sin límite inferior a propósito: los representantes suelen transferir
    por adelantado, antes de que arranque el período (ej. pagan en julio lo
    que corresponde a septiembre), y esos pagos deben poder cargarse igual.
    """
    periodo = periodo_activo()
    if not periodo:
        return False, (
            "No hay un período escolar activo configurado "
            "(ConfiguracionSistema.periodo_escolar_activo). Configúrelo antes de "
            "cargar pagos retroactivos."
        )

    match = re.search(r'(\d{4})-(\d{4})', periodo)
    if not match:
        return False, f"El período escolar activo ('{periodo}') tiene un formato inválido."

    anio_fin = int(match.group(2))
    fin = timezone.datetime(anio_fin, 8, 31).date()

    fecha_cmp = fecha.date() if hasattr(fecha, 'date') else fecha
    if fecha_cmp > fin:
        return False, (
            f"La fecha del pago retroactivo ({fecha_cmp}) es posterior al fin del período "
            f"escolar activo vigente ({fin})."
        )

    return True, None


TIPOS_CUOTA_ABONO_PARCIAL = ('solvencia', 'mensualidad', 'proyecto_inversion', 'inscripcion')
# Ningún tipo es todo-o-nada desde que CuotaInscripcion tiene monto_pagado.
TIPOS_CUOTA_TODO_O_NADA = ()


def elegibilidad_monto(pago: Pago) -> dict:
    """
    Determina si `pago` puede tener su monto corregido (y, si aplica, el
    abono de la cuota que tenga ligada). Solo se permite cuando el pago está
    ligado a lo SUMO a UNA "cuota" en total, contando las 4 M2M
    (CuotaSolvencia, Mensualidad, CuotaProyectoInversion, CuotaInscripcion)
    — ninguna de ellas guarda cuánto aportó CADA pago (M2M sin monto por
    pago, ver CuotaSolvencia.pagos), así que no hay forma segura de repartir
    un cambio de monto entre varias, sin importar si son del mismo tipo o no.

    CuotaInscripcion ya tiene `monto_pagado` (abono parcial), igual que las
    demás, así que su abono también es editable.

    Devuelve {'editable': bool, 'razon': str|None, 'cuota': dict|None}, donde
    'cuota' es {'tipo': 'solvencia'|'mensualidad'|'proyecto_inversion'|'inscripcion',
    'obj': <instancia>} o None si el pago no está ligado a ninguna.
    """
    if hasattr(pago, 'recargo_convenio_liquidado'):
        return {
            'editable': False,
            'razon': 'El pago liquida una penalidad de convenio. Anúlelo y registre el pago correcto para conservar la auditoría.',
            'cuota': None, 'cuotas': [],
        }
    buckets = (
        ('solvencia', list(pago.cuotas_solvencia_pagadas.all())),
        ('mensualidad', list(pago.mensualidades_pagadas.all())),
        ('proyecto_inversion', list(pago.proyectos_inversion_pagados.all())),
        ('inscripcion', list(pago.cuotas_inscripcion_pagadas.all())),
    )
    cuotas = [{'tipo': tipo, 'obj': obj} for tipo, objs in buckets for obj in objs]

    if len(cuotas) > 1:
        # El monto del pago no se toca (no hay forma de repartir el cambio),
        # pero cada cuota ligada se puede corregir por separado: quien corrige
        # indica el valor final de cada una (ver `cambios['cuotas']`).
        return {
            'editable': False,
            'razon': (
                'Este pago está ligado a varias cuotas — no se puede determinar con '
                'certeza cuánto corresponde a cada una, así que el monto del pago no '
                'se modifica. Sí puedes ajustar cada cuota por separado.'
            ),
            'cuota': None,
            'cuotas': cuotas,
        }

    if cuotas:
        return {'editable': True, 'razon': None, 'cuota': cuotas[0], 'cuotas': cuotas}

    return {'editable': True, 'razon': None, 'cuota': None, 'cuotas': []}


def _ajustar_cuota(cuota, tipo, total_nuevo, abono_nuevo):
    """
    Aplica a `cuota` un nuevo monto total (`total_nuevo`) y/o un nuevo abono
    absoluto (`abono_nuevo`); cualquiera puede ser None (sin cambio). Lo
    abonado se conserva si solo cambia el total, y la diferencia queda como
    deuda.
    """
    if total_nuevo is not None and total_nuevo <= 0:
        raise ValidationError({'cuota_monto_usd': 'El monto total de la cuota debe ser mayor a 0.'})
    total = total_nuevo if total_nuevo is not None else cuota.monto_usd
    if abono_nuevo is None:
        if cuota.pagado and cuota.monto_pagado <= 0:
            # Fila legada: marcada pagada sin abono registrado — se conserva
            # lo cobrado (el monto anterior) para que, si el total sube, quede
            # el saldo pendiente en vez de asumir pago completo.
            abono_nuevo = cuota.monto_usd
        else:
            abono_nuevo = cuota.monto_pagado
    if abono_nuevo < 0 or abono_nuevo > total:
        raise ValidationError({
            'cuota_monto_pagado': (
                f'El monto pagado de la cuota debe estar entre 0 y '
                f'{total} (monto total de la cuota).'
            )
        })
    if total_nuevo is not None:
        # Override manual: propagar_monto_global() no debe pisarlo luego.
        # CuotaSolvencia no tiene el flag (su monto ya es siempre por alumno).
        cuota.monto_usd = total_nuevo
        if hasattr(cuota, 'monto_personalizado'):
            cuota.monto_personalizado = True
    if tipo in ('mensualidad', 'inscripcion'):
        # Mensualidad/CuotaInscripcion.save() interpretan pagado=True con
        # monto_pagado < monto_usd como "se pagó por el total" y suben
        # monto_pagado en vez de bajarlo. Hay que resetear `pagado` a mano
        # para que save() derive el estado real del monto_pagado corregido.
        cuota.pagado = False
    cuota.monto_pagado = abono_nuevo
    cuota.save()


@transaction.atomic
def corregir_pago(pago: Pago, cambios: dict, usuario, motivo: str) -> Pago:
    """
    Función A: edición in-place de un pago ya existente. Además de
    metodo_pago/referencia/numero_lote/banco_receptor/observaciones, permite
    corregir monto_usd y, si aplica, el abono (monto_pagado absoluto) de la
    cuota ligada al pago — ver `elegibilidad_monto()` para las restricciones.

    El chequeo de ROL para los campos de monto (admin/director/sistemas) es
    responsabilidad del caller (CorregirPagoView) vía IsSystemAdminOrDirector,
    no de esta función.
    """
    # Comparte el candado con la imputación de penalidades: no se puede
    # validar un pago libre y cambiarle el importe después de imputarlo.
    pago = Pago.objects.select_for_update().get(pk=pago.pk)
    if pago.estatus == 'anulado':
        raise ValidationError({
            'estatus': "No se puede corregir un pago anulado."
        })

    if fecha_en_cierre_validado(pago.usuario_receptor, pago.fecha_pago):
        raise ValidationError({
            'fecha_pago': (
                "No se puede corregir este pago: su fecha cae dentro de un cierre "
                "de caja ya validado por el director."
            )
        })

    for campo in CAMPOS_EDITABLES_CORRECCION:
        if campo in cambios:
            setattr(pago, campo, cambios[campo])

    monto_usd_nuevo = cambios.get('monto_usd')
    cuota_monto_pagado_nuevo = cambios.get('cuota_monto_pagado')
    cuota_monto_usd_nuevo = cambios.get('cuota_monto_usd')
    cuota_afectada = None

    if (monto_usd_nuevo is not None or cuota_monto_pagado_nuevo is not None
            or cuota_monto_usd_nuevo is not None):
        info = elegibilidad_monto(pago)
        if not info['editable']:
            raise ValidationError({'monto_usd': info['razon']})
        cuota_info = info['cuota']
        cuota_afectada = cuota_info['obj'] if cuota_info else None

        if cuota_monto_pagado_nuevo is not None:
            if cuota_afectada is None:
                raise ValidationError({
                    'cuota_monto_pagado': 'Este pago no está ligado a ninguna cuota con abono editable.'
                })
        if cuota_monto_usd_nuevo is not None:
            if cuota_afectada is None:
                raise ValidationError({
                    'cuota_monto_usd': 'Este pago no está ligado a ninguna cuota cuyo monto se pueda ajustar.'
                })
            if cuota_monto_usd_nuevo <= 0:
                raise ValidationError({'cuota_monto_usd': 'El monto total de la cuota debe ser mayor a 0.'})
    if monto_usd_nuevo is not None:
        if monto_usd_nuevo <= 0:
            raise ValidationError({'monto_usd': 'El monto debe ser mayor a 0.'})
        pago.monto_usd = monto_usd_nuevo
        # Se conserva la tasa original del pago: corregir un error de
        # digitación no debe re-expresar el pago a la tasa de hoy.
        pago.monto_ves = (monto_usd_nuevo * pago.tasa_aplicada).quantize(Decimal('0.01'))

    if cuota_monto_pagado_nuevo is not None or cuota_monto_usd_nuevo is not None:
        _ajustar_cuota(
            cuota_afectada, cuota_info['tipo'], cuota_monto_usd_nuevo, cuota_monto_pagado_nuevo
        )

    # Pago ligado a varias cuotas: cada una se corrige por separado con los
    # valores finales que indica quien corrige (no se infiere ningún reparto).
    cuotas_nuevas = cambios.get('cuotas')
    if cuotas_nuevas:
        ligadas = {(c['tipo'], c['obj'].id): c['obj'] for c in elegibilidad_monto(pago)['cuotas']}
        for item in cuotas_nuevas:
            cuota = ligadas.get((item['tipo'], item['id']))
            if cuota is None:
                raise ValidationError({'cuotas': 'Una de las cuotas indicadas no está ligada a este pago.'})
            _ajustar_cuota(
                cuota, item['tipo'], item.get('cuota_monto_usd'), item.get('cuota_monto_pagado')
            )

    # Se antepone el motivo a las observaciones. Si vinieron observaciones
    # nuevas en `cambios`, esas son la base sobre la que se antepone el
    # motivo; si no, se conserva lo que ya tenía el pago.
    observaciones_base = cambios.get('observaciones', pago.observaciones)
    pago.observaciones = f"[CORRECCIÓN] {motivo}\n{observaciones_base or ''}"

    pago.full_clean()
    pago.save()
    return pago


def cargar_pago_retroactivo(datos: dict, usuario, motivo: str) -> Pago:
    """
    Función B: registra un pago cuyo dinero se recibió en el pasado, con
    `fecha_pago` igual a la fecha real de recepción (no la fecha de hoy).

    `datos` ya viene validado/resuelto por PagoRetroactivoSerializer:
    alumno (instancia), metodo_pago, concepto, monto_usd y/o monto_ves,
    tasa_aplicada (opcional — ver más abajo), banco_receptor (instancia u
    None), referencia, numero_lote, observaciones, representante_documento,
    representante_nombre, fecha_pago (datetime).

    Tasa: si `datos['tasa_aplicada']` viene (tasa manual/histórica), SIEMPRE
    gana sobre el fallback. Si no viene, se mantiene el comportamiento
    original: TasaCambio.objects.latest('fecha') (tasa de hoy) — solo válido
    para métodos en divisas, ya que PagoRetroactivoSerializer exige la tasa
    explícita para métodos en bolívares.
    """
    fecha_pago = datos['fecha_pago']

    dentro_periodo, error_periodo = fecha_dentro_periodo_activo(fecha_pago)
    if not dentro_periodo:
        raise ValidationError({'fecha_pago': error_periodo})

    if fecha_en_cierre_validado(usuario, fecha_pago):
        raise ValidationError({
            'fecha_pago': (
                "No se puede cargar este pago: la fecha cae dentro de un cierre "
                "de caja ya validado por el director."
            )
        })

    tasa_manual = datos.get('tasa_aplicada')
    if tasa_manual is not None:
        tasa_valor = tasa_manual
    else:
        try:
            tasa_valor = TasaCambio.objects.latest('fecha').valor_bs
        except TasaCambio.DoesNotExist:
            raise ValidationError({'tasa': "No se ha registrado ninguna tasa de cambio."})

    # monto_ves/monto_usd se calculan ANTES de construir el Pago (igual que
    # en RegistrarPagoView): Pago.save() llama full_clean() -> clean() antes
    # de recalcular monto_ves/monto_usd, así que si se dejara en 0 la
    # validación de integridad de clean() lo rechazaría.
    monto_ves_dato = datos.get('monto_ves')
    if monto_ves_dato is not None:
        # Método en bolívares: el monto recibido YA es el de VES; se deriva
        # el equivalente USD con la tasa (manual, siempre presente en este
        # camino — ver PagoRetroactivoSerializer.validate).
        monto_ves_final = monto_ves_dato
        monto_usd_final = (monto_ves_dato / tasa_valor).quantize(Decimal('0.01'))
    else:
        # Método en divisas: el monto recibido es USD; se deriva el
        # equivalente VES con la tasa (manual si vino, si no la de hoy).
        monto_usd_final = datos['monto_usd']
        monto_ves_final = (monto_usd_final * tasa_valor).quantize(Decimal('0.01'))

    observaciones = f"[CARGA RETROACTIVA] {motivo}\n{datos.get('observaciones') or ''}"

    pago = Pago(
        alumno=datos['alumno'],
        usuario_receptor=usuario,
        banco_receptor=datos.get('banco_receptor'),
        metodo_pago=datos['metodo_pago'],
        concepto=datos.get('concepto') or 'mensualidad',
        monto_usd=monto_usd_final,
        tasa_aplicada=tasa_valor,
        monto_ves=monto_ves_final,
        fecha_pago=fecha_pago,
        referencia=datos.get('referencia') or '',
        numero_lote=datos.get('numero_lote') or '',
        observaciones=observaciones,
        representante_documento=datos.get('representante_documento') or '',
        representante_nombre=datos.get('representante_nombre') or '',
    )
    pago.save()
    return pago


def anular_pago(pago: Pago, usuario, motivo: str) -> Pago:
    """
    Función C: anula un pago existente y revierte a "pendiente" cada
    mensualidad/cuota que había marcado como pagada. No borra el registro
    (auditoría) — solo cambia estatus, y HistoricalRecords deja constancia.

    Para operaciones nuevas, AplicacionPago conserva el importe exacto por
    cuota y permite revertir una sola aplicación aunque existan abonos
    posteriores. Los registros históricos sin aplicaciones conservan la
    protección anterior cuando no se puede inferir una reversión segura.
    """
    if pago.estatus == 'anulado':
        raise ValidationError({'estatus': 'Este pago ya fue anulado anteriormente.'})

    # Las aplicaciones pertenecen al pago principal de una operación mixta.
    # Anular solo un método hermano no permite decidir qué deuda deshacer; se
    # bloquea antes de caer en el camino legado que podría resetear montos.
    pago_principal = Pago.objects.filter(operacion_uuid=pago.operacion_uuid).order_by('id').first()
    if pago_principal and pago_principal.id != pago.id and pago_principal.aplicaciones.filter(
        anulada_en__isnull=True
    ).exists():
        raise ValidationError({
            'estatus': (
                'Esta operación usa varios métodos de pago. Anule el pago principal '
                f'#{pago_principal.id} para revertir sus aplicaciones de deuda de forma segura.'
            )
        })

    # Cargo especial: la anulación es exacta solo si ningún OTRO pago vigente
    # abonó a la misma cuota (entonces todo su monto_pagado viene de este
    # pago y revertirlo a 0 es seguro). Con abonos de varios pagos no hay
    # snapshot por pago, así que se mantiene el bloqueo.
    aplicaciones_vigentes = list(pago.aplicaciones.filter(anulada_en__isnull=True))
    cuotas_proyecto = list(pago.proyectos_inversion_pagados.all())
    cuotas_compartidas = [
        c for c in cuotas_proyecto
        if c.pagos.exclude(id=pago.id).exclude(estatus='anulado').exists()
    ]
    if cuotas_compartidas and not aplicaciones_vigentes:
        raise ValidationError({
            'proyecto_inversion': (
                'No se puede anular automáticamente un pago vinculado a un cargo '
                'especial (los abonos son parciales y no se puede determinar con '
                'certeza cuánto restarle a la cuota). Contactar a Sistemas para un '
                'ajuste manual.'
            )
        })

    if fecha_en_cierre_validado(pago.usuario_receptor, pago.fecha_pago):
        raise ValidationError({
            'fecha_pago': (
                'No se puede anular este pago: su fecha cae dentro de un cierre '
                'de caja ya validado por el director.'
            )
        })

    with transaction.atomic():
        # Las operaciones nuevas conservan el importe exacto aplicado a cada
        # deuda. Revertirlas de forma granular evita que anular un abono de
        # $10 borre otro abono posterior de $10 sobre la misma mensualidad.
        if aplicaciones_vigentes:
            from .deudas import revertir_aplicaciones_pago
            from .ciclos import reabrir_ciclo_si_impago
            from .mora import sincronizar_estatus_alumno
            revertir_aplicaciones_pago(pago, timezone.now())
            alumnos_afectados = {}
            if pago.alumno_id:
                alumnos_afectados[pago.alumno_id] = pago.alumno
            for mensualidad in pago.mensualidades_pagadas.select_related('alumno'):
                mensualidad.refresh_from_db()
                if mensualidad.alumno_id:
                    alumnos_afectados[mensualidad.alumno_id] = mensualidad.alumno
                if not mensualidad.pagado:
                    reabrir_ciclo_si_impago(mensualidad)
            for cuota in pago.cuotas_inscripcion_pagadas.select_related('alumno'):
                if cuota.alumno_id:
                    alumnos_afectados[cuota.alumno_id] = cuota.alumno
            for cuota in pago.cuotas_solvencia_pagadas.select_related('alumno'):
                if cuota.alumno_id:
                    alumnos_afectados[cuota.alumno_id] = cuota.alumno
            for cuota in cuotas_proyecto:
                if cuota.representante_id:
                    for alu in cuota.representante.alumnos.filter(activo=True):
                        alumnos_afectados[alu.id] = alu
            pago.lineas_recargo.all().delete()
            pago.lineas_descuento.all().delete()
            pago.estatus = 'anulado'
            pago.anulado_en = timezone.now()
            pago.anulado_por = usuario
            pago.observaciones = f"[ANULACIÓN] {motivo}\n{pago.observaciones or ''}"
            pago.save()
            for alu in alumnos_afectados.values():
                sincronizar_estatus_alumno(alu)
            return pago

        # Mensualidad ahora deriva pagado/fecha_pago de monto_pagado (abono
        # parcial, ver Mensualidad.save()) — hay que revertir monto_pagado
        # también, si no la fila queda inconsistente (pagado=False pero
        # monto_pagado=monto_usd, con saldo aparente 0 para un cajero que
        # vuelva a mirar mensualidades_pendientes).
        # LIMITACIÓN CONOCIDA (igual categoría que proyecto_inversion más
        # arriba): si la mensualidad recibió abonos de VARIOS pagos distintos
        # (abono parcial en una transacción, completado en otra), anular
        # cualquiera de esos pagos resetea monto_pagado a 0 sin poder
        # distinguir cuánto correspondía a cada pago — no hay snapshot por
        # pago como sí existe para LineaRecargoPago. Ver NOTAS_TECNICAS.md.
        mensualidades_anuladas = list(pago.mensualidades_pagadas.select_related('alumno'))
        pago.mensualidades_pagadas.all().update(
            pagado=False, fecha_pago=None, monto_pagado=Decimal('0.00')
        )
        # El update masivo no dispara la señal de Cobranza Inteligente: se
        # reabre a mano el ciclo que el pago había cerrado.
        from .ciclos import reabrir_ciclo_si_impago
        for m in mensualidades_anuladas:
            m.pagado = False
            reabrir_ciclo_si_impago(m)
        # Misma limitación que mensualidades: si la cuota recibió abonos de
        # varios pagos, anular uno la deja en 0. `pagado=False` explícito
        # porque CuotaInscripcion.save() interpreta pagado=True con
        # monto_pagado=0 como "pagada por completo".
        for cuota in pago.cuotas_inscripcion_pagadas.all():
            cuota.pagado = False
            cuota.monto_pagado = Decimal('0.00')
            cuota.save()

        # Recargo por pago tardío: las líneas (snapshot inmutable, ver
        # LineaRecargoPago) se BORRAN, no se restauran como deuda fija. La
        # próxima vez que se pague esa mensualidad, resolver_recargo() decide
        # de nuevo con la fecha real del nuevo pago (puede diferir del
        # recargo original si cambiaron las condiciones).
        pago.lineas_recargo.all().delete()

        # Cargo especial (Proyecto de Inversión): validado arriba que la cuota
        # solo tiene abonos de este pago. save() deriva pagado/fecha_pago.
        for cuota in cuotas_proyecto:
            cuota.monto_pagado = Decimal('0.00')
            cuota.save()

        # Descuento por pago dentro de rango: mismo criterio que el recargo
        # — se BORRA el snapshot (LineaDescuentoPago). El reset en bloque de
        # monto_pagado a 0.00 de arriba ya elimina también el crédito
        # fantasma que este descuento le había acreditado; al repagar,
        # resolver_descuento() decide de nuevo con la fecha real del nuevo
        # pago. Ver cobranza/descuentos.py.
        pago.lineas_descuento.all().delete()

        # CuotaSolvencia deriva pagado/fecha_pago en save() a partir de
        # monto_pagado — no se puede tocar con un .update() masivo (ver
        # CuotaSolvencia.save()). Siempre se enlaza con monto_pagado ==
        # monto_usd exacto (RegistrarPagoView no hace abonos parciales de
        # solvencia), así que poner monto_pagado en 0 es la reversión exacta.
        for cuota in pago.cuotas_solvencia_pagadas.all():
            cuota.monto_pagado = Decimal('0.00')
            cuota.save()

        pago.estatus = 'anulado'
        pago.anulado_en = timezone.now()
        pago.anulado_por = usuario
        pago.observaciones = f"[ANULACIÓN] {motivo}\n{pago.observaciones or ''}"
        pago.save()

        from .mora import sincronizar_estatus_alumno
        alumnos_afectados = {}
        if pago.alumno_id:
            alumnos_afectados[pago.alumno_id] = pago.alumno
        for m in mensualidades_anuladas:
            if m.alumno_id:
                alumnos_afectados[m.alumno_id] = m.alumno
        for cuota in pago.cuotas_inscripcion_pagadas.select_related('alumno'):
            if cuota.alumno_id:
                alumnos_afectados[cuota.alumno_id] = cuota.alumno
        for cuota in pago.cuotas_solvencia_pagadas.select_related('alumno'):
            if cuota.alumno_id:
                alumnos_afectados[cuota.alumno_id] = cuota.alumno
        for cuota in cuotas_proyecto:
            if cuota.representante_id:
                for alu in cuota.representante.alumnos.filter(activo=True):
                    alumnos_afectados[alu.id] = alu
        for alu in alumnos_afectados.values():
            sincronizar_estatus_alumno(alu)

    return pago
