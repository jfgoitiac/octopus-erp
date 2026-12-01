"""Utilidades de concurrencia optimista e idempotencia para el Consejo."""

import hashlib
import json

from rest_framework import status

from .models import CouncilIdempotencyRecord
from .state_machine import ConsejoError


def validar_version_esperada(instancia, request_data, headers=None):
    """Valida ``expected_version`` (body) o ``If-Match`` (header) si se suministran."""
    esperada = None
    if isinstance(request_data, dict) and 'expected_version' in request_data:
        esperada = request_data.get('expected_version')
    elif headers and headers.get('If-Match'):
        raw = str(headers.get('If-Match')).strip().strip('"')
        if raw.startswith('W/'):
            raw = raw[2:].strip('"')
        esperada = raw

    if esperada is None or esperada == '':
        return

    try:
        esperada_int = int(esperada)
    except (TypeError, ValueError):
        raise ConsejoError(
            'La versión esperada (expected_version / If-Match) debe ser un entero.',
            codigo='VALIDACION_ERROR',
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    if instancia.version != esperada_int:
        raise ConsejoError(
            'El registro fue modificado por otro usuario. Recarga antes de guardar.',
            codigo='VERSION_CONFLICT',
            http_status=status.HTTP_409_CONFLICT,
            detalles={
                'expected_version': esperada_int,
                'current_version': instancia.version,
                'current_state': getattr(instancia, 'estado', None),
            },
        )


def calcular_hash_payload(payload):
    serializado = json.dumps(payload or {}, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(serializado.encode('utf-8')).hexdigest()


def obtener_respuesta_idempotente(usuario, endpoint, idempotency_key, payload):
    """Retorna (status_code, response_body) si la clave ya fue procesada."""
    if not idempotency_key:
        return None
    registro = CouncilIdempotencyRecord.objects.filter(
        usuario=usuario,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
    ).first()
    if registro is None:
        return None
    hash_actual = calcular_hash_payload(payload)
    if registro.request_hash != hash_actual:
        raise ConsejoError(
            'La clave Idempotency-Key ya fue usada con una solicitud diferente.',
            codigo='IDEMPOTENCY_CONFLICT',
            http_status=status.HTTP_409_CONFLICT,
        )
    return registro.status_code, registro.response_body


def registrar_respuesta_idempotente(sede, usuario, endpoint, idempotency_key, payload, status_code, response_body):
    if not idempotency_key:
        return
    CouncilIdempotencyRecord.objects.get_or_create(
        usuario=usuario,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        defaults={
            'sede': sede,
            'request_hash': calcular_hash_payload(payload),
            'status_code': status_code,
            'response_body': response_body,
        },
    )
