"""Máquinas de estados y excepciones estructuradas del Consejo de Evaluación."""

from rest_framework import status


class ConsejoError(Exception):
    """Excepción de dominio serializable a error estructurado REST."""

    def __init__(self, mensaje, codigo='VALIDACION_ERROR', http_status=status.HTTP_400_BAD_REQUEST, detalles=None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo
        self.http_status = http_status
        self.detalles = detalles or {}

    def to_dict(self):
        return {
            'error': self.mensaje,
            'codigo': self.codigo,
            'detalles': self.detalles,
        }


TRANSICIONES_CONSEJO = {
    'borrador': frozenset({'preparado', 'anulado'}),
    'preparado': frozenset({'en_sesion', 'borrador', 'anulado'}),
    'en_sesion': frozenset({'suspendido', 'cerrado'}),
    'suspendido': frozenset({'en_sesion', 'anulado'}),
    'cerrado': frozenset({'en_sesion'}),  # Requiere política permitir_reapertura + motivo
    'anulado': frozenset(),
}

TRANSICIONES_ESTUDIANTE = {
    'pendiente': frozenset({'en_discusion'}),
    'en_discusion': frozenset({
        'pendiente', 'pendiente_aprobacion', 'revisado_sin_cambios', 'revisado_con_ajustes',
    }),
    'pendiente_aprobacion': frozenset({
        'en_discusion', 'revisado_con_ajustes', 'revisado_sin_cambios',
    }),
    'revisado_sin_cambios': frozenset({'en_discusion'}),
    'revisado_con_ajustes': frozenset({'en_discusion'}),
}

TRANSICIONES_PROPUESTA = {
    'borrador': frozenset({'propuesta', 'retirada'}),
    'propuesta': frozenset({'aprobada', 'rechazada', 'retirada'}),
    'aprobada': frozenset({'retirada'}),
    'rechazada': frozenset(),
    'retirada': frozenset(),
}


def validar_transicion_consejo(estado_actual, estado_destino, *, permitir_reapertura=False, motivo_reapertura=''):
    if estado_destino not in TRANSICIONES_CONSEJO.get(estado_actual, frozenset()):
        raise ConsejoError(
            f'Transición de consejo no permitida: {estado_actual} -> {estado_destino}.',
            codigo='TRANSICION_INVALIDA',
            http_status=status.HTTP_409_CONFLICT,
            detalles={'estado_actual': estado_actual, 'estado_destino': estado_destino},
        )
    if estado_actual == 'cerrado' and estado_destino == 'en_sesion':
        if not permitir_reapertura:
            raise ConsejoError(
                'La configuración vigente no permite reabrir un consejo cerrado.',
                codigo='REAPERTURA_NO_PERMITIDA',
                http_status=status.HTTP_409_CONFLICT,
            )
        if not str(motivo_reapertura or '').strip():
            raise ConsejoError(
                'El motivo de reapertura es obligatorio.',
                codigo='MOTIVO_REQUERIDO',
                http_status=status.HTTP_400_BAD_REQUEST,
            )


def validar_transicion_estudiante(estado_actual, estado_destino):
    if estado_destino == estado_actual:
        return
    if estado_destino not in TRANSICIONES_ESTUDIANTE.get(estado_actual, frozenset()):
        raise ConsejoError(
            f'Transición de estudiante no permitida: {estado_actual} -> {estado_destino}.',
            codigo='TRANSICION_INVALIDA',
            http_status=status.HTTP_409_CONFLICT,
            detalles={'estado_actual': estado_actual, 'estado_destino': estado_destino},
        )


def validar_transicion_propuesta(estado_actual, estado_destino):
    if estado_destino not in TRANSICIONES_PROPUESTA.get(estado_actual, frozenset()):
        raise ConsejoError(
            f'Transición de propuesta no permitida: {estado_actual} -> {estado_destino}.',
            codigo='TRANSICION_INVALIDA',
            http_status=status.HTTP_409_CONFLICT,
            detalles={'estado_actual': estado_actual, 'estado_destino': estado_destino},
        )
