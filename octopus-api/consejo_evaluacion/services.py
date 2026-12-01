"""Servicios de dominio del Consejo de Evaluación Digital (F1–F2 base)."""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework import status

from .models import (
    CouncilAuditLog,
    CouncilConfiguration,
    CouncilParticipant,
    CouncilSession,
    EvaluationCouncil,
)
from .state_machine import ConsejoError, validar_transicion_consejo


def registrar_auditoria(
    council,
    *,
    usuario,
    accion,
    entidad,
    entidad_id=None,
    datos_anteriores=None,
    datos_nuevos=None,
    ip_address=None,
):
    """Registra evento inmutable con secuencia monotónica por consejo."""
    ultimo = (
        CouncilAuditLog.objects.select_for_update()
        .filter(council=council)
        .aggregate(m=Max('secuencia'))['m']
        or 0
    )
    return CouncilAuditLog.objects.create(
        council=council,
        secuencia=ultimo + 1,
        usuario=usuario,
        accion=accion,
        entidad=entidad,
        entidad_id=entidad_id,
        datos_anteriores=datos_anteriores or {},
        datos_nuevos=datos_nuevos or {},
        ip_address=ip_address,
    )


@transaction.atomic
def crear_configuracion_versionada(*, sede, datos, usuario):
    """Crea una nueva versión inmutable de ``CouncilConfiguration`` para la sede."""
    ultima_version = (
        CouncilConfiguration.objects.select_for_update()
        .filter(sede=sede)
        .aggregate(m=Max('version'))['m']
        or 0
    )
    activa = datos.get('activa', True)
    if activa:
        CouncilConfiguration.objects.filter(sede=sede, activa=True).update(activa=False)

    config = CouncilConfiguration(
        sede=sede,
        version=ultima_version + 1,
        creado_por=usuario,
        **datos,
    )
    config.full_clean()
    config.save()
    return config


@transaction.atomic
def crear_consejo(*, sede, periodo, grado, lapso, configuracion, usuario, ip_address=None):
    """Crea un consejo en estado borrador validando coherencia de sede/período/grado/lapso."""
    if periodo.sede_id != sede.id:
        raise ConsejoError('El período escolar no pertenece a la sede seleccionada.')
    if grado.periodo_id != periodo.id:
        raise ConsejoError('La sección no pertenece al período escolar seleccionado.')
    if lapso.periodo_id and lapso.periodo_id != periodo.id:
        raise ConsejoError('El lapso no pertenece al período escolar seleccionado.')
    if configuracion.sede_id != sede.id:
        raise ConsejoError('La configuración no pertenece a la sede seleccionada.')

    existente = EvaluationCouncil.objects.filter(
        sede=sede,
        periodo=periodo,
        grado=grado,
        lapso=lapso,
        estado__in=('borrador', 'preparado', 'en_sesion', 'suspendido'),
    ).exists()
    if existente:
        raise ConsejoError(
            'Ya existe un consejo activo para esta sección y lapso.',
            codigo='CONSEJO_ACTIVO_DUPLICADO',
            http_status=status.HTTP_409_CONFLICT,
        )

    council = EvaluationCouncil(
        sede=sede,
        periodo=periodo,
        grado=grado,
        lapso=lapso,
        configuracion=configuracion,
        estado='borrador',
        creado_por=usuario,
    )
    council.full_clean()
    council.save()

    CouncilParticipant.objects.get_or_create(
        council=council,
        usuario=usuario,
        defaults={'rol_consejo': 'coordinador', 'presente': True, 'invitado_por': usuario},
    )
    registrar_auditoria(
        council,
        usuario=usuario,
        accion='consejo_creado',
        entidad='EvaluationCouncil',
        entidad_id=council.id,
        datos_nuevos={'estado': council.estado, 'configuracion_id': configuracion.id, 'version': configuracion.version},
        ip_address=ip_address,
    )
    return council


@transaction.atomic
def iniciar_sesion_consejo(council, *, usuario, ip_address=None):
    """Congela ``configuracion_snapshot`` y transiciona a ``en_sesion``."""
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    validar_transicion_consejo(council.estado, 'en_sesion')

    estado_anterior = council.estado
    if not council.configuracion_snapshot:
        council.configuracion_snapshot = council.configuracion.to_snapshot_dict()

    council.estado = 'en_sesion'
    council.version += 1
    council.save(update_fields=['configuracion_snapshot', 'estado', 'version', 'actualizado_en'])

    numero = (CouncilSession.objects.filter(council=council).aggregate(m=Max('numero'))['m'] or 0) + 1
    sesion = CouncilSession.objects.create(
        council=council,
        numero=numero,
        estado='abierta',
        iniciada_por=usuario,
    )
    registrar_auditoria(
        council,
        usuario=usuario,
        accion='sesion_iniciada',
        entidad='CouncilSession',
        entidad_id=sesion.id,
        datos_anteriores={'estado': estado_anterior},
        datos_nuevos={
            'estado': council.estado,
            'sesion_numero': sesion.numero,
            'config_version_congelada': council.configuracion_snapshot.get('version'),
        },
        ip_address=ip_address,
    )
    return council, sesion


@transaction.atomic
def suspender_sesion_consejo(council, *, usuario, ip_address=None):
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    validar_transicion_consejo(council.estado, 'suspendido')

    estado_anterior = council.estado
    council.estado = 'suspendido'
    council.version += 1
    council.save(update_fields=['estado', 'version', 'actualizado_en'])

    ahora = timezone.now()
    sesion = council.sessions.filter(estado='abierta').order_by('-numero').first()
    if sesion:
        sesion.estado = 'suspendida'
        sesion.suspendida_en = ahora
        sesion.version += 1
        sesion.save(update_fields=['estado', 'suspendida_en', 'version'])

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='sesion_suspendida',
        entidad='EvaluationCouncil',
        entidad_id=council.id,
        datos_anteriores={'estado': estado_anterior},
        datos_nuevos={'estado': council.estado},
        ip_address=ip_address,
    )
    return council


@transaction.atomic
def reanudar_sesion_consejo(council, *, usuario, ip_address=None):
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    validar_transicion_consejo(council.estado, 'en_sesion')

    estado_anterior = council.estado
    council.estado = 'en_sesion'
    council.version += 1
    council.save(update_fields=['estado', 'version', 'actualizado_en'])

    sesion = council.sessions.filter(estado='suspendida').order_by('-numero').first()
    if sesion:
        sesion.estado = 'abierta'
        sesion.version += 1
        sesion.save(update_fields=['estado', 'version'])
    else:
        numero = (CouncilSession.objects.filter(council=council).aggregate(m=Max('numero'))['m'] or 0) + 1
        sesion = CouncilSession.objects.create(
            council=council, numero=numero, estado='abierta', iniciada_por=usuario,
        )

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='sesion_reanudada',
        entidad='EvaluationCouncil',
        entidad_id=council.id,
        datos_anteriores={'estado': estado_anterior},
        datos_nuevos={'estado': council.estado, 'sesion_id': sesion.id},
        ip_address=ip_address,
    )
    return council, sesion
