"""Recordatorios manuales de CxC para cantina y librería.

El saldo se obtiene de las anotaciones de ``cantina.serializers_cxc``; este
módulo solo arma el contexto y renderiza plantillas, sin recalcular deuda.
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from cantina.models import ClienteCantina
from cantina.serializers_cxc import anotar_saldos, anotar_saldos_clientes, prefetch_alumnos
from secretaria.models import Representante

from .services import _config_colegio, _normalizar_telefono, montos_ref


TOKENS_CXC = [
    {'token': '{{titular.nombre}}', 'etiqueta': 'Nombre del titular', 'boton': '+ Nombre del titular'},
    {'token': '{{titular.tipo}}', 'etiqueta': 'Tipo de titular', 'boton': '+ Tipo de titular'},
    {'token': '{{alumnos.nombres}}', 'etiqueta': 'Alumnos asociados', 'boton': '+ Alumnos asociados'},
    {'token': '{{deuda.total}}', 'etiqueta': 'Deuda total', 'boton': '+ Deuda total'},
    {'token': '{{deuda.cantina}}', 'etiqueta': 'Deuda de cantina', 'boton': '+ Deuda de cantina'},
    {'token': '{{deuda.libreria}}', 'etiqueta': 'Deuda de librería', 'boton': '+ Deuda de librería'},
    {'token': '{{deuda.detalle}}', 'etiqueta': 'Detalle por área', 'boton': '+ Detalle por área'},
    {'token': '{{dias_atraso}}', 'etiqueta': 'Días de la deuda más antigua', 'boton': '+ Días de deuda'},
    {'token': '{{colegio.nombre}}', 'etiqueta': 'Nombre del colegio', 'boton': '+ Nombre del colegio'},
]


def _monto(valor):
    datos = montos_ref(valor or Decimal('0'))
    return f"{datos['monto_ref']} ({datos['monto_bs']})" if datos['monto_bs'] else datos['monto_ref']


def obtener_contexto_cxc(tipo, titular_id):
    if tipo == 'representante':
        titular = anotar_saldos(Representante.objects.filter(pk=titular_id)).prefetch_related(
            prefetch_alumnos(),
        ).first()
        tipo_etiqueta = 'Representante'
        alumnos = [f'{a.nombre} {a.apellido}'.strip() for a in getattr(titular, 'alumnos_activos', [])] if titular else []
        cedula = titular.cedula if titular else ''
    else:
        titular = anotar_saldos_clientes(ClienteCantina.objects.filter(pk=titular_id, tipo=tipo)).first()
        tipo_etiqueta = 'Personal' if tipo == 'personal' else 'Otro cliente'
        alumnos = []
        cedula = (titular.documento or '') if titular else ''
    if not titular or titular.saldo_total <= 0:
        return None
    dias = max((timezone.now() - titular.deuda_mas_antigua).days, 0) if titular.deuda_mas_antigua else 0
    return {
        'tipo': tipo, 'id': titular.id, 'cedula': cedula,
        'nombre': f'{titular.nombre} {titular.apellido}'.strip(),
        'telefono_original': titular.telefono, 'telefono': _normalizar_telefono(titular.telefono),
        'tipo_etiqueta': tipo_etiqueta, 'alumnos': alumnos,
        'saldo_total': titular.saldo_total, 'saldo_cantina': titular.saldo_cantina,
        'saldo_libreria': titular.saldo_libreria, 'dias_atraso': dias,
    }


def renderizar_recordatorio(contexto, plantilla):
    cfg = _config_colegio()
    detalle = '\n'.join([
        f"• Cantina: {_monto(contexto['saldo_cantina'])}",
        f"• Librería: {_monto(contexto['saldo_libreria'])}",
    ])
    reemplazos = {
        '{{titular.nombre}}': contexto['nombre'], '{{titular.tipo}}': contexto['tipo_etiqueta'],
        '{{alumnos.nombres}}': ', '.join(contexto['alumnos']) or 'No aplica',
        '{{deuda.total}}': _monto(contexto['saldo_total']),
        '{{deuda.cantina}}': _monto(contexto['saldo_cantina']),
        '{{deuda.libreria}}': _monto(contexto['saldo_libreria']),
        '{{deuda.detalle}}': detalle, '{{dias_atraso}}': str(contexto['dias_atraso']),
        '{{colegio.nombre}}': getattr(cfg, 'nombre_colegio', '') or 'el colegio',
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
