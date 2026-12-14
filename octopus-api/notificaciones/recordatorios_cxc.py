"""Recordatorios manuales de CxC para cantina y librería en bolívares históricos.

Política de cálculo histórico:
- Cada detalle de venta (`DetalleVentaCantina`) se convierte a bolívares
  exclusivamente con `VentaCantina.tasa_aplicada` (snapshot registrado al momento
  de la venta), redondeando a dos decimales (`ROUND_HALF_UP`).
- Nunca se consulta la tasa BCV/Cantina vigente al previsualizar o enviar el
  recordatorio.
- Si una venta histórica carece de `tasa_aplicada` válida (`<= 0` o nula), se usa
  `VentaCantina.total_ves` almacenado si es válido (`> 0`). Si tampoco existe un
  monto histórico confiable en VES, no se inventa conversión: el contexto devuelve
  `monto_historico_disponible=False` con los IDs afectados para que la API responda
  de forma controlada (HTTP 422).

Política de abonos parciales:
- El detalle de productos muestra los artículos de la compra original con sus
  importes históricos en bolívares.
- El saldo pendiente de cada cargo se calcula sobre `cargo.saldo_usd` usando la
  tasa histórica de esa venta (`saldo_bs`), y el abono aplicado se deriva como
  `monto_original_bs - saldo_bs` para evitar desfases por redondeo.
- Cuando existen abonos parciales en un área (`abonado_area_bs > 0`), se agrega
  la línea `• Abono aplicado — -Bs. X` dentro del bloque del área para que el
  desglose coincida con `*Total pendiente*` sin inflar la deuda.
"""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import F, Prefetch
from django.utils import timezone

from cantina.models import CargoCantina, ClienteCantina, DetalleVentaCantina
from cantina.serializers_cxc import anotar_saldos, anotar_saldos_clientes, prefetch_alumnos
from cobranza.recibo_cobranza import fmt_bs
from secretaria.models import Representante

from .services import _config_colegio, _normalizar_telefono

CERO = Decimal('0.00')
CENTAVO = Decimal('0.01')

AREAS_ORDEN = (
    ('cantina', 'Cantina'),
    ('libreria', 'Librería'),
)

ERROR_MONTO_HISTORICO = (
    'No se puede generar el recordatorio en bolívares porque existen consumos '
    'históricos sin tasa ni monto en bolívares registrados.'
)

TOKENS_CXC = [
    {'token': '{{titular.nombre}}', 'etiqueta': 'Nombre del titular', 'boton': '+ Nombre del titular'},
    {'token': '{{titular.tipo}}', 'etiqueta': 'Tipo de titular', 'boton': '+ Tipo de titular'},
    {'token': '{{alumnos.nombres}}', 'etiqueta': 'Alumnos asociados', 'boton': '+ Alumnos asociados'},
    {'token': '{{deuda.productos}}', 'etiqueta': 'Productos pendientes en bolívares (Bs.)', 'boton': '+ Productos pendientes (Bs.)'},
    {'token': '{{deuda.total_bs}}', 'etiqueta': 'Total pendiente en bolívares (Bs.)', 'boton': '+ Total pendiente (Bs.)'},
    {'token': '{{deuda.cantina_bs}}', 'etiqueta': 'Deuda de cantina en bolívares (Bs.)', 'boton': '+ Deuda cantina (Bs.)'},
    {'token': '{{deuda.libreria_bs}}', 'etiqueta': 'Deuda de librería en bolívares (Bs.)', 'boton': '+ Deuda librería (Bs.)'},
    {'token': '{{deuda.detalle_bs}}', 'etiqueta': 'Detalle por área en bolívares (Bs.)', 'boton': '+ Detalle por área (Bs.)'},
    {'token': '{{dias_atraso}}', 'etiqueta': 'Días de la deuda más antigua', 'boton': '+ Días de deuda'},
    {'token': '{{colegio.nombre}}', 'etiqueta': 'Nombre del colegio', 'boton': '+ Nombre del colegio'},
]


def _redondear_bs(valor):
    return Decimal(str(valor or 0)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _a_bs(monto_usd, tasa):
    return _redondear_bs(Decimal(str(monto_usd or 0)) * Decimal(str(tasa)))


def _fmt_bs(valor):
    return f"Bs. {fmt_bs(_redondear_bs(valor))}"


def _resolver_cargo_historico(cargo):
    """Convierte un CargoCantina pendiente y sus detalles usando solo datos históricos.

    Retorna `(cargo_dict, None)` si el monto histórico en Bs. es determinable, o
    `(None, info_invalida)` si no existe `tasa_aplicada` ni `total_ves` válidos.
    """
    venta = cargo.venta
    tasa = getattr(venta, 'tasa_aplicada', None)
    total_ves = getattr(venta, 'total_ves', None)
    total_usd = getattr(venta, 'total_usd', None)

    if tasa is not None and tasa > 0:
        tasa_para_detalles = tasa
        monto_original_bs = _a_bs(cargo.monto_usd, tasa)
        saldo_bs = _a_bs(cargo.saldo_usd, tasa)
        descuento_usd = getattr(venta, 'descuento_usd', CERO) or CERO
        descuento_bs = _a_bs(descuento_usd, tasa) if descuento_usd > 0 else CERO
    elif total_ves is not None and total_ves > 0:
        if total_usd is not None and total_usd > 0:
            tasa_para_detalles = total_ves / total_usd
            proporcion_cargo = cargo.monto_usd / total_usd
            monto_original_bs = _redondear_bs(total_ves * proporcion_cargo)
        else:
            tasa_para_detalles = None
            monto_original_bs = _redondear_bs(total_ves)
        proporcion_pendiente = cargo.saldo_usd / cargo.monto_usd
        saldo_bs = _redondear_bs(monto_original_bs * proporcion_pendiente)
        descuento_usd = getattr(venta, 'descuento_usd', CERO) or CERO
        descuento_bs = (
            _a_bs(descuento_usd, tasa_para_detalles)
            if (descuento_usd > 0 and tasa_para_detalles)
            else CERO
        )
    else:
        return None, {
            'cargo_id': cargo.id,
            'venta_id': getattr(venta, 'id', None),
            'area': cargo.area,
        }

    abonado_bs = max(monto_original_bs - saldo_bs, CERO)

    items = []
    if venta is not None:
        for detalle in venta.detalles.all():
            precio_unit_bs = _a_bs(detalle.precio_unitario, tasa_para_detalles) if tasa_para_detalles else None
            subtotal_bs = _a_bs(detalle.subtotal, tasa_para_detalles) if tasa_para_detalles else None
            items.append({
                'producto': detalle.producto.nombre,
                'cantidad': detalle.cantidad,
                'precio_unitario': detalle.precio_unitario,
                'precio_unitario_bs': precio_unit_bs,
                'subtotal': detalle.subtotal,
                'subtotal_bs': subtotal_bs,
            })

    alumno_nombre = ''
    if cargo.alumno_id and cargo.alumno is not None:
        alumno_nombre = f'{cargo.alumno.nombre} {cargo.alumno.apellido}'.strip()

    return {
        'id': cargo.id,
        'venta_id': venta.id if venta else None,
        'area': cargo.area,
        'fecha': venta.creado_en if venta else cargo.creado_en,
        'alumno': alumno_nombre,
        'monto_usd': cargo.monto_usd,
        'monto_pagado': cargo.monto_pagado,
        'saldo_usd': cargo.saldo_usd,
        'monto_original_bs': monto_original_bs,
        'abonado_bs': abonado_bs,
        'descuento_bs': descuento_bs,
        'saldo_bs': saldo_bs,
        'items': items,
    }, None


def obtener_contexto_cxc(tipo, titular_id):
    if tipo == 'representante':
        titular = anotar_saldos(Representante.objects.filter(pk=titular_id)).prefetch_related(
            prefetch_alumnos(),
        ).first()
        tipo_etiqueta = 'Representante'
        alumnos = [f'{a.nombre} {a.apellido}'.strip() for a in getattr(titular, 'alumnos_activos', [])] if titular else []
        cedula = titular.cedula if titular else ''
        filtro_cargo = {'representante_id': titular.id} if titular else {}
    else:
        titular = anotar_saldos_clientes(ClienteCantina.objects.filter(pk=titular_id, tipo=tipo)).first()
        tipo_etiqueta = 'Personal' if tipo == 'personal' else 'Otro cliente'
        alumnos = []
        cedula = (titular.documento or '') if titular else ''
        filtro_cargo = {'cliente_id': titular.id} if titular else {}
    if not titular or titular.saldo_total <= 0:
        return None

    cargos_qs = (
        CargoCantina.objects.filter(**filtro_cargo)
        .exclude(estado='anulado')
        .filter(monto_usd__gt=F('monto_pagado'))
        .select_related('venta', 'alumno')
        .prefetch_related(
            Prefetch(
                'venta__detalles',
                queryset=DetalleVentaCantina.objects.select_related('producto').order_by('id'),
            )
        )
        .order_by('creado_en', 'id')
    )

    cargos = []
    cargos_sin_tasa = []
    saldo_por_area_bs = {'cantina': CERO, 'libreria': CERO}
    saldo_total_bs = CERO

    for cargo in cargos_qs:
        cargo_resuelto, invalido = _resolver_cargo_historico(cargo)
        if invalido is not None:
            cargos_sin_tasa.append(invalido)
            continue
        cargos.append(cargo_resuelto)
        area = cargo_resuelto['area']
        if area in saldo_por_area_bs:
            saldo_por_area_bs[area] += cargo_resuelto['saldo_bs']
        saldo_total_bs += cargo_resuelto['saldo_bs']

    monto_historico_disponible = len(cargos_sin_tasa) == 0
    dias = max((timezone.now() - titular.deuda_mas_antigua).days, 0) if titular.deuda_mas_antigua else 0

    return {
        'tipo': tipo,
        'id': titular.id,
        'cedula': cedula,
        'nombre': f'{titular.nombre} {titular.apellido}'.strip(),
        'telefono_original': titular.telefono,
        'telefono': _normalizar_telefono(titular.telefono),
        'tipo_etiqueta': tipo_etiqueta,
        'alumnos': alumnos,
        'saldo_total': titular.saldo_total,
        'saldo_cantina': titular.saldo_cantina,
        'saldo_libreria': titular.saldo_libreria,
        'saldo_total_bs': saldo_total_bs,
        'saldo_cantina_bs': saldo_por_area_bs['cantina'],
        'saldo_libreria_bs': saldo_por_area_bs['libreria'],
        'cargos': cargos,
        'monto_historico_disponible': monto_historico_disponible,
        'cargos_sin_tasa_historica': cargos_sin_tasa,
        'error_historico': '' if monto_historico_disponible else ERROR_MONTO_HISTORICO,
        'dias_atraso': dias,
    }


def _formatear_productos_bs(cargos):
    bloques = []
    for area_clave, area_etiqueta in AREAS_ORDEN:
        cargos_area = [c for c in cargos if c['area'] == area_clave]
        if not cargos_area:
            continue
        lineas = [f'*{area_etiqueta}*']
        descuento_area_bs = CERO
        abonado_area_bs = CERO
        for cargo in cargos_area:
            descuento_area_bs += cargo['descuento_bs']
            abonado_area_bs += cargo['abonado_bs']
            if cargo['items']:
                for item in cargo['items']:
                    if item['subtotal_bs'] is not None:
                        lineas.append(
                            f"• {item['cantidad']} × {item['producto']} — {_fmt_bs(item['subtotal_bs'])}"
                        )
                    else:
                        lineas.append(f"• {item['cantidad']} × {item['producto']}")
            else:
                lineas.append(f"• Consumo registrado — {_fmt_bs(cargo['monto_original_bs'])}")
        if descuento_area_bs > 0:
            lineas.append(f"• Descuento aplicado — -{_fmt_bs(descuento_area_bs)}")
        if abonado_area_bs > 0:
            lineas.append(f"• Abono aplicado — -{_fmt_bs(abonado_area_bs)}")
        bloques.append('\n'.join(lineas))
    return '\n\n'.join(bloques)


def _formatear_detalle_areas_bs(contexto):
    lineas = []
    if contexto['saldo_cantina_bs'] > 0:
        lineas.append(f"• Cantina: {_fmt_bs(contexto['saldo_cantina_bs'])}")
    if contexto['saldo_libreria_bs'] > 0:
        lineas.append(f"• Librería: {_fmt_bs(contexto['saldo_libreria_bs'])}")
    return '\n'.join(lineas)


def renderizar_recordatorio(contexto, plantilla):
    if not contexto.get('monto_historico_disponible', True):
        raise ValueError(contexto.get('error_historico') or ERROR_MONTO_HISTORICO)

    cfg = _config_colegio()
    nombre_colegio = (
        cfg.get('nombre_colegio', '') if isinstance(cfg, dict) else getattr(cfg, 'nombre_colegio', '')
    ) or 'el colegio'

    productos_bs = _formatear_productos_bs(contexto.get('cargos', []))
    total_bs = _fmt_bs(contexto['saldo_total_bs'])
    cantina_bs = _fmt_bs(contexto['saldo_cantina_bs'])
    libreria_bs = _fmt_bs(contexto['saldo_libreria_bs'])
    detalle_bs = _formatear_detalle_areas_bs(contexto)

    reemplazos = {
        '{{titular.nombre}}': contexto['nombre'],
        '{{titular.tipo}}': contexto['tipo_etiqueta'],
        '{{alumnos.nombres}}': ', '.join(contexto['alumnos']) or 'No aplica',
        '{{deuda.productos}}': productos_bs,
        '{{deuda.total_bs}}': total_bs,
        '{{deuda.cantina_bs}}': cantina_bs,
        '{{deuda.libreria_bs}}': libreria_bs,
        '{{deuda.detalle_bs}}': detalle_bs,
        # Tokens anteriores mantenidos por compatibilidad (exclusivamente en Bs.)
        '{{deuda.total}}': total_bs,
        '{{deuda.cantina}}': cantina_bs,
        '{{deuda.libreria}}': libreria_bs,
        '{{deuda.detalle}}': detalle_bs,
        '{{dias_atraso}}': str(contexto['dias_atraso']),
        '{{colegio.nombre}}': nombre_colegio,
    }
    mensaje = plantilla.cuerpo
    for token, valor in reemplazos.items():
        mensaje = mensaje.replace(token, valor)
    return mensaje


def hubo_envio_reciente(tipo, titular_id):
    from .models import NotificacionLog
    return NotificacionLog.objects.filter(
        canal='whatsapp', tipo='cobro_cxc_whatsapp', asunto=f'{tipo}:{titular_id}',
        fecha_envio__gte=timezone.now() - timedelta(hours=24),
    ).exists()
