"""
Resolvedor de concepto y período para operaciones del conciliador bancario.

Prioridad estricta para identificar qué pagó una operación (agrupada por
``operacion_uuid``):
  1. ``AplicacionPago`` activa (``anulada_en__isnull=True``) enlazada a
     cualquier pago de la operación -> fuente ``aplicacion_pago``, confianza ``alta``.
  2. Relaciones explícitas M2M de ``Pago`` (``mensualidades_pagadas``,
     ``cuotas_inscripcion_pagadas``, ``cuotas_solvencia_pagadas``,
     ``proyectos_inversion_pagados``) -> fuente ``relacion_explicita``,
     confianza ``alta``.
  3. ``ClasificacionPagoManual`` (``pago.clasificaciones_manuales``) ->
     fuente ``clasificacion_manual``, confianza ``media``.
  4. ``Pago.concepto`` uniforme en todos los pagos de la operación y distinto
     de ``mixto`` y ``otro`` -> fuente ``pago_concepto``, confianza ``media``.
     REGLA ABSOLUTA: nunca inferir el mes desde ``fecha_pago``.
  5. Conflictos, ``mixto``, ``otro`` o ausencia de relación ->
     fuente ``indeterminado``, confianza ``baja``, ``requiere_revision=True``.
"""
from decimal import Decimal

from .models import (
    AplicacionPago,
    ClasificacionPagoManual,
    CuotaInscripcion,
    CuotaProyectoInversion,
    CuotaSolvencia,
    Mensualidad,
    Pago,
)

ZERO = Decimal('0.00')
CENT = Decimal('0.01')
MESES_NOMBRES = dict(Mensualidad.MESES)

ETIQUETAS_CONCEPTO_PAGO = {
    'mensualidad': 'Mensualidad',
    'inscripcion': 'Inscripción',
    'solvencia': 'Solvencia',
    'materiales': 'Materiales',
    'proyecto_inversion': 'Proyecto de Inversión',
    'multa': 'Multa',
}


def _q2_str(valor):
    if valor is None:
        return None
    return str(Decimal(str(valor)).quantize(CENT))


def _nombre_persona(obj):
    if not obj:
        return None
    nombre = f'{getattr(obj, "nombre", "") or ""} {getattr(obj, "apellido", "") or ""}'.strip()
    return nombre or None


def _estudiantes_de_pagos(pagos):
    estudiantes = []
    for p in pagos:
        nombre = _nombre_persona(getattr(p, 'alumno', None))
        if nombre and nombre not in estudiantes:
            estudiantes.append(nombre)
    return estudiantes


def _construir_item_deuda(deuda, *, fuente, monto_usd=None, es_parcial=False):
    if isinstance(deuda, Mensualidad):
        periodo = f'{deuda.get_mes_display()} {deuda.anio}'
        alumno = _nombre_persona(getattr(deuda, 'alumno', None))
        return {
            'tipo': 'mensualidad',
            'etiqueta': 'Mensualidad',
            'periodo': periodo,
            'cuota': None,
            'alumno': alumno,
            'descripcion': f'Mensualidad · {periodo}',
            'fuente': fuente,
            'monto_usd': _q2_str(monto_usd if monto_usd is not None else deuda.monto_usd),
            'es_parcial': bool(es_parcial),
        }

    if isinstance(deuda, CuotaInscripcion):
        periodo = str(deuda.periodo_escolar or '').strip() or None
        alumno = _nombre_persona(getattr(deuda, 'alumno', None))
        descripcion = f'Inscripción · {periodo}' if periodo else 'Inscripción'
        return {
            'tipo': 'inscripcion',
            'etiqueta': 'Inscripción',
            'periodo': periodo,
            'cuota': None,
            'alumno': alumno,
            'descripcion': descripcion,
            'fuente': fuente,
            'monto_usd': _q2_str(monto_usd if monto_usd is not None else deuda.monto_usd),
            'es_parcial': bool(es_parcial),
        }

    if isinstance(deuda, CuotaSolvencia):
        periodo = str(deuda.periodo_escolar or '').strip() or None
        concepto_texto = str(deuda.concepto or '').strip()
        detalle_s = concepto_texto or periodo
        alumno = _nombre_persona(getattr(deuda, 'alumno', None))
        descripcion = f'Solvencia · {detalle_s}' if detalle_s else 'Solvencia'
        return {
            'tipo': 'solvencia',
            'etiqueta': 'Solvencia',
            'periodo': periodo,
            'cuota': None,
            'alumno': alumno,
            'descripcion': descripcion,
            'fuente': fuente,
            'monto_usd': _q2_str(monto_usd if monto_usd is not None else deuda.monto_usd),
            'es_parcial': bool(es_parcial),
        }

    if isinstance(deuda, CuotaProyectoInversion):
        etiqueta = deuda.tipo_concepto.nombre if deuda.tipo_concepto_id else 'Proyecto de Inversión'
        cuota = getattr(deuda, 'numero_cuota', None)
        periodo = str(deuda.periodo_escolar or '').strip() or None
        partes = [etiqueta]
        if cuota:
            partes.append(f'Cuota {cuota}')
        if periodo:
            partes.append(periodo)
        return {
            'tipo': 'proyecto_inversion',
            'etiqueta': etiqueta,
            'periodo': periodo,
            'cuota': cuota,
            'alumno': None,
            'descripcion': ' · '.join(partes),
            'fuente': fuente,
            'monto_usd': _q2_str(monto_usd if monto_usd is not None else deuda.monto_usd),
            'es_parcial': bool(es_parcial),
        }

    etiqueta = deuda._meta.verbose_name.title() if hasattr(deuda, '_meta') else 'Concepto'
    return {
        'tipo': deuda._meta.model_name if hasattr(deuda, '_meta') else 'otro',
        'etiqueta': etiqueta,
        'periodo': None,
        'cuota': None,
        'alumno': _nombre_persona(getattr(deuda, 'alumno', None)),
        'descripcion': str(deuda),
        'fuente': fuente,
        'monto_usd': _q2_str(monto_usd if monto_usd is not None else getattr(deuda, 'monto_usd', None)),
        'es_parcial': bool(es_parcial),
    }


def _orden_deuda(deuda):
    if isinstance(deuda, Mensualidad):
        return (0, deuda.anio, deuda.mes, deuda.id)
    if isinstance(deuda, CuotaInscripcion):
        return (1, str(deuda.periodo_escolar or ''), 0, deuda.id)
    if isinstance(deuda, CuotaSolvencia):
        return (2, str(deuda.periodo_escolar or ''), 0, deuda.id)
    if isinstance(deuda, CuotaProyectoInversion):
        return (3, str(deuda.periodo_escolar or ''), deuda.numero_cuota or 0, deuda.id)
    return (4, '', 0, getattr(deuda, 'id', 0) or 0)


def _ensamblar_detalle(
    *,
    conceptos,
    estudiantes_base,
    fuente_concepto,
    confianza_concepto,
    periodo_no_identificado=False,
    requiere_revision=False,
    advertencias=None,
    evidencias_concepto=None,
):
    descripciones_unicas = []
    periodos = []
    estudiantes = list(estudiantes_base)

    for c in conceptos:
        desc = (c.get('descripcion') or '').strip()
        if desc and desc not in descripciones_unicas:
            descripciones_unicas.append(desc)
        per = (c.get('periodo') or '').strip() if c.get('periodo') else ''
        if per and per not in periodos:
            periodos.append(per)
        al = (c.get('alumno') or '').strip() if c.get('alumno') else ''
        if al and al not in estudiantes:
            estudiantes.append(al)
        if c.get('tipo') == 'mensualidad' and not per:
            periodo_no_identificado = True

    concepto_resumen = ' + '.join(descripciones_unicas) if descripciones_unicas else 'Concepto no identificado'
    periodo_resumen = ', '.join(periodos) if periodos else None

    return {
        'conceptos': conceptos,
        'concepto_resumen': concepto_resumen,
        'periodos': periodos,
        'periodo_resumen': periodo_resumen,
        'periodo_no_identificado': bool(periodo_no_identificado),
        'estudiantes': estudiantes,
        'fuente_concepto': fuente_concepto,
        'confianza_concepto': confianza_concepto,
        'requiere_revision': bool(requiere_revision),
        'advertencias': list(advertencias or []),
        'evidencias_concepto': list(evidencias_concepto or []),
    }


def _cargar_deudas_por_ct(ct_ids_por_modelo):
    """Carga en lote las deudas referenciadas por (content_type_id, object_id)."""
    deudas = {}
    for modelo, pares in ct_ids_por_modelo.items():
        if not pares:
            continue
        ids = {obj_id for _ct_id, obj_id in pares}
        ct_ids = {ct_id for ct_id, _obj_id in pares}
        qs = modelo.objects.filter(id__in=ids)
        if modelo in (Mensualidad, CuotaInscripcion, CuotaSolvencia):
            qs = qs.select_related('alumno')
        elif modelo is CuotaProyectoInversion:
            qs = qs.select_related('tipo_concepto', 'representante')
        por_id = {obj.id: obj for obj in qs}
        for ct_id in ct_ids:
            for obj_id, obj in por_id.items():
                deudas[(ct_id, obj_id)] = obj
    return deudas


def _cargar_m2m_por_pago(pago_ids):
    """Carga en lote las 4 relaciones M2M explícitas de Pago sin N+1."""
    if not pago_ids:
        return {}

    m2m_por_pago = {}
    specs = (
        ('mensualidad', Mensualidad, 'mensualidad_id', ('alumno',)),
        ('inscripcion', CuotaInscripcion, 'cuotainscripcion_id', ('alumno',)),
        ('solvencia', CuotaSolvencia, 'cuotasolvencia_id', ('alumno',)),
        ('proyecto_inversion', CuotaProyectoInversion, 'cuotaproyectoinversion_id', ('tipo_concepto', 'representante')),
    )
    for tipo, modelo, fk_col, rels in specs:
        through = modelo.pagos.through
        filas = list(
            through.objects.filter(pago_id__in=pago_ids).values_list('pago_id', fk_col)
        )
        if not filas:
            continue
        deuda_ids = {deuda_id for _pid, deuda_id in filas}
        deudas = {
            obj.id: obj
            for obj in modelo.objects.filter(id__in=deuda_ids).select_related(*rels)
        }
        for pid, deuda_id in filas:
            obj = deudas.get(deuda_id)
            if obj is not None:
                m2m_por_pago.setdefault(pid, []).append((tipo, obj))
    return m2m_por_pago


def _construir_item_clasificacion_manual(clasif):
    alumno = _nombre_persona(getattr(getattr(clasif, 'pago', None), 'alumno', None))
    monto_usd = _q2_str(clasif.monto_usd)
    periodo_faltante = False

    if clasif.tipo == 'mes_atrasado':
        mes_nombre = MESES_NOMBRES.get(clasif.mes)
        if mes_nombre and clasif.anio:
            periodo = f'{mes_nombre} {clasif.anio}'
            descripcion = f'Mensualidad · {periodo}'
        else:
            periodo = None
            descripcion = 'Mensualidad · período no identificado'
            periodo_faltante = True
        item = {
            'tipo': 'mensualidad',
            'etiqueta': 'Mensualidad',
            'periodo': periodo,
            'cuota': None,
            'alumno': alumno,
            'descripcion': descripcion,
            'fuente': 'clasificacion_manual',
            'monto_usd': monto_usd,
            'es_parcial': False,
        }
        return item, periodo_faltante

    if clasif.tipo == 'inscripcion':
        etiqueta = 'Inscripción'
        tipo = 'inscripcion'
    elif clasif.tipo == 'proyecto_inversion':
        etiqueta = 'Proyecto de Inversión'
        tipo = 'proyecto_inversion'
    elif clasif.tipo == 'proyecto_inversion_atrasado':
        etiqueta = 'Proyecto de Inversión Atrasado'
        tipo = 'proyecto_inversion'
    else:
        etiqueta = clasif.get_tipo_display()
        tipo = clasif.tipo

    item = {
        'tipo': tipo,
        'etiqueta': etiqueta,
        'periodo': None,
        'cuota': None,
        'alumno': alumno,
        'descripcion': etiqueta,
        'fuente': 'clasificacion_manual',
        'monto_usd': monto_usd,
        'es_parcial': False,
    }
    return item, False


def _resolver_desde_pago_concepto(pagos, estudiantes):
    conceptos_distintos = []
    for p in pagos:
        c = (getattr(p, 'concepto', None) or '').strip()
        if c and c not in conceptos_distintos:
            conceptos_distintos.append(c)

    monto_total_usd = sum((p.monto_usd or ZERO for p in pagos), ZERO).quantize(CENT)
    alumno_unico = estudiantes[0] if len(estudiantes) == 1 else None

    # Prioridad 4: concepto uniforme distinto de 'mixto' y 'otro'
    if len(conceptos_distintos) == 1 and conceptos_distintos[0] not in ('mixto', 'otro'):
        concepto_unico = conceptos_distintos[0]
        etiqueta = ETIQUETAS_CONCEPTO_PAGO.get(concepto_unico, concepto_unico.replace('_', ' ').title())
        advertencias = []
        periodo_no_identificado = False
        requiere_revision = False

        if concepto_unico == 'mensualidad':
            descripcion = 'Mensualidad · período no identificado'
            periodo_no_identificado = True
            requiere_revision = True
            advertencias.append('Mensualidad sin período enlazado; requiere revisión.')
        else:
            descripcion = etiqueta

        item = {
            'tipo': concepto_unico,
            'etiqueta': etiqueta,
            'periodo': None,
            'cuota': None,
            'alumno': alumno_unico,
            'descripcion': descripcion,
            'fuente': 'pago_concepto',
            'monto_usd': str(monto_total_usd),
            'es_parcial': False,
        }
        return _ensamblar_detalle(
            conceptos=[item],
            estudiantes_base=estudiantes,
            fuente_concepto='pago_concepto',
            confianza_concepto='media',
            periodo_no_identificado=periodo_no_identificado,
            requiere_revision=requiere_revision,
            advertencias=advertencias,
            evidencias_concepto=[
                f'Resuelto desde el concepto general del pago ({concepto_unico}) sin cuota enlazada.'
            ],
        )

    # Prioridad 5: conflictos, 'mixto', 'otro' o sin información
    if len(conceptos_distintos) > 1:
        tipo = 'mixto'
        etiqueta = 'Concepto mixto'
        descripcion = 'Concepto mixto · sin desglose'
        advertencia = 'Operación con conceptos distintos sin cuotas enlazadas; requiere revisión.'
    elif conceptos_distintos == ['mixto']:
        tipo = 'mixto'
        etiqueta = 'Pago mixto'
        descripcion = 'Pago mixto · sin desglose'
        advertencia = 'Pago mixto sin cuotas ni clasificación manual enlazada; requiere revisión.'
    elif conceptos_distintos == ['otro']:
        tipo = 'otro'
        etiqueta = 'Otro'
        descripcion = 'Otro · sin detalle'
        advertencia = 'Pago con concepto "Otro" sin detalle enlazado; requiere revisión.'
    else:
        tipo = 'indeterminado'
        etiqueta = 'No identificado'
        descripcion = 'Concepto no identificado'
        advertencia = 'No se pudo determinar el concepto del pago; requiere revisión.'

    item = {
        'tipo': tipo,
        'etiqueta': etiqueta,
        'periodo': None,
        'cuota': None,
        'alumno': alumno_unico,
        'descripcion': descripcion,
        'fuente': 'indeterminado',
        'monto_usd': str(monto_total_usd) if pagos else None,
        'es_parcial': False,
    }
    return _ensamblar_detalle(
        conceptos=[item],
        estudiantes_base=estudiantes,
        fuente_concepto='indeterminado',
        confianza_concepto='baja',
        periodo_no_identificado=False,
        requiere_revision=True,
        advertencias=[advertencia],
        evidencias_concepto=['Sin aplicaciones, relaciones explícitas ni clasificación manual confiable.'],
    )


def resolver_detalle_operaciones(pagos_por_uuid):
    """Resuelve en lote el detalle de concepto/período para un dict ``{operacion_uuid: [Pago, ...]}``."""
    if not pagos_por_uuid:
        return {}

    resultados = {}
    pago_a_uuid = {}
    todos_pago_ids = []
    for op_uuid, pagos in pagos_por_uuid.items():
        lista = list(pagos or [])
        for p in lista:
            pago_a_uuid[p.id] = op_uuid
            todos_pago_ids.append(p.id)

    # ── Prioridad 1: AplicacionPago activa ──────────────────────────────────
    apps_por_uuid = {}
    ct_ids_por_modelo = {}
    if todos_pago_ids:
        apps = list(
            AplicacionPago.objects.filter(
                pago_id__in=todos_pago_ids,
                anulada_en__isnull=True,
            )
            .select_related('content_type')
            .order_by('id')
        )
        for app in apps:
            op_uuid = pago_a_uuid.get(app.pago_id)
            if op_uuid is None:
                continue
            apps_por_uuid.setdefault(op_uuid, []).append(app)
            modelo = app.content_type.model_class()
            if modelo is not None:
                ct_ids_por_modelo.setdefault(modelo, set()).add((app.content_type_id, app.object_id))

    deudas_apps = _cargar_deudas_por_ct(ct_ids_por_modelo)

    pendientes_p2 = {}
    for op_uuid, pagos in pagos_por_uuid.items():
        lista_pagos = list(pagos or [])
        estudiantes = _estudiantes_de_pagos(lista_pagos)
        apps_op = apps_por_uuid.get(op_uuid, [])
        if apps_op:
            vistas = set()
            items_con_orden = []
            for app in apps_op:
                clave = (app.content_type_id, app.object_id)
                if clave in vistas:
                    continue
                deuda = deudas_apps.get(clave)
                if deuda is None:
                    continue
                vistas.add(clave)
                es_parcial = bool(
                    (app.saldo_resultante_usd or ZERO) > ZERO
                    or (
                        (app.monto_nominal_usd or ZERO) > ZERO
                        and ((app.monto_abonado_usd or ZERO) + (app.monto_ajuste_usd or ZERO))
                        < app.monto_nominal_usd
                    )
                )
                item = _construir_item_deuda(
                    deuda,
                    fuente='aplicacion_pago',
                    monto_usd=app.monto_abonado_usd,
                    es_parcial=es_parcial,
                )
                items_con_orden.append((_orden_deuda(deuda), item))
            if items_con_orden:
                items_con_orden.sort(key=lambda par: par[0])
                conceptos = [par[1] for par in items_con_orden]
                resultados[op_uuid] = _ensamblar_detalle(
                    conceptos=conceptos,
                    estudiantes_base=estudiantes,
                    fuente_concepto='aplicacion_pago',
                    confianza_concepto='alta',
                    periodo_no_identificado=False,
                    requiere_revision=False,
                    advertencias=[],
                    evidencias_concepto=[
                        f'Resuelto desde {len(conceptos)} aplicación(es) de pago activa(s).'
                    ],
                )
                continue
        pendientes_p2[op_uuid] = (lista_pagos, estudiantes)

    if not pendientes_p2:
        return resultados

    # ── Prioridad 2: Relaciones explícitas M2M de Pago ──────────────────────
    p2_pago_ids = [p.id for pagos, _est in pendientes_p2.values() for p in pagos]
    m2m_por_pago = _cargar_m2m_por_pago(p2_pago_ids)

    pendientes_p3 = {}
    for op_uuid, (lista_pagos, estudiantes) in pendientes_p2.items():
        vistas = set()
        items_con_orden = []
        for p in lista_pagos:
            for tipo, deuda in m2m_por_pago.get(p.id, ()):
                clave = (tipo, deuda.id)
                if clave in vistas:
                    continue
                vistas.add(clave)
                es_parcial = bool(
                    not getattr(deuda, 'pagado', False)
                    and (getattr(deuda, 'monto_pagado', ZERO) or ZERO) > ZERO
                )
                item = _construir_item_deuda(
                    deuda,
                    fuente='relacion_explicita',
                    monto_usd=getattr(deuda, 'monto_usd', None),
                    es_parcial=es_parcial,
                )
                items_con_orden.append((_orden_deuda(deuda), item))
        if items_con_orden:
            items_con_orden.sort(key=lambda par: par[0])
            conceptos = [par[1] for par in items_con_orden]
            resultados[op_uuid] = _ensamblar_detalle(
                conceptos=conceptos,
                estudiantes_base=estudiantes,
                fuente_concepto='relacion_explicita',
                confianza_concepto='alta',
                periodo_no_identificado=False,
                requiere_revision=False,
                advertencias=[],
                evidencias_concepto=[
                    f'Resuelto desde {len(conceptos)} relación(es) explícita(s) de cuota en el pago.'
                ],
            )
        else:
            pendientes_p3[op_uuid] = (lista_pagos, estudiantes)

    if not pendientes_p3:
        return resultados

    # ── Prioridad 3: ClasificacionPagoManual ────────────────────────────────
    p3_pago_ids = [p.id for pagos, _est in pendientes_p3.values() for p in pagos]
    clasifs_por_uuid = {}
    if p3_pago_ids:
        for clasif in (
            ClasificacionPagoManual.objects.filter(pago_id__in=p3_pago_ids)
            .select_related('pago__alumno')
            .order_by('id')
        ):
            op_uuid = pago_a_uuid.get(clasif.pago_id)
            if op_uuid is not None:
                clasifs_por_uuid.setdefault(op_uuid, []).append(clasif)

    pendientes_p4 = {}
    for op_uuid, (lista_pagos, estudiantes) in pendientes_p3.items():
        clasifs_op = clasifs_por_uuid.get(op_uuid, [])
        if clasifs_op:
            vistas = set()
            conceptos = []
            periodo_no_identificado = False
            requiere_revision = False
            advertencias = []
            for clasif in clasifs_op:
                item, sin_periodo = _construir_item_clasificacion_manual(clasif)
                clave = (
                    item['tipo'],
                    item['etiqueta'],
                    item['periodo'],
                    item['alumno'],
                    item['monto_usd'],
                    (clasif.nota or '').strip(),
                )
                if clave in vistas:
                    continue
                vistas.add(clave)
                conceptos.append(item)
                if sin_periodo:
                    periodo_no_identificado = True
                    requiere_revision = True
                    msg = 'Clasificación manual de mensualidad sin período identificado; requiere revisión.'
                    if msg not in advertencias:
                        advertencias.append(msg)
            if conceptos:
                resultados[op_uuid] = _ensamblar_detalle(
                    conceptos=conceptos,
                    estudiantes_base=estudiantes,
                    fuente_concepto='clasificacion_manual',
                    confianza_concepto='media',
                    periodo_no_identificado=periodo_no_identificado,
                    requiere_revision=requiere_revision,
                    advertencias=advertencias,
                    evidencias_concepto=[
                        f'Resuelto desde {len(conceptos)} clasificación(es) manual(es) del pago.'
                    ],
                )
                continue
        pendientes_p4[op_uuid] = (lista_pagos, estudiantes)

    # ── Prioridad 4 y 5: Pago.concepto uniforme o indeterminado ─────────────
    for op_uuid, (lista_pagos, estudiantes) in pendientes_p4.items():
        resultados[op_uuid] = _resolver_desde_pago_concepto(lista_pagos, estudiantes)

    return resultados


def resolver_detalle_operacion(operacion_uuid, pagos=None):
    """Resuelve el detalle de concepto y período para una sola operación."""
    if pagos is None:
        pagos = list(
            Pago.objects.filter(operacion_uuid=operacion_uuid)
            .select_related('alumno__representante')
            .order_by('id')
        )
    else:
        pagos = list(pagos)
    return resolver_detalle_operaciones({operacion_uuid: pagos})[operacion_uuid]


def resolver_detalle_comprobante(comprobante):
    """Resuelve el detalle de concepto y período de un ComprobantePago pendiente del portal."""
    mensualidad = getattr(comprobante, 'mensualidad', None)
    if mensualidad is None:
        item = {
            'tipo': 'indeterminado',
            'etiqueta': 'No identificado',
            'periodo': None,
            'cuota': None,
            'alumno': None,
            'descripcion': 'Concepto no identificado',
            'fuente': 'indeterminado',
            'monto_usd': None,
            'es_parcial': False,
        }
        return _ensamblar_detalle(
            conceptos=[item],
            estudiantes_base=[],
            fuente_concepto='indeterminado',
            confianza_concepto='baja',
            periodo_no_identificado=True,
            requiere_revision=True,
            advertencias=['Comprobante sin mensualidad enlazada; requiere revisión.'],
            evidencias_concepto=['Comprobante sin deuda asociada.'],
        )

    saldo_usd = max(
        (mensualidad.monto_usd or ZERO) - (mensualidad.monto_pagado or ZERO),
        ZERO,
    ).quantize(CENT)
    es_parcial = bool((mensualidad.monto_pagado or ZERO) > ZERO and saldo_usd > ZERO)
    item = _construir_item_deuda(
        mensualidad,
        fuente='relacion_explicita',
        monto_usd=saldo_usd,
        es_parcial=es_parcial,
    )
    estudiantes = [item['alumno']] if item['alumno'] else []
    return _ensamblar_detalle(
        conceptos=[item],
        estudiantes_base=estudiantes,
        fuente_concepto='relacion_explicita',
        confianza_concepto='alta',
        periodo_no_identificado=False,
        requiere_revision=False,
        advertencias=[],
        evidencias_concepto=[
            f"Resuelto desde la mensualidad enlazada al comprobante ({item['periodo']})."
        ],
    )
