"""Vistas REST del Consejo de Evaluación Digital (F1 base)."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from academico.models import GradoSeccion, Lapso, PeriodoEscolar
from academico.permissions import filtrar_sedes_academicas, sede_permitida
from multisede.models import Sede

from .idempotency import (
    obtener_respuesta_idempotente,
    registrar_respuesta_idempotente,
    validar_version_esperada,
)
from .models import CouncilConfiguration, CouncilParticipant, EvaluationCouncil
from .permissions import (
    IsConsejoGestion,
    IsConsejoRead,
    consejos_queryset_para,
    puede_acceder_consejo,
)
from .preparation import diagnosticar_preparacion_consejo, preparar_consejo
from .serializers import (
    CouncilConfigurationSerializer,
    CouncilParticipantSerializer,
    CouncilSessionSerializer,
    EvaluationCouncilSerializer,
)
from .services import (
    crear_configuracion_versionada,
    crear_consejo,
    iniciar_sesion_consejo,
    reanudar_sesion_consejo,
    registrar_auditoria,
    suspender_sesion_consejo,
)
from .state_machine import ConsejoError


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def _manejar_error(exc):
    if isinstance(exc, ConsejoError):
        return Response(exc.to_dict(), status=exc.http_status)
    if isinstance(exc, DjangoValidationError):
        detalles = exc.message_dict if hasattr(exc, 'message_dict') else {'non_field_errors': exc.messages}
        return Response(
            {'error': 'Error de validación en los datos enviados.', 'codigo': 'VALIDACION_ERROR', 'detalles': detalles},
            status=status.HTTP_400_BAD_REQUEST,
        )
    raise exc


class CouncilConfigurationListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsConsejoGestion()]
        return [IsConsejoRead()]

    def get(self, request):
        qs = filtrar_sedes_academicas(
            request.user,
            CouncilConfiguration.objects.select_related('sede'),
            'sede',
        )
        sede_id = request.query_params.get('sede_id')
        if sede_id:
            qs = qs.filter(sede_id=sede_id)
        solo_activas = request.query_params.get('activa')
        if solo_activas in ('true', '1'):
            qs = qs.filter(activa=True)
        return Response(CouncilConfigurationSerializer(qs, many=True).data)

    def post(self, request):
        serializer = CouncilConfigurationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'error': 'Configuración inválida.', 'codigo': 'VALIDACION_ERROR', 'detalles': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sede = serializer.validated_data['sede']
        if not sede_permitida(request.user, sede.id):
            return Response(
                {'error': 'No tienes permisos sobre la sede seleccionada.', 'codigo': 'SEDE_NO_AUTORIZADA', 'detalles': {}},
                status=status.HTTP_403_FORBIDDEN,
            )
        datos = dict(serializer.validated_data)
        datos.pop('sede')
        try:
            config = crear_configuracion_versionada(sede=sede, datos=datos, usuario=request.user)
        except (ConsejoError, DjangoValidationError) as exc:
            return _manejar_error(exc)
        return Response(CouncilConfigurationSerializer(config).data, status=status.HTTP_201_CREATED)


class CouncilConfigurationDetailView(APIView):
    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [IsConsejoGestion()]
        return [IsConsejoRead()]

    def _get_obj(self, request, pk):
        qs = filtrar_sedes_academicas(request.user, CouncilConfiguration.objects.select_related('sede'), 'sede')
        return qs.filter(pk=pk).first()

    def get(self, request, pk):
        config = self._get_obj(request, pk)
        if not config:
            return Response({'error': 'Configuración no encontrada.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        return Response(CouncilConfigurationSerializer(config).data)

    def patch(self, request, pk):
        config = self._get_obj(request, pk)
        if not config:
            return Response({'error': 'Configuración no encontrada.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        # Solo se permite cambiar bandera activa/vigencia; reglas académicas crean nueva versión inmutable
        campos_permitidos = {'activa', 'vigente_desde', 'vigente_hasta'}
        payload_filtrado = {k: v for k, v in request.data.items() if k in campos_permitidos}
        if not payload_filtrado:
            return Response(
                {
                    'error': 'Para modificar reglas académicas crea una nueva versión de configuración.',
                    'codigo': 'VERSION_INMUTABLE',
                    'detalles': {},
                },
                status=status.HTTP_409_CONFLICT,
            )
        serializer = CouncilConfigurationSerializer(config, data=payload_filtrado, partial=True)
        if not serializer.is_valid():
            return Response(
                {'error': 'Actualización inválida.', 'codigo': 'VALIDACION_ERROR', 'detalles': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if payload_filtrado.get('activa') is True:
            CouncilConfiguration.objects.filter(sede_id=config.sede_id, activa=True).exclude(pk=config.pk).update(activa=False)
        serializer.save()
        return Response(serializer.data)


class EvaluationCouncilListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsConsejoGestion()]
        return [IsConsejoRead()]

    def get(self, request):
        qs = consejos_queryset_para(
            request.user,
            EvaluationCouncil.objects.select_related('sede', 'periodo', 'grado', 'lapso', 'configuracion')
            .prefetch_related('participants__usuario', 'sessions'),
        )
        for param, campo in (
            ('sede_id', 'sede_id'),
            ('periodo_id', 'periodo_id'),
            ('grado_id', 'grado_id'),
            ('lapso_id', 'lapso_id'),
            ('estado', 'estado'),
        ):
            val = request.query_params.get(param)
            if val:
                qs = qs.filter(**{campo: val})
        return Response(EvaluationCouncilSerializer(qs, many=True).data)

    def post(self, request):
        idem_key = request.headers.get('Idempotency-Key')
        endpoint = 'POST /api/consejo-evaluacion/consejos/'
        try:
            previo = obtener_respuesta_idempotente(request.user, endpoint, idem_key, request.data)
            if previo is not None:
                return Response(previo[1], status=previo[0])
        except ConsejoError as exc:
            return _manejar_error(exc)

        sede_id = request.data.get('sede')
        periodo_id = request.data.get('periodo')
        grado_id = request.data.get('grado')
        lapso_id = request.data.get('lapso')
        config_id = request.data.get('configuracion')

        if not all([sede_id, periodo_id, grado_id, lapso_id]):
            return Response(
                {'error': 'Se requieren sede, periodo, grado y lapso.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            sede = Sede.objects.get(pk=sede_id)
        except Sede.DoesNotExist:
            return Response(
                {'error': 'La sede indicada no existe.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not sede_permitida(request.user, sede.id):
            return Response(
                {'error': 'No tienes permisos sobre la sede seleccionada.', 'codigo': 'SEDE_NO_AUTORIZADA', 'detalles': {}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Scoping estricto por sede/período antes de construir el consejo (AUD-06)
        periodo = PeriodoEscolar.objects.filter(pk=periodo_id, sede=sede).first()
        if periodo is None:
            return Response(
                {'error': 'El período escolar no existe o no pertenece a la sede seleccionada.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        grado = GradoSeccion.objects.filter(pk=grado_id, periodo=periodo).first()
        if grado is None:
            return Response(
                {'error': 'La sección no existe o no pertenece al período escolar seleccionado.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        lapso = Lapso.objects.filter(pk=lapso_id).first()
        if lapso is None or (lapso.periodo_id and lapso.periodo_id != periodo.id) or (
            not lapso.periodo_id and lapso.periodo_escolar != periodo.nombre
        ):
            return Response(
                {'error': 'El lapso no existe o no pertenece al período escolar seleccionado.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if config_id:
            config = CouncilConfiguration.objects.filter(pk=config_id, sede=sede).first()
        else:
            config = CouncilConfiguration.objects.filter(sede=sede, activa=True).order_by('-version').first()

        if config is None:
            return Response(
                {
                    'error': 'No existe una configuración de consejo activa para esta sede.',
                    'codigo': 'CONFIGURACION_REQUERIDA',
                    'detalles': {},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            council = crear_consejo(
                sede=sede,
                periodo=periodo,
                grado=grado,
                lapso=lapso,
                configuracion=config,
                usuario=request.user,
                ip_address=_client_ip(request),
            )
        except (ConsejoError, DjangoValidationError) as exc:
            return _manejar_error(exc)

        body = EvaluationCouncilSerializer(council).data
        registrar_respuesta_idempotente(sede, request.user, endpoint, idem_key, request.data, 201, body)
        return Response(body, status=status.HTTP_201_CREATED)


class EvaluationCouncilDetailView(APIView):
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
        return Response(EvaluationCouncilSerializer(council).data)


class EvaluationCouncilIniciarView(APIView):
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        try:
            validar_version_esperada(council, request.data, request.headers)
            council, sesion = iniciar_sesion_consejo(council, usuario=request.user, ip_address=_client_ip(request))
        except ConsejoError as exc:
            return _manejar_error(exc)
        return Response({
            'council': EvaluationCouncilSerializer(council).data,
            'session': CouncilSessionSerializer(sesion).data,
        })


class EvaluationCouncilSuspenderView(APIView):
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        try:
            validar_version_esperada(council, request.data, request.headers)
            council = suspender_sesion_consejo(council, usuario=request.user, ip_address=_client_ip(request))
        except ConsejoError as exc:
            return _manejar_error(exc)
        return Response(EvaluationCouncilSerializer(council).data)


class EvaluationCouncilReanudarView(APIView):
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        try:
            validar_version_esperada(council, request.data, request.headers)
            council, sesion = reanudar_sesion_consejo(council, usuario=request.user, ip_address=_client_ip(request))
        except ConsejoError as exc:
            return _manejar_error(exc)
        return Response({
            'council': EvaluationCouncilSerializer(council).data,
            'session': CouncilSessionSerializer(sesion).data,
        })


class EvaluationCouncilPreparacionView(APIView):
    """GET: diagnóstico de preparación sin mutar (F2)."""
    permission_classes = [IsConsejoRead]

    def get(self, request, pk):
        council = (
            EvaluationCouncil.objects.select_related('sede', 'periodo', 'grado', 'lapso', 'configuracion')
            .filter(pk=pk)
            .first()
        )
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        diag = diagnosticar_preparacion_consejo(council)
        publico = {k: v for k, v in diag.items() if not k.startswith('_')}
        return Response(publico)


class EvaluationCouncilPrepararView(APIView):
    """POST: congela snapshot consistente de estudiantes/materias y pasa a preparado (F2)."""
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        council = (
            EvaluationCouncil.objects.select_related('sede', 'periodo', 'grado', 'lapso', 'configuracion')
            .filter(pk=pk)
            .first()
        )
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        try:
            validar_version_esperada(council, request.data, request.headers)
            council, diag = preparar_consejo(
                council,
                usuario=request.user,
                override=bool(request.data.get('override', False)),
                justificacion=request.data.get('justificacion', ''),
                ip_address=_client_ip(request),
            )
        except ConsejoError as exc:
            return _manejar_error(exc)
        return Response({
            'council': EvaluationCouncilSerializer(council).data,
            'preparacion': diag,
        })


class EvaluationCouncilParticipantesView(APIView):
    """POST: agrega o actualiza un participante autorizado del consejo (F2)."""
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        from academico.models import Materia

        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        if council.estado in ('cerrado', 'anulado'):
            return Response(
                {'error': 'No se pueden modificar participantes en un consejo cerrado o anulado.', 'codigo': 'CONSEJO_CERRADO', 'detalles': {}},
                status=status.HTTP_409_CONFLICT,
            )

        usuario_id = request.data.get('usuario')
        rol_consejo = request.data.get('rol_consejo', 'docente')
        presente = bool(request.data.get('presente', False))
        materias_ids = request.data.get('materias_autorizadas', [])

        if not usuario_id:
            return Response({'error': 'El campo usuario es requerido.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}}, status=400)
        if rol_consejo not in dict(CouncilParticipant.ROLES_CONSEJO):
            return Response({'error': 'Rol de consejo inválido.', 'codigo': 'VALIDACION_ERROR', 'detalles': {}}, status=400)

        participante, created = CouncilParticipant.objects.update_or_create(
            council=council,
            usuario_id=usuario_id,
            defaults={
                'rol_consejo': rol_consejo,
                'presente': presente,
                'invitado_por': request.user,
            },
        )
        if isinstance(materias_ids, list):
            materias_validas = Materia.objects.filter(
                id__in=materias_ids, sede_id=council.sede_id, activa=True,
            )
            participante.materias_autorizadas.set(materias_validas)

        registrar_auditoria(
            council,
            usuario=request.user,
            accion='participante_actualizado' if not created else 'participante_agregado',
            entidad='CouncilParticipant',
            entidad_id=participante.id,
            datos_nuevos={'usuario_id': usuario_id, 'rol_consejo': rol_consejo, 'presente': presente},
            ip_address=_client_ip(request),
        )
        return Response(
            CouncilParticipantSerializer(participante).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
