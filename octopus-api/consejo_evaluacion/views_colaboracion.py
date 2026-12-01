"""Vistas REST de colaboración, propuestas, aprobaciones y delta sync (Fase F5)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .collaboration import (
    cambiar_bloqueo_snapshot,
    crear_propuesta_ajuste,
    decidir_propuesta_ajuste,
)
from .models import AdjustmentProposal, CouncilAuditLog, EvaluationCouncil
from .permissions import IsConsejoRead, puede_acceder_consejo
from .serializers import (
    AdjustmentApprovalSerializer,
    AdjustmentProposalSerializer,
    CouncilAuditLogSerializer,
    GradeAdjustmentSerializer,
)
from .state_machine import ConsejoError
from .views import _client_ip, _manejar_error


class EvaluationCouncilPropuestasView(APIView):
    """GET: lista propuestas del consejo; POST: crea propuesta de ajuste."""
    permission_classes = [IsConsejoRead]

    def get(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        qs = (
            AdjustmentProposal.objects.filter(council_student__council=council)
            .select_related('materia', 'propuesto_por', 'council_student__alumno')
            .prefetch_related('approvals__decidido_por')
        )
        estado = request.query_params.get('estado')
        if estado:
            qs = qs.filter(estado=estado)
        return Response(AdjustmentProposalSerializer(qs, many=True).data)

    def post(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        snapshot_id = request.data.get('snapshot_id')
        if not snapshot_id:
            return Response(
                {'error': 'Se requiere snapshot_id.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        idem_key = request.headers.get('Idempotency-Key') or request.data.get('idempotency_key')
        try:
            propuesta, cs, created = crear_propuesta_ajuste(
                council,
                snapshot_id=snapshot_id,
                nota_propuesta=request.data.get('nota_propuesta'),
                fundamento_academico=request.data.get('fundamento_academico', ''),
                usuario=request.user,
                origen_sugerencia=bool(request.data.get('origen_sugerencia', False)),
                idempotency_key=idem_key,
                expected_version=request.data.get('expected_version'),
                ip_address=_client_ip(request),
            )
        except ConsejoError as exc:
            return _manejar_error(exc)

        return Response(
            {
                'proposal': AdjustmentProposalSerializer(propuesta).data,
                'student': {'id': cs.id, 'estado': cs.estado, 'version': cs.version},
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class EvaluationCouncilPropuestaDecidirView(APIView):
    """POST: aprueba o rechaza una propuesta de ajuste según política vigente."""
    permission_classes = [IsConsejoRead]

    def post(self, request, pk, prop_id):
        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        try:
            propuesta, aprobacion, ajuste, cs = decidir_propuesta_ajuste(
                council,
                proposal_id=prop_id,
                decision=request.data.get('decision'),
                comentario=request.data.get('comentario', ''),
                usuario=request.user,
                ip_address=_client_ip(request),
            )
        except ConsejoError as exc:
            return _manejar_error(exc)

        return Response({
            'proposal': AdjustmentProposalSerializer(propuesta).data,
            'approval': AdjustmentApprovalSerializer(aprobacion).data,
            'adjustment': GradeAdjustmentSerializer(ajuste).data if ajuste else None,
            'student': {
                'id': cs.id,
                'estado': cs.estado,
                'promedio_ajustado': str(cs.promedio_ajustado) if cs.promedio_ajustado is not None else None,
                'materias_reprobadas_ajustado': cs.materias_reprobadas_ajustado,
                'version': cs.version,
            },
        })


class EvaluationCouncilSnapshotBloqueoView(APIView):
    """POST: bloquea o desbloquea una materia de un estudiante (docente titular o gestor)."""
    permission_classes = [IsConsejoRead]

    def post(self, request, pk, snap_id):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        try:
            snap = cambiar_bloqueo_snapshot(
                council,
                snapshot_id=snap_id,
                bloqueada=bool(request.data.get('bloqueada', True)),
                motivo=request.data.get('motivo', ''),
                usuario=request.user,
                ip_address=_client_ip(request),
            )
        except ConsejoError as exc:
            return _manejar_error(exc)

        return Response({
            'snapshot_id': snap.id,
            'bloqueada_por_docente': snap.bloqueada_por_docente,
            'motivo_bloqueo': snap.motivo_bloqueo,
        })


class EvaluationCouncilEventosView(APIView):
    """GET: feed incremental versionado de eventos del consejo (ADR-007 delta sync)."""
    permission_classes = [IsConsejoRead]

    def get(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        try:
            desde = int(request.query_params.get('desde_secuencia', 0))
        except (TypeError, ValueError):
            desde = 0

        eventos_qs = (
            CouncilAuditLog.objects.filter(council=council, secuencia__gt=desde)
            .select_related('usuario')
            .order_by('secuencia')[:100]
        )
        eventos = list(eventos_qs)
        ultima_seq = eventos[-1].secuencia if eventos else desde

        return Response({
            'council_id': council.id,
            'council_estado': council.estado,
            'council_version': council.version,
            'ultima_secuencia': ultima_seq,
            'eventos': CouncilAuditLogSerializer(eventos, many=True).data,
        })


class EvaluationCouncilSyncView(APIView):
    """POST: sincronización batch idempotente del outbox offline (Fase F6)."""
    permission_classes = [IsConsejoRead]

    def post(self, request, pk):
        from django.db import transaction
        from .models import CouncilStudent
        from .permissions import es_gestor_consejo
        from .services import registrar_auditoria
        from .state_machine import validar_transicion_estudiante

        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        operaciones = request.data.get('operaciones')
        if not isinstance(operaciones, list):
            return Response(
                {'error': 'Se requiere una lista de operaciones.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        resultados = []
        for op in operaciones:
            idem_key = str(op.get('idempotency_key') or '').strip()
            tipo = op.get('tipo')
            payload = op.get('payload') or {}
            base_version = op.get('base_version')

            if not idem_key:
                resultados.append({
                    'idempotency_key': '',
                    'estado': 'error',
                    'codigo': 'IDEMPOTENCY_KEY_REQUERIDA',
                    'detalle': 'Cada operación offline debe incluir idempotency_key.',
                })
                continue

            if tipo == 'propuesta':
                try:
                    propuesta, cs, created = crear_propuesta_ajuste(
                        council,
                        snapshot_id=payload.get('snapshot_id'),
                        nota_propuesta=payload.get('nota_propuesta'),
                        fundamento_academico=payload.get('fundamento_academico', ''),
                        usuario=request.user,
                        origen_sugerencia=bool(payload.get('origen_sugerencia', False)),
                        idempotency_key=idem_key,
                        expected_version=base_version,
                        ip_address=_client_ip(request),
                    )
                    resultados.append({
                        'idempotency_key': idem_key,
                        'estado': 'sincronizado' if created else 'duplicado',
                        'codigo': 'OK',
                        'proposal_id': propuesta.id,
                        'student_version': cs.version,
                    })
                except ConsejoError as exc:
                    estado_res = 'conflicto' if exc.codigo == 'VERSION_CONFLICT' else 'error'
                    resultados.append({
                        'idempotency_key': idem_key,
                        'estado': estado_res,
                        'codigo': exc.codigo,
                        'detalle': exc.mensaje,
                        'detalles': exc.detalles,
                    })
            elif tipo == 'estado_estudiante':
                from .idempotency import (
                    obtener_respuesta_idempotente,
                    registrar_respuesta_idempotente,
                )

                if not es_gestor_consejo(request.user):
                    resultados.append({
                        'idempotency_key': idem_key,
                        'estado': 'error',
                        'codigo': 'PERMISO_DENEGADO',
                        'detalle': 'Solo coordinadores/gestores pueden cambiar el estado del estudiante.',
                    })
                    continue
                endpoint_sync = f'SYNC_ESTADO:{council.id}'
                payload_hash_input = {'payload': payload, 'base_version': base_version}
                try:
                    with transaction.atomic():
                        previo = obtener_respuesta_idempotente(
                            request.user, endpoint_sync, idem_key, payload_hash_input,
                        )
                        if previo is not None:
                            resultados.append({
                                **previo[1],
                                'estado': 'duplicado',
                            })
                            continue

                        cs = CouncilStudent.objects.select_for_update().filter(
                            pk=payload.get('student_id'), council=council,
                        ).first()
                        if not cs:
                            raise ConsejoError('Estudiante no encontrado.', codigo='NO_ENCONTRADO', http_status=404)
                        if base_version is not None and cs.version != int(base_version):
                            raise ConsejoError(
                                'Conflicto de versión en estudiante.',
                                codigo='VERSION_CONFLICT',
                                http_status=409,
                                detalles={'current_version': cs.version, 'current_state': cs.estado},
                            )
                        validar_transicion_estudiante(cs.estado, payload.get('estado', cs.estado))
                        cs.estado = payload.get('estado', cs.estado)
                        if 'observacion_consejo' in payload:
                            cs.observacion_consejo = str(payload.get('observacion_consejo') or '').strip()
                        cs.version += 1
                        cs.actualizado_por = request.user
                        cs.save(update_fields=['estado', 'observacion_consejo', 'version', 'actualizado_por', 'actualizado_en'])
                        registrar_auditoria(
                            council,
                            usuario=request.user,
                            accion='sync_estado_estudiante',
                            entidad='CouncilStudent',
                            entidad_id=cs.id,
                            datos_nuevos={'estado': cs.estado, 'version': cs.version, 'idempotency_key': idem_key},
                            ip_address=_client_ip(request),
                        )
                        res_item = {
                            'idempotency_key': idem_key,
                            'estado': 'sincronizado',
                            'codigo': 'OK',
                            'student_version': cs.version,
                        }
                        registrar_respuesta_idempotente(
                            council.sede,
                            request.user,
                            endpoint_sync,
                            idem_key,
                            payload_hash_input,
                            200,
                            res_item,
                        )
                    resultados.append(res_item)
                except ConsejoError as exc:
                    resultados.append({
                        'idempotency_key': idem_key,
                        'estado': 'conflicto' if exc.codigo in ('VERSION_CONFLICT', 'IDEMPOTENCY_CONFLICT') else 'error',
                        'codigo': exc.codigo,
                        'detalle': exc.mensaje,
                        'detalles': exc.detalles,
                    })
            else:
                resultados.append({
                    'idempotency_key': idem_key,
                    'estado': 'error',
                    'codigo': 'TIPO_OPERACION_INVALIDO',
                    'detalle': f'Tipo de operación no soportado: {tipo}',
                })

        return Response({'council_id': council.id, 'resultados': resultados})
