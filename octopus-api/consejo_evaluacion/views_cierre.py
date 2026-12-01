"""Vistas REST de cierre atómico, reapertura, actas PDF y boletines (Fase F7)."""

from django.http import FileResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from academico.permissions import sede_permitida

from .closing import (
    cerrar_consejo_atomico,
    construir_boletines_consolidados,
    generar_pdf_acta,
    previsualizar_cierre_consejo,
    reabrir_consejo_excepcional,
)
from .idempotency import (
    obtener_respuesta_idempotente,
    registrar_respuesta_idempotente,
    validar_version_esperada,
)
from .models import CouncilMinutes, EvaluationCouncil
from .permissions import IsConsejoGestion, IsConsejoRead, puede_acceder_consejo
from .serializers import CouncilMinutesSerializer, EvaluationCouncilSerializer
from .state_machine import ConsejoError
from .views import _client_ip, _manejar_error


class EvaluationCouncilPrevisualizarCierreView(APIView):
    permission_classes = [IsConsejoGestion]

    def get(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        return Response(previsualizar_cierre_consejo(council))


class EvaluationCouncilCerrarView(APIView):
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        idem_key = request.headers.get('Idempotency-Key')
        endpoint = f'POST /api/consejo-evaluacion/consejos/{pk}/cerrar/'
        try:
            previo = obtener_respuesta_idempotente(request.user, endpoint, idem_key, request.data)
            if previo is not None:
                return Response(previo[1], status=previo[0])
        except ConsejoError as exc:
            return _manejar_error(exc)

        council = EvaluationCouncil.objects.select_related('sede', 'periodo', 'grado', 'lapso', 'configuracion').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        try:
            validar_version_esperada(council, request.data, request.headers)
            council, acta = cerrar_consejo_atomico(council, usuario=request.user, ip_address=_client_ip(request))
        except ConsejoError as exc:
            return _manejar_error(exc)

        body = {
            'council': EvaluationCouncilSerializer(council).data,
            'minutes': CouncilMinutesSerializer(acta).data,
        }
        registrar_respuesta_idempotente(council.sede, request.user, endpoint, idem_key, request.data, 200, body)
        return Response(body)


class EvaluationCouncilReabrirView(APIView):
    permission_classes = [IsConsejoGestion]

    def post(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede', 'configuracion').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        try:
            validar_version_esperada(council, request.data, request.headers)
            council = reabrir_consejo_excepcional(
                council,
                motivo=request.data.get('motivo', ''),
                usuario=request.user,
                ip_address=_client_ip(request),
            )
        except ConsejoError as exc:
            return _manejar_error(exc)
        return Response(EvaluationCouncilSerializer(council).data)


class EvaluationCouncilActaView(APIView):
    """GET: consulta/descarga acta PDF; POST: genera o reintenta PDF de forma idempotente."""
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsConsejoGestion()]
        return [IsConsejoRead()]

    def get(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        acta = CouncilMinutes.objects.filter(council=council).order_by('-version').first()
        if not acta:
            return Response({'error': 'Este consejo aún no tiene acta generada.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        if request.query_params.get('formato') == 'pdf':
            # AUD-11: GET jamás muta ni dispara generación; exige POST previo de gestor.
            if acta.estado_generacion != 'generada' or not acta.archivo_pdf:
                return Response(
                    {
                        'error': 'El PDF del acta aún no ha sido generado. Solicita su generación primero.',
                        'codigo': 'ACTA_NO_GENERADA',
                        'detalles': {'estado_generacion': acta.estado_generacion},
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            return FileResponse(
                acta.archivo_pdf.open('rb'),
                content_type='application/pdf',
                as_attachment=True,
                filename=f'{acta.codigo_acta}.pdf',
            )
        return Response(CouncilMinutesSerializer(acta).data)

    def post(self, request, pk):
        council = EvaluationCouncil.objects.select_related('sede').filter(pk=pk).first()
        if not council or not sede_permitida(request.user, council.sede_id):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)

        acta = CouncilMinutes.objects.filter(council=council).order_by('-version').first()
        if not acta:
            return Response(
                {'error': 'Debe cerrar el consejo antes de generar el acta oficial.', 'codigo': 'CONSEJO_NO_CERRADO', 'detalles': {}},
                status=status.HTTP_409_CONFLICT,
            )

        forzar = bool(request.data.get('forzar', False))
        acta = generar_pdf_acta(acta, usuario=request.user, forzar=forzar)
        return Response(CouncilMinutesSerializer(acta).data)


class EvaluationCouncilBoletinesView(APIView):
    """GET: boletines consolidados de la sección compatibles con generarBoletinPDF."""
    permission_classes = [IsConsejoRead]

    def get(self, request, pk):
        council = (
            EvaluationCouncil.objects.select_related('sede', 'periodo', 'grado', 'lapso', 'configuracion')
            .filter(pk=pk)
            .first()
        )
        if not council or not puede_acceder_consejo(request.user, council):
            return Response({'error': 'Consejo no encontrado.', 'codigo': 'NO_ENCONTRADO', 'detalles': {}}, status=404)
        return Response({
            'council_id': council.id,
            'estado': council.estado,
            'boletines': construir_boletines_consolidados(council),
        })
