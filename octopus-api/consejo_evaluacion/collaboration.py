"""Servicios de colaboración, propuestas, aprobaciones y bloqueo por materia (Fase F5).

Garantías:
- Persiste primero dentro de ``transaction.atomic()`` y registra ``CouncilAuditLog``
  con secuencia monotónica (soporte nativo para SSE/delta sync sin pérdida).
- Nunca muta ``academico.Nota`` ni ``academico.NotaItemEvaluacion``.
- Valida límites, redondeo, escala, fundamento académico y política de aprobación
  en servidor usando ``council.configuracion_efectiva``.
"""

from decimal import Decimal, InvalidOperation

from django.db import transaction
from rest_framework import status

from academico.permissions import rol_usuario

from .models import (
    AdjustmentApproval,
    AdjustmentProposal,
    CouncilStudent,
    EvaluationCouncil,
    GradeAdjustment,
    GradeSnapshot,
)
from .permissions import es_gestor_consejo, puede_editar_materia_en_consejo
from .preparation import cuantizar
from .services import registrar_auditoria
from .state_machine import ConsejoError, validar_transicion_propuesta


def _es_docente_de_materia(user, council, materia):
    if materia.docente_id == user.id and materia.activa:
        return True
    return council.participants.filter(
        usuario=user, rol_consejo='docente', materias_autorizadas=materia,
    ).exists()


def recalcular_promedios_estudiante(cs, cfg):
    """Recalcula promedio_ajustado y materias_reprobadas_ajustado con Decimal exacto."""
    umbral = Decimal(str(cfg['umbral_aprobatorio']))
    decimales = int(cfg.get('decimales_calculo', 2))
    redondeo_prom = cfg.get('redondeo_promedio', 'ROUND_HALF_UP')

    snapshots = list(cs.snapshots.select_related('materia').all())
    ajustes_map = {
        aj.snapshot_id: aj for aj in GradeAdjustment.objects.filter(council_student=cs)
    }

    valores = []
    reprobadas = 0
    for snap in snapshots:
        if snap.tipo_evaluacion != 'numerica' or snap.nota_original is None:
            continue
        aj = ajustes_map.get(snap.id)
        nota_ef = aj.nota_ajustada if aj else snap.nota_original
        if snap.cuenta_para_promedio:
            valores.append(Decimal(str(nota_ef)))
        if Decimal(str(nota_ef)) < umbral:
            reprobadas += 1

    cs.promedio_ajustado = (
        cuantizar(sum(valores) / Decimal(len(valores)), decimales, redondeo_prom)
        if valores
        else None
    )
    cs.materias_reprobadas_ajustado = reprobadas
    return cs


def _validar_limites_ajuste(cs, snapshot, nota_propuesta_raw, fundamento, cfg):
    if snapshot.bloqueada_por_docente:
        raise ConsejoError(
            'La materia está bloqueada por el docente y no admite ajustes.',
            codigo='MATERIA_BLOQUEADA',
            http_status=status.HTTP_409_CONFLICT,
        )
    if snapshot.tipo_evaluacion != 'numerica' or snapshot.nota_original is None:
        raise ConsejoError(
            'Solo se admiten propuestas numéricas sobre materias con calificación original.',
            codigo='MATERIA_NO_ELEGIBLE',
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        nota_prop = Decimal(str(nota_propuesta_raw))
    except (InvalidOperation, TypeError, ValueError):
        raise ConsejoError('La calificación propuesta debe ser un número válido.', codigo='VALIDACION_ERROR')

    decimales = int(cfg.get('decimales_calculo', 2))
    redondeo = cfg.get('metodo_redondeo', 'ROUND_HALF_UP')
    nota_prop = cuantizar(nota_prop, decimales, redondeo)
    nota_orig = Decimal(str(snapshot.nota_original))
    diff = nota_prop - nota_orig

    escala_min = Decimal(str(cfg['escala_minima']))
    escala_max = Decimal(str(cfg['escala_maxima']))
    max_mat = Decimal(str(cfg['max_ajuste_por_materia']))
    max_est = Decimal(str(cfg['max_ajuste_por_estudiante']))
    permitir_neg = bool(cfg.get('permitir_ajustes_negativos', False))
    requiere_fund = bool(cfg.get('requiere_fundamento_academico', True))

    if nota_prop < escala_min or nota_prop > escala_max:
        raise ConsejoError(
            f'La calificación propuesta ({nota_prop}) está fuera de la escala {escala_min}–{escala_max}.',
            codigo='FUERA_DE_ESCALA',
        )
    if diff == 0:
        raise ConsejoError('La calificación propuesta es igual a la nota original.', codigo='SIN_CAMBIOS')
    if diff < 0 and not permitir_neg:
        raise ConsejoError(
            'La configuración vigente no permite ajustes negativos.',
            codigo='AJUSTE_NEGATIVO_NO_PERMITIDO',
        )
    if abs(diff) > max_mat:
        raise ConsejoError(
            f'El ajuste ({diff}) supera el máximo permitido por materia ({max_mat}).',
            codigo='LIMITE_MATERIA_EXCEDIDO',
        )

    # Sumar ajustes absolutos ya aprobados en otras materias del mismo estudiante
    otros_ajustes = sum(
        (abs(Decimal(str(a.diferencia))) for a in GradeAdjustment.objects.filter(council_student=cs).exclude(snapshot=snapshot)),
        Decimal('0'),
    )
    if otros_ajustes + abs(diff) > max_est:
        raise ConsejoError(
            f'El total de ajustes del estudiante ({otros_ajustes + abs(diff)}) supera el máximo permitido ({max_est}).',
            codigo='LIMITE_ESTUDIANTE_EXCEDIDO',
        )

    fundamento_limpio = str(fundamento or '').strip()
    if requiere_fund and not fundamento_limpio:
        raise ConsejoError(
            'El fundamento académico es obligatorio para proponer un ajuste.',
            codigo='FUNDAMENTO_REQUERIDO',
        )
    return nota_prop, diff, fundamento_limpio


@transaction.atomic
def crear_propuesta_ajuste(
    council,
    *,
    snapshot_id,
    nota_propuesta,
    fundamento_academico,
    usuario,
    origen_sugerencia=False,
    idempotency_key=None,
    expected_version=None,
    ip_address=None,
):
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    if council.estado != 'en_sesion':
        raise ConsejoError(
            'Solo se pueden crear propuestas mientras el consejo está en sesión.',
            codigo='CONSEJO_NO_EN_SESION',
            http_status=status.HTTP_409_CONFLICT,
        )

    snapshot = (
        GradeSnapshot.objects.select_related('council_student', 'materia')
        .filter(pk=snapshot_id, council_student__council=council)
        .first()
    )
    if not snapshot:
        raise ConsejoError('Snapshot de materia no encontrado en este consejo.', codigo='NO_ENCONTRADO', http_status=404)

    if not puede_editar_materia_en_consejo(usuario, council, snapshot.materia):
        raise ConsejoError(
            'No tienes autorización para proponer ajustes en esta materia.',
            codigo='MATERIA_NO_AUTORIZADA',
            http_status=status.HTTP_403_FORBIDDEN,
        )

    cs = CouncilStudent.objects.select_for_update().get(pk=snapshot.council_student_id)
    if expected_version is not None and cs.version != int(expected_version):
        raise ConsejoError(
            'El estudiante fue modificado por otro participante. Actualiza antes de proponer.',
            codigo='VERSION_CONFLICT',
            http_status=status.HTTP_409_CONFLICT,
            detalles={'expected_version': int(expected_version), 'current_version': cs.version},
        )

    # Idempotencia por clave a nivel de propuesta
    if idempotency_key:
        existente = AdjustmentProposal.objects.filter(
            council_student=cs, idempotency_key=idempotency_key,
        ).first()
        if existente:
            return existente, cs, False

    cfg = council.configuracion_efectiva
    nota_prop, diff, fundamento_limpio = _validar_limites_ajuste(
        cs, snapshot, nota_propuesta, fundamento_academico, cfg,
    )

    propuesta = AdjustmentProposal.objects.create(
        council_student=cs,
        snapshot=snapshot,
        materia=snapshot.materia,
        nota_original=snapshot.nota_original,
        nota_propuesta=nota_prop,
        diferencia=diff,
        fundamento_academico=fundamento_limpio,
        origen_sugerencia=bool(origen_sugerencia),
        estado='propuesta',
        propuesto_por=usuario,
        idempotency_key=idempotency_key or None,
    )

    if cs.estado in ('pendiente', 'en_discusion', 'revisado_sin_cambios'):
        cs.estado = 'pendiente_aprobacion'
    cs.version += 1
    cs.actualizado_por = usuario
    cs.save(update_fields=['estado', 'version', 'actualizado_por', 'actualizado_en'])

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='propuesta_creada',
        entidad='AdjustmentProposal',
        entidad_id=propuesta.id,
        datos_nuevos={
            'council_student_id': cs.id,
            'materia_id': snapshot.materia_id,
            'nota_original': str(snapshot.nota_original),
            'nota_propuesta': str(nota_prop),
            'diferencia': str(diff),
            'student_version': cs.version,
        },
        ip_address=ip_address,
    )
    return propuesta, cs, True


@transaction.atomic
def decidir_propuesta_ajuste(
    council,
    *,
    proposal_id,
    decision,
    comentario='',
    usuario,
    ip_address=None,
):
    if decision not in ('aprobada', 'rechazada'):
        raise ConsejoError('La decisión debe ser "aprobada" o "rechazada".', codigo='VALIDACION_ERROR')

    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    if council.estado != 'en_sesion':
        raise ConsejoError(
            'Solo se pueden decidir propuestas mientras el consejo está en sesión.',
            codigo='CONSEJO_NO_EN_SESION',
            http_status=status.HTTP_409_CONFLICT,
        )

    propuesta = (
        AdjustmentProposal.objects.select_for_update()
        .select_related('council_student', 'snapshot', 'materia')
        .filter(pk=proposal_id, council_student__council=council)
        .first()
    )
    if not propuesta:
        raise ConsejoError('Propuesta no encontrada.', codigo='NO_ENCONTRADO', http_status=404)

    validar_transicion_propuesta(propuesta.estado, decision)

    cfg = council.configuracion_efectiva
    politica = cfg.get('politica_aprobacion', 'docente_requerido')
    es_docente_titular = _es_docente_de_materia(usuario, council, propuesta.materia)
    es_gestor = es_gestor_consejo(usuario)
    rol_u = rol_usuario(usuario) or ('superuser' if usuario.is_superuser else 'desconocido')

    # Validar quién puede decidir según política
    if decision == 'aprobada':
        if politica == 'docente_requerido':
            if not (es_docente_titular or usuario.is_superuser or rol_u == 'director'):
                raise ConsejoError(
                    'La política vigente exige aprobación del docente titular de la materia.',
                    codigo='APROBACION_DOCENTE_REQUERIDA',
                    http_status=status.HTTP_403_FORBIDDEN,
                )
        elif politica == 'doble_confirmacion':
            if not (es_docente_titular or es_gestor):
                raise ConsejoError(
                    'No tienes permisos para aprobar esta propuesta.',
                    codigo='PERMISO_DENEGADO',
                    http_status=status.HTTP_403_FORBIDDEN,
                )
        else:  # coordinador_o_docente
            if not (es_docente_titular or es_gestor):
                raise ConsejoError(
                    'No tienes permisos para aprobar esta propuesta.',
                    codigo='PERMISO_DENEGADO',
                    http_status=status.HTTP_403_FORBIDDEN,
                )
    else:
        if not (es_docente_titular or es_gestor):
            raise ConsejoError(
                'No tienes permisos para rechazar esta propuesta.',
                codigo='PERMISO_DENEGADO',
                http_status=status.HTTP_403_FORBIDDEN,
            )

    cs = CouncilStudent.objects.select_for_update().get(pk=propuesta.council_student_id)
    rol_decisor = 'docente' if es_docente_titular and not es_gestor else rol_u

    # Evitar doble aprobación por el mismo usuario (AUD-01)
    if decision == 'aprobada' and propuesta.approvals.filter(decidido_por=usuario, decision='aprobada').exists():
        raise ConsejoError(
            'Ya registraste tu aprobación para esta propuesta.',
            codigo='APROBACION_DUPLICADA',
            http_status=status.HTTP_409_CONFLICT,
        )

    aprobacion = AdjustmentApproval.objects.create(
        proposal=propuesta,
        decision=decision,
        comentario=str(comentario or '').strip(),
        decidido_por=usuario,
        rol_decisor=rol_decisor,
    )

    ajuste_creado = None
    if decision == 'rechazada':
        propuesta.estado = 'rechazada'
        propuesta.version += 1
        propuesta.save(update_fields=['estado', 'version'])
    else:
        # Verificar política: en doble_confirmacion exige DOS usuarios distintos
        # (docente titular real de la materia + gestor distinto; superuser no cuenta como docente).
        aprobaciones_ok = list(propuesta.approvals.filter(decision='aprobada').select_related('decidido_por'))
        docentes_ids = {
            a.decidido_por_id
            for a in aprobaciones_ok
            if _es_docente_de_materia(a.decidido_por, council, propuesta.materia)
        }
        gestores_ids = {
            a.decidido_por_id
            for a in aprobaciones_ok
            if es_gestor_consejo(a.decidido_por)
        }

        cumplida = True
        if politica == 'doble_confirmacion':
            cumplida = any(d_id != g_id for d_id in docentes_ids for g_id in gestores_ids)

        if cumplida:
            # Re-validar límites en servidor al aprobar (defensa contra carrera entre propuestas)
            _validar_limites_ajuste(
                cs, propuesta.snapshot, propuesta.nota_propuesta, propuesta.fundamento_academico, cfg,
            )
            propuesta.estado = 'aprobada'
            propuesta.version += 1
            propuesta.save(update_fields=['estado', 'version'])

            ajuste_creado, _ = GradeAdjustment.objects.update_or_create(
                snapshot=propuesta.snapshot,
                defaults={
                    'council_student': cs,
                    'proposal': propuesta,
                    'nota_original': propuesta.nota_original,
                    'nota_ajustada': propuesta.nota_propuesta,
                    'diferencia': propuesta.diferencia,
                    'fundamento_academico': propuesta.fundamento_academico,
                    'aprobado_por': usuario,
                },
            )
            recalcular_promedios_estudiante(cs, cfg)

    # Actualizar estado del estudiante si ya no quedan propuestas pendientes
    quedan_pendientes = AdjustmentProposal.objects.filter(
        council_student=cs, estado='propuesta',
    ).exists()
    if not quedan_pendientes:
        tiene_ajustes = GradeAdjustment.objects.filter(council_student=cs).exists()
        cs.estado = 'revisado_con_ajustes' if tiene_ajustes else 'en_discusion'
    cs.version += 1
    cs.actualizado_por = usuario
    cs.save(update_fields=[
        'estado', 'promedio_ajustado', 'materias_reprobadas_ajustado',
        'version', 'actualizado_por', 'actualizado_en',
    ])

    registrar_auditoria(
        council,
        usuario=usuario,
        accion=f'propuesta_{decision}',
        entidad='AdjustmentProposal',
        entidad_id=propuesta.id,
        datos_nuevos={
            'decision': decision,
            'estado_propuesta': propuesta.estado,
            'ajuste_aplicado': ajuste_creado is not None,
            'council_student_id': cs.id,
            'student_version': cs.version,
        },
        ip_address=ip_address,
    )
    return propuesta, aprobacion, ajuste_creado, cs


@transaction.atomic
def cambiar_bloqueo_snapshot(council, *, snapshot_id, bloqueada, motivo='', usuario, ip_address=None):
    council = EvaluationCouncil.objects.select_for_update().get(pk=council.pk)
    if council.estado in ('cerrado', 'anulado'):
        raise ConsejoError('El consejo está cerrado o anulado.', codigo='CONSEJO_CERRADO', http_status=409)

    snapshot = (
        GradeSnapshot.objects.select_for_update()
        .select_related('council_student', 'materia')
        .filter(pk=snapshot_id, council_student__council=council)
        .first()
    )
    if not snapshot:
        raise ConsejoError('Snapshot no encontrado.', codigo='NO_ENCONTRADO', http_status=404)

    if not puede_editar_materia_en_consejo(usuario, council, snapshot.materia):
        raise ConsejoError(
            'No tienes autorización para bloquear o desbloquear esta materia.',
            codigo='MATERIA_NO_AUTORIZADA',
            http_status=status.HTTP_403_FORBIDDEN,
        )

    snapshot.bloqueada_por_docente = bool(bloqueada)
    snapshot.bloqueada_por = usuario if bloqueada else None
    snapshot.motivo_bloqueo = str(motivo or '').strip() if bloqueada else ''
    snapshot.save(update_fields=['bloqueada_por_docente', 'bloqueada_por', 'motivo_bloqueo'])

    registrar_auditoria(
        council,
        usuario=usuario,
        accion='materia_bloqueada' if bloqueada else 'materia_desbloqueada',
        entidad='GradeSnapshot',
        entidad_id=snapshot.id,
        datos_nuevos={
            'materia_id': snapshot.materia_id,
            'bloqueada': snapshot.bloqueada_por_docente,
            'motivo': snapshot.motivo_bloqueo,
        },
        ip_address=ip_address,
    )
    return snapshot
