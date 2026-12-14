"""Vistas de Matriz interactiva, Ficha académica y control de sesión (Fase F3)."""

from collections import Counter
from decimal import Decimal

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from academico.services import calcular_rendimiento_alumno

from .idempotency import validar_version_esperada
from .models import CouncilStudent, EvaluationCouncil
from .permissions import (
    IsConsejoGestion,
    IsConsejoRead,
    puede_acceder_consejo,
    puede_editar_materia_en_consejo,
)
from .preparation import diagnosticar_preparacion_consejo
from .serializers import (
    AdjustmentProposalSerializer,
    CouncilSessionSerializer,
    EvaluationCouncilSerializer,
)
from .services import registrar_auditoria
from .state_machine import ConsejoError, validar_transicion_estudiante
from .views import _client_ip, _manejar_error


def construir_payload_matriz(council, usuario):
    """Construye el contrato de la matriz interactiva evitando N+1 queries."""
    estudiantes = list(
        CouncilStudent.objects.filter(council=council)
        .select_related('alumno', 'actualizado_por')
        .prefetch_related(
            'snapshots__materia__docente',
            'snapshots__adjustment',
            'proposals__propuesto_por',
        )
        .order_by('orden', 'alumno__apellido', 'alumno__nombre')
    )

    materias_map = {}
    filas = []
    conteo_estados = Counter()

    for cs in estudiantes:
        conteo_estados[cs.estado] += 1
        propuestas_pendientes_por_snap = Counter()
        for prop in cs.proposals.all():
            if prop.estado == 'propuesta':
                propuestas_pendientes_por_snap[prop.snapshot_id] += 1

        celdas = {}
        for snap in cs.snapshots.all():
            mat = snap.materia
            if mat.id not in materias_map:
                materias_map[mat.id] = {
                    'id': mat.id,
                    'nombre': mat.nombre,
                    'codigo': mat.codigo,
                    'tipo_evaluacion': snap.tipo_evaluacion,
                    'cuenta_para_promedio': snap.cuenta_para_promedio,
                    'docente_id': mat.docente_id,
                    'docente_nombre': mat.docente.nombre_completo if mat.docente else None,
                    'puede_editar': puede_editar_materia_en_consejo(usuario, council, mat),
                }
            ajuste = getattr(snap, 'adjustment', None)
            nota_orig = str(snap.nota_original) if snap.nota_original is not None else None
            nota_aj = str(ajuste.nota_ajustada) if ajuste is not None else nota_orig
            diferencia = str(ajuste.diferencia) if ajuste is not None else '0.00'
            celdas[str(mat.id)] = {
                'snapshot_id': snap.id,
                'materia_id': mat.id,
                'nota_original': nota_orig,
                'nota_literal_original': snap.nota_literal_original,
                'nota_ajustada': nota_aj,
                'diferencia': diferencia,
                'tiene_ajuste': ajuste is not None,
                'fundamento_academico': ajuste.fundamento_academico if ajuste else '',
                'bloqueada_por_docente': snap.bloqueada_por_docente,
                'motivo_bloqueo': snap.motivo_bloqueo,
                'estado_origen': snap.estado_origen,
                'propuestas_pendientes': propuestas_pendientes_por_snap.get(snap.id, 0),
            }

        filas.append({
            'id': cs.id,
            'alumno_id': cs.alumno_id,
            'alumno_nombre': f'{cs.alumno.apellido}, {cs.alumno.nombre}',
            'alumno_cedula': cs.alumno.cedula_escolar,
            'orden': cs.orden,
            'estado': cs.estado,
            'promedio_original': str(cs.promedio_original) if cs.promedio_original is not None else None,
            'promedio_ajustado': str(cs.promedio_ajustado) if cs.promedio_ajustado is not None else None,
            'materias_reprobadas_original': cs.materias_reprobadas_original,
            'materias_reprobadas_ajustado': cs.materias_reprobadas_ajustado,
            'asistencia_porcentaje': str(cs.asistencia_porcentaje) if cs.asistencia_porcentaje is not None else None,
            'observacion_consejo': cs.observacion_consejo,
            'version': cs.version,
            'celdas': celdas,
        })

    materias_ordenadas = sorted(materias_map.values(), key=lambda m: (m['nombre'].lower(), m['id']))
    total = len(filas)
    revisados = conteo_estados['revisado_sin_cambios'] + conteo_estados['revisado_con_ajustes']

    return {
        'council': EvaluationCouncilSerializer(council).data,
        'materias': materias_ordenadas,
        'estudiantes': filas,
        'progreso': {
            'total': total,
            'pendiente': conteo_estados['pendiente'],
            'en_discusion': conteo_estados['en_discusion'],
            'pendiente_aprobacion': conteo_estados['pendiente_aprobacion'],
            'revisado_sin_cambios': conteo_estados['revisado_sin_cambios'],
            'revisado_con_ajustes': conteo_estados['revisado_con_ajustes'],
            'revisados_total': revisados,
            'porcentaje_revisados': round((revisados / total) * 100, 1) if total else 0,
        },
    }


def construir_payload_matriz_preview(council):
    """Construye una matriz administrativa de solo lectura antes de crear snapshots."""
    diagnostico = diagnosticar_preparacion_consejo(council)
    materias = diagnostico['_materias_internas']
    filas_internas = diagnostico['_filas_internas']

    materias_payload = [{
        'id': materia.id,
        'nombre': materia.nombre,
        'codigo': materia.codigo,
        'tipo_evaluacion': materia.tipo_evaluacion,
        'cuenta_para_promedio': True,
        'docente_id': materia.docente_id,
        'docente_nombre': materia.docente.nombre_completo if materia.docente else None,
        'puede_editar': False,
    } for materia in materias]

    estudiantes_payload = []
    for orden, fila in enumerate(filas_internas, start=1):
        celdas = {}
        for nota_info in fila['notas']:
            materia = nota_info['materia']
            nota = nota_info['nota_original']
            resultado = nota_info['resultado']
            celdas[str(materia.id)] = {
                'snapshot_id': None,
                'materia_id': materia.id,
                'nota_original': str(nota) if nota is not None else None,
                'nota_literal_original': nota_info['nota_literal_original'],
                'nota_ajustada': str(nota) if nota is not None else None,
                'diferencia': '0.00',
                'tiene_ajuste': False,
                'fundamento_academico': '',
                'bloqueada_por_docente': True,
                'motivo_bloqueo': 'Prepare el consejo para habilitar ajustes auditables.',
                'estado_origen': resultado['estado'],
                'propuestas_pendientes': 0,
            }
        estudiantes_payload.append({
            'id': f"preview-{fila['alumno'].id}",
            'alumno_id': fila['alumno'].id,
            'alumno_nombre': f"{fila['apellido']}, {fila['nombre']}",
            'alumno_cedula': fila['alumno'].cedula_escolar,
            'orden': orden,
            'estado': 'pendiente',
            'promedio_original': str(fila['promedio_original']) if fila['promedio_original'] is not None else None,
            'promedio_ajustado': str(fila['promedio_original']) if fila['promedio_original'] is not None else None,
            'materias_reprobadas_original': fila['materias_reprobadas'],
            'materias_reprobadas_ajustado': fila['materias_reprobadas'],
            'asistencia_porcentaje': str(fila['asistencia_porcentaje']) if fila['asistencia_porcentaje'] is not None else None,
            'observacion_consejo': '',
            'version': 0,
            'celdas': celdas,
        })

    total = len(estudiantes_payload)
    return {
        'council': EvaluationCouncilSerializer(council).data,
        'es_preview': True,
        'materias': sorted(materias_payload, key=lambda materia: (materia['nombre'].lower(), materia['id'])),
        'estudiantes': estudiantes_payload,
        'progreso': {
            'total': total,
            'pendiente': total,
            'en_discusion': 0,
            'pendiente_aprobacion': 0,
            'revisado_sin_cambios': 0,
            'revisado_con_ajustes': 0,
            'revisados_total': 0,
            'porcentaje_revisados': 0,
        },
    }


class EvaluationCouncilMatrizView(APIView):
    """GET: matriz completa de calificaciones del consejo (F3)."""
    permission_classes = [IsConsejoRead]

    def get(self, request, pk):
        council = (
            EvaluationCouncil.objects.select_related('sede', 'periodo', 'grado', 'lapso', 'configuracion')
            .prefetch_related('participants__usuario', 'sessions')
            .filter(pk=pk)
            .first()
        )
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        if council.estado == 'borrador' and not council.students.exists():
            return Response(construir_payload_matriz_preview(council))
        return Response(construir_payload_matriz(council, request.user))


class EvaluationCouncilStudentUpdateView(APIView):
    """PATCH: actualiza estado de revisión y observación de un estudiante en consejo."""
    permission_classes = [IsConsejoGestion]

    def patch(self, request, pk, student_id):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        if council.estado != 'en_sesion':
            return Response(
                {
                    'error': 'Solo se pueden actualizar estudiantes mientras el consejo está en sesión.',
                    'codigo': 'CONSEJO_NO_EN_SESION',
                    'detalles': {'estado': council.estado},
                },
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            cs = CouncilStudent.objects.select_for_update().filter(pk=student_id, council=council).first()
            if not cs:
                return Response({'error': 'Estudiante no encontrado en el consejo.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

            try:
                validar_version_esperada(cs, request.data, request.headers)
                nuevo_estado = request.data.get('estado', cs.estado)
                validar_transicion_estudiante(cs.estado, nuevo_estado)
            except ConsejoError as exc:
                return _manejar_error(exc)

            estado_anterior = cs.estado
            obs_anterior = cs.observacion_consejo
            cs.estado = nuevo_estado
            if 'observacion_consejo' in request.data:
                cs.observacion_consejo = str(request.data.get('observacion_consejo') or '').strip()
            cs.version += 1
            cs.actualizado_por = request.user
            cs.save(update_fields=['estado', 'observacion_consejo', 'version', 'actualizado_por', 'actualizado_en'])

            registrar_auditoria(
                council,
                usuario=request.user,
                accion='estudiante_actualizado',
                entidad='CouncilStudent',
                entidad_id=cs.id,
                datos_anteriores={'estado': estado_anterior, 'observacion_consejo': obs_anterior},
                datos_nuevos={'estado': cs.estado, 'observacion_consejo': cs.observacion_consejo, 'version': cs.version},
                ip_address=_client_ip(request),
            )

        return Response({
            'id': cs.id,
            'estado': cs.estado,
            'observacion_consejo': cs.observacion_consejo,
            'version': cs.version,
        })


class EvaluationCouncilStudentFichaView(APIView):
    """GET: ficha académica inteligente del estudiante (historial, asistencia, ajustes)."""
    permission_classes = [IsConsejoRead]

    def get(self, request, pk, student_id):
        council = EvaluationCouncil.objects.select_related('sede', 'lapso').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        cs = (
            CouncilStudent.objects.select_related('alumno')
            .prefetch_related('snapshots__materia', 'snapshots__adjustment', 'proposals__propuesto_por', 'proposals__approvals__decidido_por')
            .filter(pk=student_id, council=council)
            .first()
        )
        if not cs:
            return Response({'error': 'Estudiante no encontrado en el consejo.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        rendimiento = calcular_rendimiento_alumno(cs.alumno)
        materias_reprobadas = [
            {
                'materia_id': snap.materia_id,
                'materia_nombre': snap.materia.nombre,
                'nota_original': str(snap.nota_original) if snap.nota_original is not None else None,
                'nota_ajustada': str(snap.adjustment.nota_ajustada) if hasattr(snap, 'adjustment') else (
                    str(snap.nota_original) if snap.nota_original is not None else None
                ),
            }
            for snap in cs.snapshots.all()
            if snap.nota_original is not None
            and Decimal(str(snap.adjustment.nota_ajustada if hasattr(snap, 'adjustment') else snap.nota_original))
            < Decimal(str(council.configuracion_efectiva['umbral_aprobatorio']))
        ]

        return Response({
            'council_student_id': cs.id,
            'estado': cs.estado,
            'version': cs.version,
            'observacion_consejo': cs.observacion_consejo,
            'promedio_original': str(cs.promedio_original) if cs.promedio_original is not None else None,
            'promedio_ajustado': str(cs.promedio_ajustado) if cs.promedio_ajustado is not None else None,
            'asistencia_lapso_porcentaje': str(cs.asistencia_porcentaje) if cs.asistencia_porcentaje is not None else None,
            'materias_reprobadas': materias_reprobadas,
            'historial_academico': rendimiento,
            'propuestas': AdjustmentProposalSerializer(cs.proposals.all(), many=True).data,
        })


class EvaluationCouncilSessionControlView(APIView):
    """PATCH: controla modo proyección y estudiante activo (solo coordinador/gestor)."""
    permission_classes = [IsConsejoGestion]

    def patch(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        sesion = council.sessions.filter(estado='abierta').order_by('-numero').first()
        if not sesion:
            return Response(
                {'error': 'No hay una sesión abierta activa para este consejo.', 'codigo': 'SESION_NO_ACTIVA', 'detalles': {}},
                status=status.HTTP_409_CONFLICT,
            )

        if 'modo_proyeccion' in request.data:
            sesion.modo_proyeccion = bool(request.data.get('modo_proyeccion'))
        if 'estudiante_activo' in request.data:
            est_id = request.data.get('estudiante_activo')
            if est_id is None:
                sesion.estudiante_activo = None
            else:
                cs = CouncilStudent.objects.filter(pk=est_id, council=council).first()
                if not cs:
                    return Response({'error': 'Estudiante no pertenece al consejo.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}}, status=400)
                sesion.estudiante_activo = cs

        sesion.version += 1
        sesion.save(update_fields=['modo_proyeccion', 'estudiante_activo', 'version'])

        registrar_auditoria(
            council,
            usuario=request.user,
            accion='sesion_control_actualizado',
            entidad='CouncilSession',
            entidad_id=sesion.id,
            datos_nuevos={
                'modo_proyeccion': sesion.modo_proyeccion,
                'estudiante_activo': sesion.estudiante_activo_id,
            },
            ip_address=_client_ip(request),
        )
        return Response(CouncilSessionSerializer(sesion).data)


class EvaluationCouncilSimularView(APIView):
    """POST: simulación determinista de sugerencias sin escritura en BD (F4)."""
    permission_classes = [IsConsejoRead]

    def post(self, request, pk, student_id):
        from .optimization_engine import simular_ajustes_academicos

        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        cs = (
            CouncilStudent.objects.filter(pk=student_id, council=council)
            .prefetch_related('snapshots__materia', 'snapshots__adjustment')
            .first()
        )
        if not cs:
            return Response({'error': 'Estudiante no encontrado en el consejo.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        cfg = council.configuracion_efectiva
        elegibilidad = cfg.get('criterios_elegibilidad') or {}
        min_elig = Decimal(str(elegibilidad['min_nota_elegible'])) if elegibilidad.get('min_nota_elegible') not in (None, '') else None
        max_elig = Decimal(str(elegibilidad['max_nota_elegible'])) if elegibilidad.get('max_nota_elegible') not in (None, '') else None

        materias_input = []
        for snap in cs.snapshots.all():
            if snap.tipo_evaluacion != 'numerica' or snap.nota_original is None:
                continue
            nota_actual = snap.adjustment.nota_ajustada if hasattr(snap, 'adjustment') else snap.nota_original
            elegible = True
            if min_elig is not None and nota_actual < min_elig:
                elegible = False
            if max_elig is not None and nota_actual > max_elig:
                elegible = False
            materias_input.append({
                'materia_id': snap.materia_id,
                'materia_nombre': snap.materia.nombre,
                'nota_actual': nota_actual,
                'peso': Decimal('1'),
                'cuenta_para_promedio': snap.cuenta_para_promedio,
                'bloqueada': snap.bloqueada_por_docente,
                'elegible': elegible,
            })

        resultado = simular_ajustes_academicos(
            materias=materias_input,
            promedio_objetivo=request.data.get('promedio_objetivo'),
            config=cfg,
        )
        return Response(resultado)
