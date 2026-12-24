from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.busqueda import filtrar_busqueda
from authentication.serializers import PerfilDocenteSerializer, PerfilFotoSerializer
from secretaria.models import Alumno, ConfiguracionGrado, ConfiguracionSistema
from secretaria.services.configuracion_institucional import construir_datos_colegio
from .filters import AsistenciaFilter, IncidenteFilter, NotaFilter
from .models import (
    AlertaRendimiento,
    Asistencia,
    DiaCalendarioEscolar,
    JornadaAsistencia,
    BloqueEvaluacion,
    BloqueHorario,
    Docente,
    DisponibilidadDocente,
    EventoCalendario,
    GeneracionHorarioSnapshot,
    HorarioClase,
    IncidenteDisciplinario,
    ItemEvaluacion,
    Lapso,
    Materia,
    MaterialEstudio,
    Nota,
    NotaItemEvaluacion,
    PaqueteHorario,
    PaqueteHorarioGrado,
    PlanEvaluacion,
    ConfiguracionCalificacion,
    CierreLapso,
    ObservacionCalificacion,
    VersionPlanEvaluacion,
    PeriodoEscolar,
    GradoSeccion,
    IncidenciaMigracionAcademica,
)
from .calificaciones import (
    calcular_calificacion,
    calcular_calificaciones_para_alumnos,
    calcular_calificaciones_seccion,
    limpiar_notas_legacy_vacias,
    presupuesto_aporte_externo,
    reconciliar_fuente_calificacion,
    resumen_fuentes_calificacion,
    tiene_notas_legacy_reales,
    validar_captura,
)
from .services_calificaciones import (
    ErrorCalificacion,
    construir_contexto,
    guardar_calificaciones,
    obtener_calificaciones,
    obtener_historial_calificaciones,
    resolver_materia_y_lapso,
)
from .services import (
    UMBRAL_APROBATORIO,
    calcular_alertas_riesgo_docente,
    calcular_comparacion_materia,
    calcular_plan_notas,
    calcular_radar_cierre_lapso,
    calcular_rendimiento_alumno,
    calcular_rendimiento_seccion,
    construir_checklist_cierre,
    construir_snapshot_cierre,
)
from .serializers import (
    AsistenciaBulkSerializer,
    AsistenciaSerializer,
    BloqueHorarioSerializer,
    DisponibilidadDocenteSerializer,
    DocenteSerializer,
    EventoCalendarioSerializer,
    HorarioClaseSerializer,
    IncidenteDisciplinarioSerializer,
    LapsoSerializer,
    MateriaDocenteSerializer,
    MateriaSerializer,
    MaterialEstudioSerializer,
    NotaBulkSerializer,
    NotaItemBulkSerializer,
    NotaSerializer,
    PaqueteHorarioGradoSerializer,
    PaqueteHorarioSerializer,
    PlanEvaluacionInputSerializer,
    PlanEvaluacionSerializer,
    PeriodoEscolarSerializer,
    GradoSeccionSerializer,
    IncidenciaMigracionAcademicaSerializer,
)
from .permissions import (
    IsAcademicoRead,
    IsAdminOrAbove,
    IsSecretariaOrAbove,
    alumno_queryset_para,
    filtrar_sedes_academicas,
    materia_queryset_para,
    rol_usuario,
    sede_permitida,
    sedes_academicas_ids,
)
from usuarios.models import crear_log


# ─────────────────────────────────────────────
# AUTENTICACIÓN DEL PORTAL DOCENTE
# ─────────────────────────────────────────────
# NOTA: el login del docente se unificó con el del resto del staff — ver
# POST /api/token/ (authentication/cookie_views.py::CookieTokenObtainPairView).
# Ya no existe un login propio en academico (antes DocenteTokenView).
class DocenteCambiarContrasenaView(APIView):
    """
    Permite al docente autenticado cambiar su propia contraseña.
    Requiere la contraseña actual para verificar identidad.
    Mismo patrón que CambiarContrasenaPortalView (portal/views.py) para
    representantes, adaptado a que el docente usa el JWT/auth por defecto
    del panel administrativo (AdminJWTAuthentication) en vez de uno propio.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if getattr(getattr(request.user, 'perfil', None), 'rol', None) != 'docente':
            return Response(
                {'error': 'Este acceso es exclusivo para docentes.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        contrasena_actual = request.data.get('contrasena_actual', '')
        contrasena_nueva  = request.data.get('contrasena_nueva', '')
        confirmar         = request.data.get('confirmar', '')

        if not contrasena_actual or not contrasena_nueva:
            return Response(
                {'error': 'Se requieren contrasena_actual y contrasena_nueva.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if contrasena_nueva != confirmar:
            return Response(
                {'error': 'La nueva contraseña y la confirmación no coinciden.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(contrasena_nueva) < 8:
            return Response(
                {'error': 'La contraseña debe tener al menos 8 caracteres.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        user = request.user
        if not user.check_password(contrasena_actual):
            return Response(
                {'error': 'La contraseña actual es incorrecta.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        user.set_password(contrasena_nueva)
        user.save()

        return Response({'mensaje': 'Contraseña actualizada exitosamente.'})


# ─────────────────────────────────────────────
# PERMISOS PERSONALIZADOS
# ─────────────────────────────────────────────
def _get_rol(request):
    """Helper para obtener el rol del usuario autenticado."""
    return rol_usuario(request.user)


def _sede_id_autorizada(user, valor):
    """Valida IDs de sede del cliente sin convertir entradas inválidas en 500."""
    if valor in (None, ''):
        return True
    try:
        return sede_permitida(user, int(valor))
    except (TypeError, ValueError):
        return False


def _contexto_normalizado_autorizado(user, data, instance=None):
    """Resuelve período/sección antes del serializer y evita IDs cross-sede."""
    periodo_id = data.get('periodo_id')
    seccion_id = data.get('seccion_id') or data.get('grado_id')
    periodo = getattr(instance, 'periodo', None) if periodo_id in (None, '') else None
    seccion = getattr(instance, 'grado', None) if seccion_id in (None, '') else None
    if periodo_id not in (None, ''):
        periodo = PeriodoEscolar.objects.select_related('sede').filter(pk=periodo_id).first()
        if not periodo or not sede_permitida(user, periodo.sede_id):
            return None, None, Response({'error': 'Período no encontrado o no autorizado.'}, status=404)
    if seccion_id not in (None, ''):
        seccion = GradoSeccion.objects.select_related('periodo', 'periodo__sede').filter(pk=seccion_id).first()
        if not seccion or not sede_permitida(user, seccion.periodo.sede_id):
            return None, None, Response({'error': 'Sección no encontrada o no autorizada.'}, status=404)
    if seccion:
        if periodo and seccion.periodo_id != periodo.id:
            return None, None, Response({'error': 'La sección pertenece a otro período.'}, status=400)
        periodo = periodo or seccion.periodo
    sede_id = data.get('sede')
    if sede_id not in (None, '') and not _sede_id_autorizada(user, sede_id):
        return None, None, Response({'error': 'Sede no autorizada.'}, status=403)
    if periodo and sede_id not in (None, '') and int(sede_id) != periodo.sede_id:
        return None, None, Response({'error': 'La sede no coincide con el período.'}, status=400)
    return periodo, seccion, None


def _materia_operacion_para(request, materia_id):
    """Resuelve materia manteniendo 403 de ownership docente y 404 cross-sede staff."""
    try:
        materia = Materia.objects.get(pk=materia_id)
    except (TypeError, ValueError):
        raise Materia.DoesNotExist from None
    if _get_rol(request) != 'docente' and not sede_permitida(request.user, materia.sede_id):
        raise Materia.DoesNotExist
    return materia


def _lapso_para_materia(request, materia, lapso_id):
    """Resuelve un lapso sin permitir cruces de sede o período académico."""
    try:
        lapso = Lapso.objects.select_related('periodo', 'periodo__sede').get(pk=lapso_id)
    except (Lapso.DoesNotExist, TypeError, ValueError):
        return None

    if lapso.periodo_id:
        if not sede_permitida(request.user, lapso.periodo.sede_id):
            return None
        if materia.periodo_id and materia.periodo_id != lapso.periodo_id:
            return None
        if materia.sede_id and materia.sede_id != lapso.periodo.sede_id:
            return None
    elif materia.periodo_id:
        # Una materia ya normalizada no puede volver a enlazarse con un lapso
        # legacy sin período, porque perdería el aislamiento académico.
        return None

    return lapso


def _lapso_para_alumno(request, alumno, lapso_id):
    """Resuelve el lapso del boletín dentro de la sede del alumno."""
    try:
        lapso = Lapso.objects.select_related('periodo', 'periodo__sede').get(pk=lapso_id)
    except (Lapso.DoesNotExist, TypeError, ValueError):
        return None
    if lapso.periodo_id:
        if not sede_permitida(request.user, lapso.periodo.sede_id):
            return None
        if alumno.sede_id and alumno.sede_id != lapso.periodo.sede_id:
            return None
    return lapso


def _docente_tiene_seccion(user, grado_seccion, sede_id=None):
    """True si el usuario tiene una Materia activa asignada en esa sección."""
    if not grado_seccion:
        return False
    qs = materia_queryset_para(user, Materia.objects).filter(
        docente=user, grado_seccion__iexact=grado_seccion, activa=True
    )
    if sede_id is not None:
        qs = qs.filter(sede_id=sede_id)
    return qs.exists()


class IsDocenteAsignadoOrSecretariaOrAbove(permissions.BasePermission):
    """
    Permite acceso a secretaria+ sin restricciones, o a un docente únicamente
    para la sección donde tiene una Materia activa asignada.

    Requiere que la vista implemente `_grado_seccion_objetivo(request)` que
    devuelva el grado_seccion sobre el que se está operando.
    """

    def has_permission(self, request, view):
        if IsSecretariaOrAbove().has_permission(request, view):
            return True
        if not request.user or not request.user.is_authenticated:
            return False
        if _get_rol(request) != 'docente':
            return False
        grado_seccion = view._grado_seccion_objetivo(request)
        return _docente_tiene_seccion(request.user, grado_seccion)


# ─────────────────────────────────────────────
# PERIODOS Y SECCIONES NORMALIZADOS
# ─────────────────────────────────────────────
class PeriodosEscolaresView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        qs = filtrar_sedes_academicas(
            request.user, PeriodoEscolar.objects.select_related('sede'), 'sede'
        )
        sede = request.query_params.get('sede')
        estado = request.query_params.get('estado')
        if sede:
            if not _sede_id_autorizada(request.user, sede):
                return Response({'error': 'Sede no autorizada.'}, status=403)
            qs = qs.filter(sede_id=sede)
        if estado:
            qs = qs.filter(estado=estado)
        return Response(PeriodoEscolarSerializer(qs, many=True).data)

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso para crear períodos.'}, status=403)
        data = request.data.copy()
        if not data.get('sede'):
            from common.periodo import asegurar_sede_principal
            data['sede'] = asegurar_sede_principal().id
        if not _sede_id_autorizada(request.user, data.get('sede')):
            return Response({'error': 'Sede no autorizada.'}, status=403)
        serializer = PeriodoEscolarSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        periodo = serializer.save()
        from common.periodo import poblar_contexto_periodo
        poblar_contexto_periodo(periodo)
        return Response(PeriodoEscolarSerializer(periodo).data, status=201)


class PeriodoEscolarDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def _get(self, request, pk):
        return filtrar_sedes_academicas(
            request.user, PeriodoEscolar.objects.select_related('sede'), 'sede'
        ).filter(pk=pk).first()

    def get(self, request, pk):
        periodo = self._get(request, pk)
        if not periodo:
            return Response({'error': 'Período no encontrado.'}, status=404)
        return Response(PeriodoEscolarSerializer(periodo).data)

    def put(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso para editar períodos.'}, status=403)
        periodo = self._get(request, pk)
        if not periodo:
            return Response({'error': 'Período no encontrado.'}, status=404)
        serializer = PeriodoEscolarSerializer(periodo, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        sede_destino = serializer.validated_data.get('sede', periodo.sede)
        if not sede_permitida(request.user, sede_destino.id):
            return Response({'error': 'Sede no autorizada.'}, status=403)
        serializer.save()
        return Response(serializer.data)


class PeriodoEscolarResumenCierreView(APIView):
    permission_classes = [IsAdminOrAbove]

    def get(self, request, pk):
        periodo = filtrar_sedes_academicas(
            request.user, PeriodoEscolar.objects.select_related('sede'), 'sede'
        ).filter(pk=pk).first()
        if not periodo:
            return Response({'error': 'Período no encontrado.'}, status=404)

        lapsos = Lapso.objects.filter(periodo=periodo)
        return Response({
            'periodo': PeriodoEscolarSerializer(periodo).data,
            'resumen': {
                'grados': GradoSeccion.objects.filter(periodo=periodo).count(),
                'materias': Materia.objects.filter(periodo=periodo).count(),
                'lapsos': lapsos.count(),
                'lapsos_abiertos': lapsos.filter(activo=True).count(),
                'notas': Nota.objects.filter(lapso__periodo=periodo).count(),
            },
            'puede_cerrar': not lapsos.filter(activo=True).exists(),
        })


class ActivarPeriodoEscolarView(APIView):
    permission_classes = [IsAdminOrAbove]

    def post(self, request, pk):
        with transaction.atomic():
            periodo = filtrar_sedes_academicas(
                request.user,
                PeriodoEscolar.objects.select_for_update().select_related('sede'),
                'sede',
            ).filter(pk=pk).first()
            if not periodo:
                return Response({'error': 'Período no encontrado.'}, status=404)
            if periodo.estado == 'cerrado':
                return Response({'error': 'Un período cerrado no puede volver a activarse.'}, status=409)

            activo = PeriodoEscolar.objects.select_for_update().filter(
                sede=periodo.sede, estado='activo'
            ).exclude(pk=periodo.pk).first()
            if activo:
                return Response({
                    'error': f'Cierra primero el período activo {activo.nombre}.',
                    'periodo_activo': PeriodoEscolarSerializer(activo).data,
                }, status=409)

            periodo.estado = 'activo'
            periodo.save(update_fields=['estado'])
            ConfiguracionSistema.objects.all().update(
                periodo_escolar_activo=periodo.nombre,
                fecha_inicio_ano_escolar=periodo.fecha_inicio,
                fecha_fin_ano_escolar=periodo.fecha_fin,
            )
            crear_log(
                usuario=request.user, accion='Activación de período escolar',
                modulo='academico', detalles={'periodo_id': periodo.id, 'sede_id': periodo.sede_id},
            )
        return Response(PeriodoEscolarSerializer(periodo).data)


class CerrarPeriodoEscolarView(APIView):
    permission_classes = [IsAdminOrAbove]

    def post(self, request, pk):
        with transaction.atomic():
            periodo = filtrar_sedes_academicas(
                request.user,
                PeriodoEscolar.objects.select_for_update().select_related('sede'),
                'sede',
            ).filter(pk=pk).first()
            if not periodo:
                return Response({'error': 'Período no encontrado.'}, status=404)
            if periodo.estado == 'cerrado':
                return Response(PeriodoEscolarSerializer(periodo).data)

            lapsos_abiertos = Lapso.objects.filter(periodo=periodo, activo=True).count()
            if lapsos_abiertos:
                return Response({
                    'error': 'Cierra todos los lapsos antes de cerrar el período escolar.',
                    'lapsos_abiertos': lapsos_abiertos,
                }, status=409)

            periodo.estado = 'cerrado'
            periodo.save(update_fields=['estado'])
            crear_log(
                usuario=request.user, accion='Cierre de período escolar',
                modulo='academico', detalles={'periodo_id': periodo.id, 'sede_id': periodo.sede_id},
            )
        return Response(PeriodoEscolarSerializer(periodo).data)


class GradosSeccionesView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        qs = filtrar_sedes_academicas(
            request.user,
            GradoSeccion.objects.select_related('periodo', 'periodo__sede'),
            'periodo__sede',
        )
        periodo_id = request.query_params.get('periodo_id')
        sede = request.query_params.get('sede')
        activo = request.query_params.get('activo')
        if periodo_id:
            periodo_obj = PeriodoEscolar.objects.filter(pk=periodo_id).first()
            if not periodo_obj or not sede_permitida(request.user, periodo_obj.sede_id):
                return Response({'error': 'Período no encontrado o no autorizado.'}, status=404)
            if not GradoSeccion.objects.filter(periodo_id=periodo_id).exists():
                from common.periodo import poblar_contexto_periodo
                poblar_contexto_periodo(periodo_obj)
            qs = qs.filter(periodo_id=periodo_id)
        if sede:
            if not _sede_id_autorizada(request.user, sede):
                return Response({'error': 'Sede no autorizada.'}, status=403)
            qs = qs.filter(periodo__sede_id=sede)
        if activo is not None:
            qs = qs.filter(activo=activo.lower() == 'true')
        return Response(GradoSeccionSerializer(qs, many=True).data)

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso para crear secciones.'}, status=403)
        serializer = GradoSeccionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        periodo = serializer.validated_data['periodo']
        if not sede_permitida(request.user, periodo.sede_id):
            return Response({'error': 'Sede no autorizada.'}, status=403)
        serializer.save()
        return Response(serializer.data, status=201)


class IncidenciasMigracionAcademicaView(APIView):
    permission_classes = [IsAdminOrAbove]

    def get(self, request):
        qs = IncidenciaMigracionAcademica.objects.all()
        resuelta = request.query_params.get('resuelta')
        if resuelta is not None:
            qs = qs.filter(resuelta=resuelta.lower() == 'true')
        return Response(IncidenciaMigracionAcademicaSerializer(qs, many=True).data)


# ─────────────────────────────────────────────
# MATERIAS
# ─────────────────────────────────────────────
class MateriasView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        """Lista todas las materias. Filtro opcional por ?grado_seccion="""
        qs = materia_queryset_para(
            request.user, Materia.objects.select_related('docente', 'sede', 'periodo', 'grado')
        )
        grado = request.query_params.get('grado_seccion')
        periodo_id = request.query_params.get('periodo_id')
        seccion_id = request.query_params.get('seccion_id') or request.query_params.get('grado_id')
        if periodo_id or seccion_id:
            periodo, seccion, error = _contexto_normalizado_autorizado(request.user, request.query_params)
            if error:
                return error
            if seccion:
                grado = seccion.nombre
        if seccion_id and not periodo_id:
            periodo_id = seccion.periodo_id
        if grado and not seccion_id:
            qs = qs.filter(grado_seccion__iexact=grado)
        if seccion_id:
            qs = qs.filter(
                Q(grado_id=seccion_id)
                | Q(grado__isnull=True, grado_seccion__iexact=seccion.nombre)
            )
        if periodo_id:
            qs = qs.filter(Q(periodo_id=periodo_id) | Q(periodo__isnull=True))
        serializer = MateriaSerializer(qs, many=True)
        return Response(serializer.data)

    def post(self, request):
        """Crea una nueva materia. Roles permitidos: director, sistemas, administrador."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para crear materias.'},
                status=status.HTTP_403_FORBIDDEN
            )

        datos = request.data.copy()
        if not datos.get('periodo_id') and not datos.get('grado_id') and not datos.get('seccion_id'):
            periodo_activo_obj = filtrar_sedes_academicas(
                request.user, PeriodoEscolar.objects.filter(estado='activo'), 'sede'
            ).first()
            if periodo_activo_obj:
                datos['periodo_id'] = periodo_activo_obj.id
                if not datos.get('sede'):
                    datos['sede'] = periodo_activo_obj.sede_id
                grado_txt = (datos.get('grado_seccion') or '').strip()
                if grado_txt:
                    from common.periodo import _asegurar_grado_seccion
                    grado_obj = _asegurar_grado_seccion(periodo_activo_obj, grado_txt)
                    if grado_obj:
                        datos['seccion_id'] = grado_obj.id
        _, seccion, error = _contexto_normalizado_autorizado(request.user, datos)
        if error:
            return error
        if seccion:
            datos['seccion_id'] = seccion.id
            datos['periodo_id'] = seccion.periodo_id
            datos['sede'] = seccion.periodo.sede_id
            if not (datos.get('grado_seccion') or '').strip():
                datos['grado_seccion'] = seccion.nombre

        # Autogenerar código si no se proporcionó
        if not datos.get('codigo'):
            nombre = datos.get('nombre', '')
            grado  = datos.get('grado_seccion', '')
            prefijo = nombre[:3].upper().replace(' ', '')
            base    = f"{prefijo}-{grado[:6].upper().replace(' ', '')}"
            codigo  = base
            contador = 1
            while Materia.objects.filter(codigo=codigo).exists():
                codigo = f"{base}-{contador}"
                contador += 1
            datos['codigo'] = codigo

        serializer = MateriaSerializer(data=datos)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class MateriaDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def _get_materia(self, request, pk):
        try:
            return materia_queryset_para(
                request.user, Materia.objects.select_related('docente', 'sede')
            ).get(pk=pk)
        except Materia.DoesNotExist:
            return None

    def get(self, request, pk):
        """Detalle de una materia."""
        materia = self._get_materia(request, pk)
        if not materia:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(MateriaSerializer(materia).data)

    def put(self, request, pk):
        """Actualiza una materia."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para editar materias.'},
                status=status.HTTP_403_FORBIDDEN
            )
        materia = self._get_materia(request, pk)
        if not materia:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        _, _, error = _contexto_normalizado_autorizado(request.user, request.data, materia)
        if error:
            return error
        serializer = MateriaSerializer(materia, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        """Desactiva una materia (soft delete — no elimina el registro)."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para desactivar materias.'},
                status=status.HTTP_403_FORBIDDEN
            )
        materia = self._get_materia(request, pk)
        if not materia:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        materia.activa = False
        materia.save(update_fields=['activa'])
        return Response({'mensaje': 'Materia desactivada correctamente.'})


# ─────────────────────────────────────────────
# DOCENTES
# ─────────────────────────────────────────────
class DocentesView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        """Lista docentes. Filtros opcionales: ?activo=true/false&search=&sede="""
        qs = filtrar_sedes_academicas(
            request.user,
            Docente.objects.select_related('user', 'user__perfil', 'sede').filter(user__is_active=True),
            'sede',
        )
        if _get_rol(request) == 'docente' and not request.user.is_superuser:
            qs = qs.filter(user=request.user)

        sede_id = request.query_params.get('sede')
        if sede_id:
            qs = qs.filter(sede_id=sede_id)

        activo = request.query_params.get('activo')
        if activo is not None:
            qs = qs.filter(activo=(activo.lower() == 'true'))

        buscar = request.query_params.get('search')
        if buscar:
            qs = filtrar_busqueda(qs, buscar, [
                'user__first_name', 'user__last_name', 'user__username', 'especialidad',
            ])

        return Response(DocenteSerializer(qs, many=True).data)

    def post(self, request):
        """Crea un docente. Roles permitidos: director, sistemas, administrador."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para crear docentes.'},
                status=status.HTTP_403_FORBIDDEN
            )
        sede_id = request.data.get('sede')
        if not _sede_id_autorizada(request.user, sede_id):
            return Response({'error': 'Sede no autorizada.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = DocenteSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class DocenteDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def _get_docente(self, request, pk):
        try:
            qs = filtrar_sedes_academicas(
                request.user,
                Docente.objects.select_related('user', 'user__perfil', 'sede'),
                'sede',
            )
            if _get_rol(request) == 'docente' and not request.user.is_superuser:
                qs = qs.filter(user=request.user)
            return qs.get(pk=pk)
        except Docente.DoesNotExist:
            return None

    def get(self, request, pk):
        """Detalle de un docente."""
        docente = self._get_docente(request, pk)
        if not docente:
            return Response({'error': 'Docente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(DocenteSerializer(docente).data)

    def put(self, request, pk):
        """Actualiza un docente."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para editar docentes.'},
                status=status.HTTP_403_FORBIDDEN
            )
        docente = self._get_docente(request, pk)
        if not docente:
            return Response({'error': 'Docente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        sede_id = request.data.get('sede')
        if not _sede_id_autorizada(request.user, sede_id):
            return Response({'error': 'Sede no autorizada.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = DocenteSerializer(docente, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        """Desactiva un docente (soft delete — no elimina el registro)."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para desactivar docentes.'},
                status=status.HTTP_403_FORBIDDEN
            )
        docente = self._get_docente(request, pk)
        if not docente:
            return Response({'error': 'Docente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        docente.activo = False
        docente.save(update_fields=['activo'])
        return Response({'mensaje': 'Docente desactivado correctamente.'})


class DocenteAsignarMateriasView(APIView):
    permission_classes = [IsAcademicoRead]

    def post(self, request, pk):
        return Response(
            {'error': 'Usa PUT para reemplazar la asignación completa o PATCH para agregar materias.'},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def put(self, request, pk):
        """
        Reemplaza de forma explícita la asignación completa del docente.
        Una lista vacía desasigna todas sus materias.
        """
        return self._asignar(request, pk, reemplazar=True)

    def patch(self, request, pk):
        """Modifica parcialmente con {"agregar": [...], "quitar": [...]}."""
        return self._asignar(request, pk, reemplazar=False)

    def _asignar(self, request, pk, *, reemplazar):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para asignar materias.'},
                status=status.HTTP_403_FORBIDDEN
            )
        try:
            docente = filtrar_sedes_academicas(
                request.user, Docente.objects.select_related('user', 'sede'), 'sede'
            ).get(pk=pk)
        except Docente.DoesNotExist:
            return Response({'error': 'Docente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if reemplazar:
            ids = request.data.get('materias', [])
            quitar_ids = []
        else:
            ids = request.data.get('agregar', [])
            quitar_ids = request.data.get('quitar', [])
        if not isinstance(ids, list):
            campo = 'materias' if reemplazar else 'agregar'
            return Response({'error': f'{campo} debe ser una lista de ids.'}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(quitar_ids, list):
            return Response({'error': 'quitar debe ser una lista de ids.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            ids = [int(materia_id) for materia_id in ids]
            quitar_ids = [int(materia_id) for materia_id in quitar_ids]
        except (TypeError, ValueError):
            return Response({'error': 'Todos los ids de materias deben ser enteros.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(ids) != len(set(ids)) or len(quitar_ids) != len(set(quitar_ids)):
            return Response({'error': 'La lista de materias contiene ids duplicados.'}, status=status.HTTP_400_BAD_REQUEST)
        if set(ids) & set(quitar_ids):
            return Response({'error': 'Una materia no puede agregarse y quitarse a la vez.'}, status=400)
        if not docente.activo or not docente.user.is_active:
            return Response({'error': 'No se pueden asignar materias a un docente inactivo.'}, status=400)

        materias = list(materia_queryset_para(request.user, Materia.objects).filter(id__in=ids))
        if len(materias) != len(ids):
            return Response(
                {'error': 'Una o más materias no existen o pertenecen a otra sede.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if any(not materia.activa for materia in materias):
            return Response({'error': 'No se pueden asignar materias inactivas.'}, status=400)
        if any(m.sede_id != docente.sede_id for m in materias):
            return Response({'error': 'Docente y materias deben pertenecer a la misma sede.'}, status=400)

        materias_quitar = list(
            materia_queryset_para(request.user, Materia.objects).filter(
                id__in=quitar_ids, docente=docente.user,
            )
        )
        if len(materias_quitar) != len(quitar_ids):
            return Response(
                {'error': 'Solo puedes quitar materias activamente asignadas a este docente.'},
                status=400,
            )

        with transaction.atomic():
            Materia.objects.select_for_update().filter(id__in=ids).update(docente=docente.user)
            if reemplazar:
                materia_queryset_para(request.user, Materia.objects.select_for_update()).filter(
                    docente=docente.user
                ).exclude(id__in=ids).update(docente=None)
            elif quitar_ids:
                Materia.objects.select_for_update().filter(
                    id__in=quitar_ids, docente=docente.user,
                ).update(docente=None)

        crear_log(
            usuario=request.user,
            accion='Asignación de materias a docente',
            modulo='academico',
            detalles={
                'docente_id': docente.id,
                'materias': ids,
                'quitar': quitar_ids,
                'modo': 'reemplazo' if reemplazar else 'adicion',
            },
        )

        return Response(DocenteSerializer(docente).data)


# ─────────────────────────────────────────────
# LAPSOS
# ─────────────────────────────────────────────
ROLES_LAPSOS_GESTION = ('director', 'sistemas', 'coordinador', 'secretaria')


class LapsosView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        """Lista lapsos. Filtros opcionales: ?periodo_escolar=&activo=true/false"""
        qs = Lapso.objects.select_related('periodo', 'periodo__sede')
        ids_sede = sedes_academicas_ids(request.user)
        if ids_sede is not None:
            qs = qs.filter(periodo__sede_id__in=ids_sede)
        periodo = request.query_params.get('periodo_escolar')
        periodo_id = request.query_params.get('periodo_id')
        sede = request.query_params.get('sede')
        activo  = request.query_params.get('activo')
        if periodo:
            qs = qs.filter(periodo_escolar=periodo)
        if periodo_id:
            periodo_obj = PeriodoEscolar.objects.filter(pk=periodo_id).first()
            if not periodo_obj or not sede_permitida(request.user, periodo_obj.sede_id):
                return Response({'error': 'Período no encontrado o no autorizado.'}, status=404)
            qs = qs.filter(
                Q(periodo_id=periodo_id)
                | Q(periodo__isnull=True, periodo_escolar=periodo_obj.nombre)
            )
        if sede:
            if not _sede_id_autorizada(request.user, sede):
                return Response({'error': 'Sede no autorizada.'}, status=403)
            qs = qs.filter(Q(periodo__sede_id=sede) | Q(periodo__isnull=True))
        if activo is not None:
            qs = qs.filter(activo=(activo.lower() == 'true'))
        return _response_lista_con_timestamp(LapsoSerializer(qs, many=True).data)

    def post(self, request):
        """Crea un lapso. Roles permitidos: director, sistemas, coordinador, secretaria."""
        rol = _get_rol(request)
        if not request.user.is_superuser and rol not in ROLES_LAPSOS_GESTION:
            return Response(
                {'error': 'No tienes permisos para crear lapsos.'},
                status=status.HTTP_403_FORBIDDEN
            )
        datos = request.data.copy()
        if not datos.get('periodo_id'):
            nombre_periodo = (datos.get('periodo_escolar') or '').strip()
            periodo_match = (
                PeriodoEscolar.objects.filter(nombre=nombre_periodo).first()
                if nombre_periodo
                else None
            ) or PeriodoEscolar.objects.filter(estado='activo').first()
            if periodo_match:
                datos['periodo_id'] = periodo_match.id
        _, _, error = _contexto_normalizado_autorizado(request.user, datos)
        if error:
            return error
        serializer = LapsoSerializer(data=datos)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ─────────────────────────────────────────────
# NOTAS DE UN GRADO
# ─────────────────────────────────────────────
class NotasGradoView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        """
        Retorna todos los alumnos del grado con sus notas para una materia y lapso.
        Parámetros requeridos: ?materia_id=&lapso_id=
        Si un alumno no tiene Nota aún, se retorna un objeto con campos null.
        """
        materia_id = request.query_params.get('materia_id')
        lapso_id   = request.query_params.get('lapso_id')

        if not materia_id or not lapso_id:
            return Response(
                {'error': 'Se requieren los parámetros materia_id y lapso_id.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            materia = _materia_operacion_para(request, materia_id)
        except Materia.DoesNotExist:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para consultar las notas de esta materia.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        lapso = _lapso_para_materia(request, materia, lapso_id)
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        # Alumnos activos del grado
        alumnos = alumno_queryset_para(request.user, Alumno.objects).filter(
            grado_seccion=materia.grado_seccion
        )
        if materia.sede_id:
            alumnos = alumnos.filter(sede_id=materia.sede_id)

        # Notas existentes — aplicar filtros adicionales vía query params
        # select_related evita 3 queries por nota (alumno, materia, lapso) que
        # NotaSerializer dispara vía sus SerializerMethodField
        notas_qs = Nota.objects.filter(materia=materia, lapso=lapso).select_related('alumno', 'materia', 'lapso')
        filterset = NotaFilter(request.query_params, queryset=notas_qs)
        if filterset.is_valid():
            notas_qs = filterset.qs
        notas_map = {n.alumno_id: n for n in notas_qs}

        alumnos_list = list(alumnos)
        canonicos_map = calcular_calificaciones_para_alumnos(materia, lapso, alumnos_list)

        resultado = []
        for alumno in alumnos_list:
            nota = notas_map.get(alumno.id)
            canonico = canonicos_map[alumno.id]
            if nota:
                fila = NotaSerializer(nota).data
                fila.update({
                    'definitiva': canonico['definitiva'],
                    'aprobado': canonico['aprobado'],
                    'resultado': canonico,
                })
                resultado.append(fila)
            else:
                # Alumno sin nota registrada — retornar objeto vacío
                resultado.append({
                    'id': None,
                    'alumno_id': alumno.id,
                    'alumno_nombre': f"{alumno.nombre} {alumno.apellido}",
                    'materia_id': materia.id,
                    'materia_nombre': materia.nombre,
                    'lapso_id': lapso.id,
                    'lapso_nombre': str(lapso),
                    'evaluacion_1': None,
                    'evaluacion_2': None,
                    'evaluacion_3': None,
                    'evaluacion_4': None,
                    'definitiva': None,
                    'aprobado': None,
                    'observaciones': '',
                    'resultado': canonico,
                })

        return _response_lista_con_timestamp(resultado)

    def post(self, request):
        """
        Guarda/actualiza notas de un grado completo.
        Body: {materia_id, lapso_id, notas: [{alumno_id, evaluacion_1..4, observaciones}]}
        Roles permitidos: director, sistemas, administrador, secretaria,
        o docente únicamente para su propia materia (Materia.docente = request.user).
        """
        serializer = NotaBulkSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        datos = serializer.validated_data
        materia_id = datos['materia_id']
        lapso_id   = datos['lapso_id']
        notas_data = datos['notas']

        try:
            materia = _materia_operacion_para(request, materia_id)
        except Materia.DoesNotExist:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para registrar notas en esta materia.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        lapso = _lapso_para_materia(request, materia, lapso_id)
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not lapso.activo:
            return Response(
                {'error': 'El lapso está cerrado — no se pueden registrar ni editar notas.'},
                status=status.HTTP_409_CONFLICT
            )

        try:
            resultado_guardado = guardar_calificaciones(
                request.user,
                materia,
                lapso,
                motor_esperado='legacy',
                cambios=notas_data,
                motivo_asistencia=request.data.get('motivo_asistencia', ''),
                exigir_motivo=False,
            )
        except ErrorCalificacion as exc:
            return Response(exc.to_dict(), status=exc.status_code)

        # Compatibilidad con el formato legacy de respuesta: cada fila serializada
        # con NotaSerializer + resultado canónico.
        alumnos_ids = [item['alumno_id'] for item in resultado_guardado['guardadas']]
        notas_map = {
            n.alumno_id: n
            for n in Nota.objects.filter(
                materia=materia, lapso=lapso, alumno_id__in=alumnos_ids
            ).select_related('alumno', 'materia', 'lapso')
        }
        resultados_map = {
            a['alumno_id']: a['resultado']
            for a in resultado_guardado['alumnos']
        }
        guardadas = []
        for item in resultado_guardado['guardadas']:
            nota = notas_map.get(item['alumno_id'])
            if nota is None:
                continue
            fila = NotaSerializer(nota).data
            canonico = resultados_map.get(item['alumno_id']) or calcular_calificacion(nota.alumno, materia, lapso)
            fila.update({
                'definitiva': canonico['definitiva'],
                'aprobado': canonico['aprobado'],
                'resultado': canonico,
            })
            guardadas.append(fila)

        return Response({
            'guardadas': guardadas,
            'errores':   [],
        }, status=status.HTTP_200_OK)


# ─────────────────────────────────────────────
# ASISTENCIA
# ─────────────────────────────────────────────
def _contar_dias_lectivos(periodo, desde, hasta):
    if not periodo:
        return 0
    inicio = max(desde, periodo.fecha_inicio)
    fin = min(hasta, periodo.fecha_fin, timezone.localdate())
    if fin < inicio:
        return 0
    excepciones = {
        item.fecha: item.es_lectivo
        for item in DiaCalendarioEscolar.objects.filter(
            periodo=periodo, fecha__gte=inicio, fecha__lte=fin,
        )
    }
    total = 0
    cursor = inicio
    while cursor <= fin:
        total += int(excepciones.get(cursor, cursor.weekday() < 5))
        cursor += timedelta(days=1)
    return total


class AsistenciaView(APIView):
    permission_classes = [IsAcademicoRead]

    @staticmethod
    def _fecha_lectiva(periodo, fecha):
        excepcion = DiaCalendarioEscolar.objects.filter(periodo=periodo, fecha=fecha).first()
        return excepcion.es_lectivo if excepcion else fecha.weekday() < 5

    @staticmethod
    def _respuesta_con_jornada(data, jornada, fecha_lectiva=True, status_code=status.HTTP_200_OK):
        respuesta = Response(data, status=status_code)
        respuesta['X-Asistencia-Jornada-Id'] = str(jornada.pk) if jornada else ''
        respuesta['X-Asistencia-Version'] = str(jornada.version) if jornada else '0'
        respuesta['X-Asistencia-Fecha-Lectiva'] = 'true' if fecha_lectiva else 'false'
        return respuesta

    def get(self, request):
        """
        Retorna la lista de alumnos de un grado con su asistencia del día.
        Parámetros requeridos: ?grado_seccion=&fecha=YYYY-MM-DD
        Si un alumno no tiene registro para esa fecha, presente=null.

        El roster sale en orden alfabético (apellido, nombre) y cada fila trae
        `numero_lista` (posición en ese orden) y `alumno_foto` (URL absoluta o
        null) para el pase de lista del portal docente.
        """
        grado = request.query_params.get('grado_seccion')
        fecha = request.query_params.get('fecha')
        seccion_id = request.query_params.get('seccion_id') or request.query_params.get('grado_id')
        periodo_id = request.query_params.get('periodo_id')
        seccion = None
        periodo = None
        if seccion_id:
            seccion = GradoSeccion.objects.select_related('periodo').filter(pk=seccion_id).first()
            if not seccion or not sede_permitida(request.user, seccion.periodo.sede_id):
                return Response({'error': 'Sección no encontrada o no autorizada.'}, status=404)
            grado = seccion.nombre
            periodo_id = periodo_id or seccion.periodo_id
            periodo = seccion.periodo

        if not grado or not fecha:
            return Response(
                {'error': 'Se requieren los parámetros grado_seccion y fecha.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            fecha_obj = date.fromisoformat(fecha)
        except (TypeError, ValueError):
            return Response(
                {'error': 'La fecha debe usar el formato YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not seccion:
            candidatas = GradoSeccion.objects.select_related('periodo').filter(
                nombre=grado, periodo__estado='activo', activo=True,
            )
            seccion = next(
                (item for item in candidatas if sede_permitida(request.user, item.periodo.sede_id)),
                None,
            )
            if seccion:
                periodo = seccion.periodo
                periodo_id = periodo.pk

        if not IsDocenteAsignadoOrSecretariaOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para consultar la asistencia de esta sección.'},
                status=status.HTTP_403_FORBIDDEN
            )

        alumnos = alumno_queryset_para(request.user, Alumno.objects).filter(
            grado_seccion=grado
        ).order_by('apellido', 'nombre', 'id')
        asistencias_qs = filtrar_sedes_academicas(
            request.user,
            Asistencia.objects.filter(alumno__grado_seccion=grado, fecha=fecha),
            'alumno__sede',
        ).select_related('alumno')
        if periodo_id:
            asistencias_qs = asistencias_qs.filter(Q(periodo_id=periodo_id) | Q(periodo_id__isnull=True))
        if seccion_id:
            asistencias_qs = asistencias_qs.filter(Q(grado_id=seccion_id) | Q(grado_id__isnull=True))
        if _get_rol(request) == 'docente' and not request.user.is_superuser:
            asistencias_qs = asistencias_qs.filter(alumno_id__in=alumnos.values('id'))
        # Aplicar filtros adicionales vía query params (presente, justificada, etc.)
        filterset = AsistenciaFilter(request.query_params, queryset=asistencias_qs)
        if filterset.is_valid():
            asistencias_qs = filterset.qs
        asistencias_map = {a.alumno_id: a for a in asistencias_qs}

        resultado = []
        for numero_lista, alumno in enumerate(alumnos, start=1):
            asistencia = asistencias_map.get(alumno.id)
            if asistencia:
                fila = AsistenciaSerializer(asistencia).data
            else:
                fila = {
                    'id': None,
                    'alumno_id': alumno.id,
                    'alumno_nombre': f"{alumno.nombre} {alumno.apellido}",
                    'fecha': fecha,
                    'presente': None,
                    'justificada': False,
                    'estado': None,
                    'observacion': '',
                    'actualizado_en': None,
                }
            fila['numero_lista'] = numero_lista
            fila['alumno_foto'] = request.build_absolute_uri(alumno.foto.url) if alumno.foto else None
            fila['alumno_genero'] = alumno.genero
            resultado.append(fila)

        jornada = None
        if seccion and periodo:
            jornada = JornadaAsistencia.objects.filter(
                sede_id=periodo.sede_id, periodo=periodo, grado=seccion, fecha=fecha_obj,
            ).first()
        for fila in resultado:
            fila['jornada_id'] = jornada.pk if jornada else None
            fila['jornada_version'] = jornada.version if jornada else 0
        fecha_lectiva = self._fecha_lectiva(periodo, fecha_obj) if periodo else fecha_obj.weekday() < 5
        return self._respuesta_con_jornada(resultado, jornada, fecha_lectiva)

    def _grado_seccion_objetivo(self, request):
        # GET envía grado_seccion por query params; POST lo envía en el body.
        grado = request.query_params.get('grado_seccion') or request.data.get('grado_seccion')
        seccion_id = request.query_params.get('seccion_id') or request.data.get('seccion_id')
        if not grado and seccion_id:
            grado = GradoSeccion.objects.filter(pk=seccion_id).values_list('nombre', flat=True).first()
        return grado

    def post(self, request):
        """
        Guarda/actualiza la asistencia masiva de un grado en un día.
        Body: {fecha, grado_seccion, registros: [{alumno_id, estado, observacion, actualizado_en}]}
        Roles permitidos: director, sistemas, administrador, secretaria,
        o docente si tiene una materia activa asignada en esa sección.

        Todo o nada:
        - 400 si algún alumno no pertenece a `grado_seccion` (el permiso se
          valida por sección, así que un alumno ajeno no puede colarse).
        - 409 si algún registro cambió desde que el cliente lo cargó (otra
          persona lo guardó desde el panel o el portal docente). Responde con
          los registros actuales en `conflictos` para que el cliente los muestre.
        """
        if not IsDocenteAsignadoOrSecretariaOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para registrar asistencia en esta sección.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = AsistenciaBulkSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        datos     = serializer.validated_data
        fecha     = datos['fecha']
        grado     = datos['grado_seccion']
        periodo_id = datos.get('periodo_id')
        seccion_id = datos.get('seccion_id')
        jornada_id = datos.get('jornada_id')
        version = datos['version']
        registros = datos['registros']

        seccion = None
        periodo = None
        if seccion_id:
            seccion = GradoSeccion.objects.select_related('periodo').filter(pk=seccion_id).first()
            if not seccion or not sede_permitida(request.user, seccion.periodo.sede_id):
                return Response({'error': 'Sección no encontrada o no autorizada.'}, status=404)
            if seccion.nombre != grado:
                return Response({'error': 'grado_seccion no coincide con seccion_id.'}, status=400)
            periodo = seccion.periodo
        elif periodo_id:
            periodo = PeriodoEscolar.objects.filter(pk=periodo_id).first()
            if not periodo or not sede_permitida(request.user, periodo.sede_id):
                return Response({'error': 'Período no encontrado o no autorizado.'}, status=404)

        if not seccion:
            candidatas = GradoSeccion.objects.select_related('periodo').filter(
                nombre=grado, periodo__estado='activo', activo=True,
            )
            seccion = next(
                (item for item in candidatas if sede_permitida(request.user, item.periodo.sede_id)),
                None,
            )
            if not seccion:
                return Response(
                    {'error': 'No se pudo resolver una sección activa y autorizada.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            periodo = seccion.periodo

        # Se permite crear y corregir asistencias de cualquier día anterior.
        # El límite superior evita anticipar registros; el inferior lo marca
        # el período escolar seleccionado y no el rol de la persona usuaria.
        if fecha > timezone.localdate():
            return Response(
                {'error': 'No se puede registrar asistencia en una fecha futura.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not periodo.fecha_inicio <= fecha <= periodo.fecha_fin:
            return Response(
                {'error': 'La fecha no pertenece al período escolar seleccionado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not self._fecha_lectiva(periodo, fecha):
            return Response(
                {'error': 'La fecha seleccionada no es una jornada lectiva.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Prefetch de todos los alumnos del payload en una sola query (antes:
        # 1 query por fila con Alumno.objects.get() dentro del loop).
        alumno_ids  = [item['alumno_id'] for item in registros]
        # El scope de sede se aplica antes de resolver IDs, pero la pertenencia
        # a la sección se valida abajo para conservar el contrato
        # ``alumnos_ajenos`` (la UI lo usa para explicar el rechazo atómico).
        alumnos_scope = filtrar_sedes_academicas(request.user, Alumno.objects, 'sede')
        if _get_rol(request) == 'docente' and not request.user.is_superuser:
            sedes_docente = list(
                Materia.objects.filter(docente=request.user, activa=True)
                .exclude(sede_id=None)
                .values_list('sede_id', flat=True)
            )
            if sedes_docente:
                from multisede.models import Sede
                if Sede.objects.filter(activa=True).count() <= 1:
                    alumnos_scope = alumnos_scope.filter(
                        Q(sede_id__in=sedes_docente) | Q(sede_id__isnull=True)
                    )
                else:
                    alumnos_scope = alumnos_scope.filter(sede_id__in=sedes_docente)
        alumnos_map = {
            a.id: a for a in alumnos_scope.filter(pk__in=alumno_ids)
        }

        if len(alumnos_map) != len(set(alumno_ids)):
            return Response(
                {'error': 'Uno o más alumnos no existen o no pertenecen a una sección autorizada.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ajenos = [a for a in alumnos_map.values() if a.grado_seccion != grado]
        if ajenos:
            nombres = ', '.join(f"{a.nombre} {a.apellido}" for a in ajenos)
            return Response(
                {'error': f'No pertenecen a {grado}: {nombres}. Recarga la lista.',
                 'alumnos_ajenos': [a.id for a in ajenos]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        guardadas = []

        with transaction.atomic():
            # Serializar por sección también protege la primera creación,
            # cuando todavía no existe una JornadaAsistencia que bloquear.
            seccion = GradoSeccion.objects.select_for_update().select_related('periodo').get(pk=seccion.pk)
            jornada, _ = JornadaAsistencia.objects.select_for_update().get_or_create(
                sede_id=periodo.sede_id,
                periodo=periodo,
                grado=seccion,
                fecha=fecha,
                defaults={'creada_por': request.user},
            )

            if jornada_id is not None and jornada_id != jornada.pk:
                return self._respuesta_con_jornada(
                    {'error': 'La jornada cambió mientras tenías la lista abierta.',
                     'jornada': {'id': jornada.pk, 'version': jornada.version}},
                    jornada,
                    status_code=status.HTTP_409_CONFLICT,
                )
            if version != jornada.version:
                actuales = Asistencia.objects.filter(jornada=jornada).select_related('alumno')
                return self._respuesta_con_jornada(
                    {'error': 'Otra persona actualizó esta jornada. Se cargó la versión actual para que la revises.',
                     'jornada': {'id': jornada.pk, 'version': jornada.version},
                     'conflictos': AsistenciaSerializer(actuales, many=True).data},
                    jornada,
                    status_code=status.HTTP_409_CONFLICT,
                )

            # Bloquea los registros existentes del día para que la verificación
            # de versión y el guardado no se intercalen con otro request.
            existentes = {
                a.alumno_id: a
                for a in Asistencia.objects.select_for_update()
                .filter(alumno_id__in=alumno_ids, fecha=fecha)
                .select_related('alumno')
            }

            conflictos = [
                existentes[item['alumno_id']]
                for item in registros
                if 'actualizado_en' in item
                and item['alumno_id'] in existentes
                and existentes[item['alumno_id']].actualizado_en != item['actualizado_en']
            ]
            if conflictos:
                nombres = ', '.join(f"{a.alumno.nombre} {a.alumno.apellido}" for a in conflictos)
                return Response(
                    {'error': f'Otra persona modificó la asistencia de {nombres} mientras tenías la lista abierta. '
                              'Se cargó su versión; revisa y vuelve a guardar.',
                     'conflictos': AsistenciaSerializer(conflictos, many=True).data},
                    status=status.HTTP_409_CONFLICT,
                )

            for item in registros:
                alumno_id = item['alumno_id']
                alumno = alumnos_map[alumno_id]

                asistencia, _ = Asistencia.objects.update_or_create(
                    alumno=alumno,
                    fecha=fecha,
                    defaults={
                        'presente':       item['presente'],
                        'justificada':    item.get('justificada', False),
                        'estado':         item.get('estado'),
                        'observacion':    item.get('observacion', ''),
                        'registrado_por': request.user,
                        'periodo': periodo,
                        'grado': seccion,
                        'sede_id': periodo.sede_id if periodo else alumno.sede_id,
                        'jornada': jornada,
                    }
                )
                # update_or_create no cachea la relación FK cuando toma la rama
                # "update" (registro ya existente) — sin esto AsistenciaSerializer
                # dispararía 1 query más (alumno) por cada registro ya existente.
                asistencia.alumno = alumno
                guardadas.append(AsistenciaSerializer(asistencia).data)

            jornada.version += 1
            jornada.save(update_fields=['version', 'actualizada_en'])

        return self._respuesta_con_jornada({
            'guardadas': guardadas,
            'errores': [],
            'jornada': {'id': jornada.pk, 'version': jornada.version},
        }, jornada)


# ─────────────────────────────────────────────
# RESUMEN DE ASISTENCIA POR ALUMNO / MES
# ─────────────────────────────────────────────
class ResumenAsistenciaView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        """
        Retorna resumen de asistencia de un alumno en un mes/año dado.
        Parámetros requeridos: ?alumno_id=&mes=&anio=
        """
        alumno_id = request.query_params.get('alumno_id')
        mes       = request.query_params.get('mes')
        anio      = request.query_params.get('anio')

        if not alumno_id or not mes or not anio:
            return Response(
                {'error': 'Se requieren los parámetros alumno_id, mes y anio.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Resuelve primero dentro de las sedes visibles. La pertenencia a
            # una sección concreta del docente se valida después para
            # distinguir un ID inexistente (404) de un alumno no asignado (403).
            alumno = filtrar_sedes_academicas(
                request.user, Alumno.objects, 'sede'
            ).get(pk=alumno_id)
        except Alumno.DoesNotExist:
            return Response({'error': 'Alumno no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if _get_rol(request) == 'docente' and not _docente_tiene_seccion(
            request.user, alumno.grado_seccion, alumno.sede_id
        ):
            return Response({'error': 'Alumno no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            mes  = int(mes)
            anio = int(anio)
        except ValueError:
            return Response({'error': 'mes y anio deben ser números enteros.'}, status=status.HTTP_400_BAD_REQUEST)

        asistencias = Asistencia.objects.filter(
            alumno=alumno,
            fecha__month=mes,
            fecha__year=anio,
        )

        total_dias        = asistencias.count()
        dias_presentes    = asistencias.filter(presente=True).count()
        ausencias         = asistencias.filter(presente=False).count()
        ausencias_justif  = asistencias.filter(presente=False, justificada=True).count()
        retardos          = asistencias.filter(estado='R').count()
        periodo_id = asistencias.exclude(periodo_id=None).values_list('periodo_id', flat=True).first()
        periodo = PeriodoEscolar.objects.filter(pk=periodo_id).first()
        if not periodo and alumno.sede_id:
            periodo = PeriodoEscolar.objects.filter(
                sede_id=alumno.sede_id,
                fecha_inicio__lte=date(anio, mes, 28),
                fecha_fin__gte=date(anio, mes, 1),
            ).order_by('-fecha_inicio').first()
        siguiente_mes = date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1)
        fin_mes = siguiente_mes - timedelta(days=1)
        dias_esperados = _contar_dias_lectivos(periodo, date(anio, mes, 1), fin_mes)
        porcentaje = round((dias_presentes / dias_esperados * 100), 2) if dias_esperados else 0
        cobertura = round((total_dias / dias_esperados * 100), 2) if dias_esperados else 0

        return Response({
            'alumno_id':            alumno.id,
            'alumno_nombre':        f"{alumno.nombre} {alumno.apellido}",
            'mes':                  mes,
            'anio':                 anio,
            'total_dias':           total_dias,
            'dias_presentes':       dias_presentes,
            'dias_lectivos_esperados': dias_esperados,
            'cobertura_captura':    cobertura,
            'ausencias':            ausencias,
            'ausencias_justificadas': ausencias_justif,
            'retardos':             retardos,
            'porcentaje_asistencia': porcentaje,
        })


# ─────────────────────────────────────────────
# HORARIOS
# ─────────────────────────────────────────────
def _buscar_choque_horario(materia, dia_semana, hora_inicio, hora_fin, aula,
                           excluir_pk=None, paquete_id=None):
    """
    Verifica si el bloque propuesto (dia_semana, hora_inicio-hora_fin) choca con
    otro HorarioClase existente para el MISMO docente (en cualquier grado_seccion,
    no solo el grado de `materia`), la MISMA aula (si viene informada), o el
    MISMO grado_seccion (un grado no puede tener dos clases simultáneas,
    aunque no compartan docente ni aula — ej. ambas materias sin docente
    asignado). Este último chequeo se agregó en la auditoría 2026-09-15: antes,
    si ninguna de las dos clases tenía docente ni aula informados, no había
    forma de detectar el choque.

    Comparación por rango horario (no solo igualdad exacta de hora), para detectar
    solapamientos parciales — ej. 07:00-08:00 vs 07:30-08:30 sí chocan.

    Retorna una tupla (HorarioClase en conflicto, mismo_docente, misma_aula,
    mismo_grado), o (None, False, False, False) si no hay choque.
    """
    if not hora_inicio or not hora_fin:
        return None, False, False, False

    # select_for_update(): los dos callers (HorariosView.post,
    # HorarioDetailView.put) envuelven el chequeo + guardado en
    # transaction.atomic(), así que esto bloquea las filas candidatas hasta
    # que la transacción termine, evitando que dos requests concurrentes
    # pasen ambos el chequeo antes de que cualquiera guarde. En SQLite
    # (dev/test) Django ignora el FOR UPDATE silenciosamente; el bloqueo real
    # aplica en motores que sí lo soportan (ej. PostgreSQL).
    candidatos = HorarioClase.objects.select_for_update().filter(
        dia_semana=dia_semana,
    ).select_related('materia')
    if excluir_pk is not None:
        candidatos = candidatos.exclude(pk=excluir_pk)
    docente_id = materia.docente_id if materia else None
    grado_seccion = materia.grado_seccion if materia else None
    aula_normalizada = (aula or '').strip()

    # Grado y aula pertenecen a una jornada concreta: no deben chocar con
    # paquetes distintos. El docente, en cambio, puede dictar Primaria y
    # Secundaria en paquetes separados durante el mismo período escolar;
    # por eso su validación cruza todos los paquetes de ese período.
    filtro_choque = Q()
    paquete_actual = None
    if paquete_id is not None:
        paquete_actual = PaqueteHorario.objects.filter(pk=paquete_id).only('periodo_escolar').first()

    if grado_seccion:
        grado_q = Q(materia__grado_seccion=grado_seccion)
        filtro_choque |= grado_q & (Q(bloque__paquete_id=paquete_id) if paquete_id is not None else Q())
    if docente_id:
        docente_q = Q(materia__docente_id=docente_id)
        if paquete_actual:
            docente_q &= Q(bloque__paquete__periodo_escolar=paquete_actual.periodo_escolar)
        filtro_choque |= docente_q
    if aula_normalizada:
        aula_q = Q(aula=aula_normalizada)
        filtro_choque |= aula_q & (Q(bloque__paquete_id=paquete_id) if paquete_id is not None else Q())

    candidatos = candidatos.filter(filtro_choque)

    for otro in candidatos:
        # Solapamiento de rango horario (intervalos semiabiertos [inicio, fin))
        if hora_inicio < otro.hora_fin and otro.hora_inicio < hora_fin:
            mismo_docente = bool(docente_id and otro.materia.docente_id == docente_id)
            misma_aula = bool(aula_normalizada and otro.aula.strip() == aula_normalizada)
            mismo_grado = bool(grado_seccion and otro.materia.grado_seccion == grado_seccion)
            if mismo_docente or misma_aula or mismo_grado:
                return otro, mismo_docente, misma_aula, mismo_grado
    return None, False, False, False


def _mensaje_choque_horario(otro, mismo_docente, misma_aula, mismo_grado):
    detalle = (
        f"'{otro.materia.nombre}' ({otro.materia.grado_seccion}) "
        f"el {otro.get_dia_semana_display()} de {otro.hora_inicio:%H:%M} a {otro.hora_fin:%H:%M}"
    )
    motivos = []
    if mismo_docente:
        motivos.append('el docente ya tiene clase asignada')
    if misma_aula:
        motivos.append("el aula ya está ocupada")
    if mismo_grado:
        motivos.append('el grado ya tiene otra clase asignada')
    motivo = ' y '.join(motivos) if motivos else 'hay un choque de horario'
    return f"Choque de horario: {motivo} en {detalle}."


class HorariosView(APIView):
    # Antes IsAuthenticated (cualquier rol, incluidos docentes, podía
    # consultar el horario de cualquier grado/sección). Restringido a
    # secretaria/director/sistemas/administrador — auditoría 2026-09-15, H7.
    # POST sigue exigiendo además IsAdminOrAbove (más estricto) en su propio
    # chequeo manual dentro de post().
    permission_classes = [IsSecretariaOrAbove]

    def get(self, request):
        """
        Retorna el horario semanal de un grado como lista plana (mismo
        contrato que DocenteMiHorarioView): cada elemento es un
        HorarioClaseSerializer, con `dia_semana` en el mismo formato string
        ('lunes'..'viernes') que usa el modelo. Antes se devolvía un objeto
        agrupado por día, que el frontend (useHorarios.js) nunca consumía
        correctamente — ver auditoría 2026-09-15 (NOTAS_TECNICAS.md).
        Parámetro requerido: ?grado_seccion=
        """
        grado = request.query_params.get('grado_seccion')
        docente_id = request.query_params.get('docente_id')
        periodo_id = request.query_params.get('periodo_id')
        seccion_id = request.query_params.get('seccion_id') or request.query_params.get('grado_id')
        if periodo_id or seccion_id:
            periodo, seccion, error = _contexto_normalizado_autorizado(request.user, request.query_params)
            if error:
                return error
            if seccion:
                grado = seccion.nombre
                periodo_id = periodo_id or seccion.periodo_id
        if not grado and not docente_id and not periodo_id:
            return Response(
                {'error': 'Se requiere el parámetro grado_seccion o docente_id.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        horarios = filtrar_sedes_academicas(
            request.user,
            HorarioClase.objects.filter(materia__activa=True).select_related('materia'),
            'materia__sede',
        )
        if grado:
            horarios = horarios.filter(materia__grado_seccion=grado)
        if docente_id:
            horarios = horarios.filter(materia__docente_id=docente_id)
        if periodo_id:
            horarios = horarios.filter(periodo_id=periodo_id)
        if seccion_id:
            horarios = horarios.filter(grado_id=seccion_id)

        # Un mismo grado_seccion puede repetirse en distintos periodos/sedes
        # (paquetes distintos) — sin este filtro se mezclaban horarios de
        # paquetes distintos que comparten el mismo nombre de grado.
        paquete_id = request.query_params.get('paquete')
        if paquete_id:
            horarios = horarios.filter(bloque__paquete_id=paquete_id)

        return Response(HorarioClaseSerializer(horarios, many=True).data)

    def post(self, request):
        """
        Crea una entrada de horario.
        Roles permitidos: director, sistemas, administrador.
        """
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para crear horarios.'},
                status=status.HTTP_403_FORBIDDEN
            )
        _, _, error = _contexto_normalizado_autorizado(request.user, request.data)
        if error:
            return error
        serializer = HorarioClaseSerializer(data=request.data)
        if serializer.is_valid():
            materia = serializer.validated_data.get('materia')
            bloque = serializer.validated_data.get('bloque')
            if not sede_permitida(request.user, materia.sede_id):
                return Response({'error': 'Materia no autorizada.'}, status=status.HTTP_403_FORBIDDEN)
            if bloque and not sede_permitida(request.user, bloque.paquete.sede_id):
                return Response({'error': 'Bloque no autorizado.'}, status=status.HTTP_403_FORBIDDEN)
            if bloque and materia.sede_id != bloque.paquete.sede_id:
                return Response({'error': 'Materia y bloque deben pertenecer a la misma sede.'}, status=400)
            periodo = serializer.validated_data.get('periodo') or (
                bloque.paquete.periodo if bloque else materia.periodo
            )
            grado = serializer.validated_data.get('grado') or materia.grado
            if periodo and materia.periodo_id and materia.periodo_id != periodo.id:
                return Response({'error': 'La materia pertenece a otro período.'}, status=400)
            if grado and materia.grado_id and materia.grado_id != grado.id:
                return Response({'error': 'La materia pertenece a otra sección.'}, status=400)
            if grado and periodo and grado.periodo_id != periodo.id:
                return Response({'error': 'La sección pertenece a otro período.'}, status=400)
            if bloque and periodo and bloque.paquete.periodo_id and bloque.paquete.periodo_id != periodo.id:
                return Response({'error': 'El bloque pertenece a otro período.'}, status=400)
            with transaction.atomic():
                otro, mismo_docente, misma_aula, mismo_grado = _buscar_choque_horario(
                    materia,
                    serializer.validated_data.get('dia_semana'),
                    serializer.validated_data.get('hora_inicio'),
                serializer.validated_data.get('hora_fin'),
                serializer.validated_data.get('aula'),
                paquete_id=getattr(serializer.validated_data.get('bloque'), 'paquete_id', None),
                )
                if otro:
                    return Response(
                        {'error': _mensaje_choque_horario(otro, mismo_docente, misma_aula, mismo_grado)},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                serializer.save(periodo=periodo, grado=grado)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)



# ─────────────────────────────────────────────
# HORARIO — DETALLE (PUT / DELETE)
# ─────────────────────────────────────────────
class HorarioDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def _get_horario(self, request, pk):
        try:
            return filtrar_sedes_academicas(
                request.user,
                HorarioClase.objects.select_related('materia', 'bloque__paquete'),
                'materia__sede',
            ).get(pk=pk)
        except HorarioClase.DoesNotExist:
            return None

    def put(self, request, pk):
        """Actualiza un horario existente. Roles: director, sistemas, administrador."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para editar horarios.'},
                status=status.HTTP_403_FORBIDDEN
            )
        horario = self._get_horario(request, pk)
        if not horario:
            return Response({'error': 'Horario no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        _, _, error = _contexto_normalizado_autorizado(request.user, request.data, horario)
        if error:
            return error
        serializer = HorarioClaseSerializer(horario, data=request.data, partial=True)
        if serializer.is_valid():
            nueva_materia = serializer.validated_data.get('materia', horario.materia)
            nuevo_bloque = serializer.validated_data.get('bloque', horario.bloque)
            if not sede_permitida(request.user, nueva_materia.sede_id):
                return Response({'error': 'Materia no autorizada.'}, status=status.HTTP_403_FORBIDDEN)
            if nuevo_bloque and not sede_permitida(request.user, nuevo_bloque.paquete.sede_id):
                return Response({'error': 'Bloque no autorizado.'}, status=status.HTTP_403_FORBIDDEN)
            if nuevo_bloque and nueva_materia.sede_id != nuevo_bloque.paquete.sede_id:
                return Response({'error': 'Materia y bloque deben pertenecer a la misma sede.'}, status=400)
            nuevo_periodo = serializer.validated_data.get('periodo', horario.periodo)
            nuevo_grado = serializer.validated_data.get('grado', horario.grado)
            if nuevo_periodo and nueva_materia.periodo_id and nueva_materia.periodo_id != nuevo_periodo.id:
                return Response({'error': 'La materia pertenece a otro período.'}, status=400)
            if nuevo_grado and nueva_materia.grado_id and nueva_materia.grado_id != nuevo_grado.id:
                return Response({'error': 'La materia pertenece a otra sección.'}, status=400)
            with transaction.atomic():
                datos = serializer.validated_data
                materia = datos.get('materia', horario.materia)
                dia_semana = datos.get('dia_semana', horario.dia_semana)
                hora_inicio = datos.get('hora_inicio', horario.hora_inicio)
                hora_fin = datos.get('hora_fin', horario.hora_fin)
                aula = datos.get('aula', horario.aula)
                otro, mismo_docente, misma_aula, mismo_grado = _buscar_choque_horario(
                    materia, dia_semana, hora_inicio, hora_fin, aula,
                    excluir_pk=horario.pk,
                    paquete_id=getattr(datos.get('bloque', horario.bloque), 'paquete_id', None),
                )
                if otro:
                    return Response(
                        {'error': _mensaje_choque_horario(otro, mismo_docente, misma_aula, mismo_grado)},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        """Elimina un horario. Roles: director, sistemas, administrador."""
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para eliminar horarios.'},
                status=status.HTTP_403_FORBIDDEN
            )
        horario = self._get_horario(request, pk)
        if not horario:
            return Response({'error': 'Horario no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        horario.delete()
        return Response({'mensaje': 'Horario eliminado correctamente.'}, status=status.HTTP_200_OK)


class HorarioIntercambiarView(APIView):
    """Intercambia dos clases de una misma jornada en una única transacción."""
    permission_classes = [IsAcademicoRead]

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'No tienes permisos para editar horarios.'}, status=status.HTTP_403_FORBIDDEN)
        origen_id = request.data.get('origen_id')
        destino_id = request.data.get('destino_id')
        if not origen_id or not destino_id or str(origen_id) == str(destino_id):
            return Response({'error': 'Selecciona dos clases distintas para intercambiar.'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            clases = list(filtrar_sedes_academicas(
                request.user,
                HorarioClase.objects.select_for_update().select_related('materia', 'bloque__paquete'),
                'materia__sede',
            ).filter(pk__in=[origen_id, destino_id]))
            if len(clases) != 2:
                return Response({'error': 'Una de las clases ya no existe.'}, status=status.HTTP_404_NOT_FOUND)
            origen = next(clase for clase in clases if str(clase.pk) == str(origen_id))
            destino = next(clase for clase in clases if str(clase.pk) == str(destino_id))
            if origen.pineado or destino.pineado:
                return Response({'error': 'No se puede intercambiar una clase bloqueada.'}, status=status.HTTP_400_BAD_REQUEST)
            if not origen.bloque_id or not destino.bloque_id or origen.bloque.paquete_id != destino.bloque.paquete_id:
                return Response({'error': 'Solo se pueden intercambiar clases del mismo paquete de horario.'}, status=status.HTTP_400_BAD_REQUEST)

            # Se verifica cada ubicación final ignorando las dos clases del
            # intercambio. Así no se rechaza por un choque temporal entre
            # ellas, pero se mantienen las reglas reales de docente/aula/grado.
            for clase, bloque in ((origen, destino.bloque), (destino, origen.bloque)):
                otro, mismo_docente, misma_aula, mismo_grado = _buscar_choque_horario(
                    clase.materia, bloque.dia_semana, bloque.hora_inicio, bloque.hora_fin,
                    clase.aula, excluir_pk=origen.pk if clase.pk == destino.pk else destino.pk,
                    paquete_id=bloque.paquete_id,
                )
                if otro:
                    return Response({'error': _mensaje_choque_horario(otro, mismo_docente, misma_aula, mismo_grado)}, status=status.HTTP_400_BAD_REQUEST)

            origen_bloque, destino_bloque = origen.bloque, destino.bloque
            # Libera temporalmente un extremo para no violar el constraint
            # único (bloque, grado) durante el estado intermedio del swap.
            HorarioClase.objects.filter(pk=origen.pk).update(bloque=None)
            destino.bloque, destino.dia_semana, destino.hora_inicio, destino.hora_fin = origen_bloque, origen_bloque.dia_semana, origen_bloque.hora_inicio, origen_bloque.hora_fin
            destino.save()
            origen.bloque, origen.dia_semana, origen.hora_inicio, origen.hora_fin = destino_bloque, destino_bloque.dia_semana, destino_bloque.hora_inicio, destino_bloque.hora_fin
            origen.save()

        return Response(HorarioClaseSerializer([origen, destino], many=True).data)


# ─────────────────────────────────────────────
# BOLETÍN
# ─────────────────────────────────────────────
class BoletinView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        """
        Retorna todos los datos necesarios para generar el boletín de un alumno en un lapso.
        Parámetros requeridos: ?alumno_id=&lapso_id=
        """
        alumno_id = request.query_params.get('alumno_id')
        lapso_id  = request.query_params.get('lapso_id')

        if not alumno_id or not lapso_id:
            return Response(
                {'error': 'Se requieren los parámetros alumno_id y lapso_id.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            alumno = alumno_queryset_para(
                request.user,
                Alumno.objects.select_related('representante', 'sede', 'sede__configuracion'),
            ).get(pk=alumno_id)
        except Alumno.DoesNotExist:
            return Response({'error': 'Alumno no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        lapso = _lapso_para_alumno(request, alumno, lapso_id)
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        materias_alumno = materia_queryset_para(request.user, Materia.objects).filter(
            grado_seccion=alumno.grado_seccion,
            activa=True,
            sede_id=alumno.sede_id,
        )
        if lapso.periodo_id:
            materias_alumno = materias_alumno.filter(periodo_id=lapso.periodo_id)

        if not lapso.activo:
            cierre = CierreLapso.objects.filter(
                lapso=lapso, reabierto_en__isnull=True,
            ).order_by('-version').first()
            if cierre:
                boletin_cerrado = cierre.snapshot.get('boletines', {}).get(str(alumno.id))
                if boletin_cerrado is not None:
                    return Response(boletin_cerrado)

        materias_notas = []
        materias = materias_alumno.order_by('nombre')
        notas_map = {
            n.materia_id: n for n in Nota.objects.filter(
                alumno=alumno, lapso=lapso, materia__in=materias,
            )
        }
        # AUD-03 / SIGN-02: Integrar ajustes publicados de un Consejo de Evaluación cerrado sin silenciar errores
        ajustes_consejo_map = {}
        consejo_cerrado = None
        try:
            from consejo_evaluacion.models import EvaluationCouncil, GradeAdjustment
        except ImportError:
            EvaluationCouncil = None
            GradeAdjustment = None

        if EvaluationCouncil is not None and GradeAdjustment is not None:
            consejo_cerrado = (
                EvaluationCouncil.objects.filter(
                    estado='cerrado',
                    sede_id=alumno.sede_id,
                    lapso=lapso,
                    grado__nombre__iexact=alumno.grado_seccion,
                )
                .order_by('-cerrado_en', '-id')
                .first()
            )
            if consejo_cerrado:
                ajustes_consejo_map = {
                    aj.snapshot.materia_id: aj
                    for aj in GradeAdjustment.objects.filter(
                        council_student__council=consejo_cerrado,
                        council_student__alumno=alumno,
                        publicado=True,
                    ).select_related('snapshot')
                }

        definitivas_promedio = []
        for materia in materias:
            nota = notas_map.get(materia.id)
            canonico = calcular_calificacion(alumno, materia, lapso)
            ajuste_consejo = ajustes_consejo_map.get(materia.id)
            definitiva_efectiva = (
                ajuste_consejo.nota_ajustada if ajuste_consejo is not None else canonico['definitiva']
            )
            aprobado_efectivo = (
                (ajuste_consejo.nota_ajustada >= Decimal(str(consejo_cerrado.configuracion_efectiva['umbral_aprobatorio'])))
                if ajuste_consejo is not None
                else canonico['aprobado']
            )
            if definitiva_efectiva is not None and canonico['cuenta_para_promedio']:
                definitivas_promedio.append(Decimal(str(definitiva_efectiva)))
            materias_notas.append({
                'materia_id': materia.id,
                'materia_nombre': materia.nombre,
                'evaluacion_1': nota.evaluacion_1 if nota else None,
                'evaluacion_2': nota.evaluacion_2 if nota else None,
                'evaluacion_3': nota.evaluacion_3 if nota else None,
                'evaluacion_4': nota.evaluacion_4 if nota else None,
                'nota_original': str(ajuste_consejo.nota_original) if ajuste_consejo is not None else None,
                'diferencia_consejo': str(ajuste_consejo.diferencia) if ajuste_consejo is not None else None,
                'definitiva': definitiva_efectiva,
                'definitiva_letra': canonico['definitiva_literal'],
                'aprobado': aprobado_efectivo,
                'cuenta_para_promedio': canonico['cuenta_para_promedio'],
                'resultado': canonico,
            })
        promedio_general = (
            sum(definitivas_promedio) / len(definitivas_promedio)
            if definitivas_promedio else None
        )

        # Resumen de asistencia durante el período del lapso
        asistencias = Asistencia.objects.filter(
            alumno=alumno,
            fecha__gte=lapso.fecha_inicio,
            fecha__lte=lapso.fecha_fin,
        )
        total_dias     = asistencias.count()
        dias_presentes = asistencias.filter(presente=True).count()

        # Datos institucionales normalizados del colegio según contexto de sede
        datos_colegio = construir_datos_colegio(
            alumno=alumno,
            periodo=lapso.periodo,
            periodo_escolar=lapso.periodo_escolar,
        )

        # Configuración unificada de boletines (título, subtítulo, pie, firmante, indicadores)
        from .models import ConfiguracionBoletin
        from .boletines_serializers import serializar_configuracion_boletin

        config_boletin = None
        if alumno.sede_id:
            config_boletin = ConfiguracionBoletin.objects.filter(
                sede_id=alumno.sede_id,
                nivel='media_general',
            ).first()
        if config_boletin is None:
            config_boletin = ConfiguracionBoletin.objects.filter(
                sede__isnull=True,
                nivel='media_general',
            ).first()
        configuracion_boletin = serializar_configuracion_boletin(
            config_boletin,
            sede_id=alumno.sede_id,
            nivel='media_general',
        )

        return Response({
            'alumno': {
                'id':            alumno.id,
                'nombre':        alumno.nombre,
                'apellido':      alumno.apellido,
                'grado_seccion': alumno.grado_seccion,
                'cedula_escolar': alumno.cedula_escolar,
            },
            'lapso': {
                'id':              lapso.id,
                'nombre':          lapso.nombre,
                'periodo_escolar': lapso.periodo_escolar,
                'fecha_inicio':    lapso.fecha_inicio,
                'fecha_fin':       lapso.fecha_fin,
                'activo':          lapso.activo,
            },
            'materias': materias_notas,
            'promedio_general': promedio_general,
            'asistencia': {
                'total_dias':     total_dias,
                'dias_presentes': dias_presentes,
                'ausencias':      total_dias - dias_presentes,
            },
            'colegio': datos_colegio,
            'configuracion': configuracion_boletin,
        })


# ─────────────────────────────────────────────
# GENERADOR AUTOMÁTICO DE HORARIOS
# ─────────────────────────────────────────────
import random
from datetime import datetime, timedelta


def _calcular_bloques(hora_inicio_str, hora_fin_str, duracion_min, recesos):
    """
    Calcula la lista de bloques horarios disponibles en el día,
    excluyendo los bloques de receso.
    `recesos`: lista de dicts [{'hora': 'HH:MM', 'duracion_min': int}, ...]
    (soporta uno o varios recesos en el mismo día).
    Retorna: [{'inicio': 'HH:MM', 'fin': 'HH:MM'}, ...]
    """
    fmt = '%H:%M'
    inicio = datetime.strptime(hora_inicio_str, fmt)
    fin    = datetime.strptime(hora_fin_str, fmt)
    duracion = timedelta(minutes=duracion_min)

    rangos_receso = []
    for r in (recesos or []):
        r_inicio = datetime.strptime(r['hora'], fmt)
        r_fin    = r_inicio + timedelta(minutes=int(r['duracion_min']))
        rangos_receso.append((r_inicio, r_fin))

    bloques = []
    cursor  = inicio
    while cursor + duracion <= fin:
        bloque_fin = cursor + duracion
        # Omitir bloques que se solapen con cualquiera de los recesos
        receso_solapado = next(
            (rr for rr in rangos_receso if cursor < rr[1] and bloque_fin > rr[0]),
            None,
        )
        if receso_solapado is None:
            bloques.append({
                'inicio': cursor.strftime(fmt),
                'fin':    bloque_fin.strftime(fmt),
            })
            cursor += duracion
        elif cursor < receso_solapado[0]:
            # Si el cursor está antes del receso y el bloque llegaría a solaparlo,
            # saltar directo al final del receso para no generar bloques parciales.
            cursor = receso_solapado[1]
        else:
            cursor += duracion

    return bloques


def _rangos_se_solapan(inicio_a, fin_a, inicio_b, fin_b, fmt='%H:%M'):
    """True si los rangos [inicio_a, fin_a) y [inicio_b, fin_b) se solapan.
    Compara por valor de hora (vía datetime.strptime), no por igualdad de string,
    para detectar solapamientos parciales (ej. 07:00-08:00 vs 07:30-08:30)."""
    ia = datetime.strptime(inicio_a, fmt)
    fa = datetime.strptime(fin_a, fmt)
    ib = datetime.strptime(inicio_b, fmt)
    fb = datetime.strptime(fin_b, fmt)
    return ia < fb and ib < fa


def _intentar_recolocar(materia, dias, grilla, asignaciones, materia_dias, conflictos_docente,
                         aula_fija=None, conflictos_aula=None):
    """
    Backtracking limitado (no un solver completo): cuando `materia` no logra
    ubicarse, busca UNA asignación ya hecha de OTRA materia que pueda moverse
    a un bloque libre alternativo, liberando así su bloque original para
    `materia`. Se detiene en el primer movimiento válido encontrado.
    Retorna la nueva asignación para `materia` si tuvo éxito, o None.
    Muta `grilla`, `asignaciones` y `materia_dias` en caso de éxito.
    """
    def conflicto(m, dia, bloque):
        if m.docente_id:
            ocupados = conflictos_docente.get((m.docente_id, dia), [])
            if any(
                _rangos_se_solapan(bloque['inicio'], bloque['fin'], oi, of)
                for oi, of in ocupados
            ):
                return True
        if aula_fija and conflictos_aula:
            ocupados_aula = conflictos_aula.get((aula_fija, dia), [])
            if any(
                _rangos_se_solapan(bloque['inicio'], bloque['fin'], oi, of)
                for oi, of in ocupados_aula
            ):
                return True
        return False

    for idx, asignada in enumerate(asignaciones):
        otra_materia = asignada['materia']
        if otra_materia.id == materia.id:
            continue
        dia_original    = asignada['dia']
        bloque_original = asignada['bloque']

        # ¿La materia que falla puede ocupar el bloque que dejaría libre `otra_materia`?
        if conflicto(materia, dia_original, bloque_original):
            continue

        # Buscar un bloque libre alternativo, en cualquier día, para reubicar `otra_materia`
        for dia_alt in dias:
            for bloque_alt in list(grilla[dia_alt]):
                if conflicto(otra_materia, dia_alt, bloque_alt):
                    continue
                # Movimiento válido: mover `otra_materia` a (dia_alt, bloque_alt)
                # y ubicar `materia` en el bloque que queda libre.
                grilla[dia_alt].remove(bloque_alt)
                asignaciones[idx] = {'materia': otra_materia, 'dia': dia_alt, 'bloque': bloque_alt}
                materia_dias[otra_materia.id].discard(dia_original)
                materia_dias[otra_materia.id].add(dia_alt)
                materia_dias[materia.id].add(dia_original)
                return {'materia': materia, 'dia': dia_original, 'bloque': bloque_original}
    return None


def _ejecutar_algoritmo(grado_seccion, config, semilla=None):
    """
    Algoritmo de distribución de materias en la grilla horaria.
    Cada materia se asigna exactamente materia.horas_academicas veces en la semana
    (1 hora académica = 1 bloque de 45 min).
    Retorna (asignaciones, advertencias).
    asignaciones: [{'materia': <Materia>, 'dia': str, 'bloque': {'inicio': str, 'fin': str}}]

    `semilla`: si se provee, fija random.seed(semilla) para que el resultado sea
    reproducible. Si es None (default), NO se fija semilla y cada llamada usa
    aleatoriedad real, aunque los datos de entrada sean idénticos.
    """
    materias = list(Materia.objects.filter(grado_seccion=grado_seccion, activa=True))
    if not materias:
        return [], ['No hay materias activas para este grado.']

    dias = config.get('dias', ['lunes', 'martes', 'miercoles', 'jueves', 'viernes'])

    # Soporta el array `recesos` (múltiples recesos por día). Por compatibilidad
    # hacia atrás, si no viene `recesos` se arma uno solo a partir de los campos
    # singulares `recreo_hora` / `recreo_duracion_min`.
    recesos = config.get('recesos')
    if not recesos:
        recesos = [{
            'hora':         config.get('recreo_hora', '09:00'),
            'duracion_min': config.get('recreo_duracion_min', 20),
        }]

    bloques = _calcular_bloques(
        config['hora_inicio'],
        config['hora_fin'],
        config['duracion_clase_min'],
        recesos,
    )

    if not bloques:
        return [], ['No se pudieron calcular bloques horarios con la configuración dada.']

    # Índice de conflictos de docentes en otros grados:
    # {(docente_id, dia): [(hora_inicio, hora_fin), ...]} — permite detectar
    # solapamiento de rangos, no solo igualdad exacta de hora_inicio.
    horarios_otros = HorarioClase.objects.exclude(
        materia__grado_seccion=grado_seccion
    ).select_related('materia')
    conflictos_docente = {}
    conflictos_aula = {}
    for h in horarios_otros:
        if h.materia.docente_id:
            clave = (h.materia.docente_id, h.dia_semana)
            conflictos_docente.setdefault(clave, []).append(
                (h.hora_inicio.strftime('%H:%M'), h.hora_fin.strftime('%H:%M'))
            )
        aula_otro = (h.aula or '').strip()
        if aula_otro:
            clave_aula = (aula_otro, h.dia_semana)
            conflictos_aula.setdefault(clave_aula, []).append(
                (h.hora_inicio.strftime('%H:%M'), h.hora_fin.strftime('%H:%M'))
            )

    # Aula fija del grado (ConfiguracionGrado.aula_fija) — el generador la
    # asigna a todas las clases de este grado, evitando bloques donde esa
    # misma aula ya esté ocupada por OTRO grado (ver auditoría 2026-09-15, H4).
    aula_fija = (
        ConfiguracionGrado.objects.filter(grado_seccion=grado_seccion)
        .values_list('aula_fija', flat=True).first() or ''
    ).strip()

    if semilla is not None:
        random.seed(semilla)

    # Grilla: dia -> [bloques disponibles] (copia por día)
    grilla = {dia: list(bloques) for dia in dias}

    # Bloques ocupados por clases marcadas como "bloqueadas" (que el usuario
    # pidió explícitamente no mover/regenerar): {dia: [(inicio, fin), ...]}.
    # Se excluyen por solapamiento de rango, igual que los recesos, para que
    # el algoritmo nunca proponga una clase nueva encima de una bloqueada.
    bloqueos_por_dia = config.get('bloqueos_por_dia') or {}
    if bloqueos_por_dia:
        for dia in dias:
            ocupados_dia = bloqueos_por_dia.get(dia, [])
            if not ocupados_dia:
                continue
            grilla[dia] = [
                b for b in grilla[dia]
                if not any(
                    _rangos_se_solapan(b['inicio'], b['fin'], oi, of)
                    for (oi, of) in ocupados_dia
                )
            ]

    # Rastrear en qué días ya está cada materia para distribuir equitativamente
    materia_dias = {m.id: set() for m in materias}

    # Expandir cada materia según sus horas_academicas semanales
    cola = []
    for m in materias:
        cola.extend([m] * max(1, m.horas_academicas))
    random.shuffle(cola)

    asignaciones = []
    advertencias = []

    for materia in cola:
        if not any(grilla[d] for d in dias):
            break

        dias_candidatos = random.sample(dias, len(dias))
        ubicada = False

        for intentar_sin_restriccion in (False, True):
            for dia in dias_candidatos:
                if not grilla[dia]:
                    continue
                # Primer pase: evitar repetir día para la misma materia
                if not intentar_sin_restriccion and dia in materia_dias[materia.id]:
                    continue
                bloque = grilla[dia][0]
                # Verificar conflicto de docente: solapamiento de rango [inicio, fin),
                # no solo igualdad exacta de hora_inicio.
                if materia.docente_id:
                    ocupados = conflictos_docente.get((materia.docente_id, dia), [])
                    if any(
                        _rangos_se_solapan(bloque['inicio'], bloque['fin'], oi, of)
                        for oi, of in ocupados
                    ):
                        advertencias.append(
                            f"Conflicto de docente: '{materia.nombre}' el {dia} a las {bloque['inicio']} — se intentará otro bloque."
                        )
                        continue
                # Verificar conflicto de aula fija del grado contra otros grados
                # que ya tengan esa misma aula ocupada en un rango solapado.
                if aula_fija:
                    ocupados_aula = conflictos_aula.get((aula_fija, dia), [])
                    if any(
                        _rangos_se_solapan(bloque['inicio'], bloque['fin'], oi, of)
                        for oi, of in ocupados_aula
                    ):
                        advertencias.append(
                            f"Conflicto de aula: '{aula_fija}' ya está ocupada el {dia} a las "
                            f"{bloque['inicio']} por otro grado — se intentará otro bloque."
                        )
                        continue
                grilla[dia].pop(0)
                materia_dias[materia.id].add(dia)
                asignaciones.append({'materia': materia, 'dia': dia, 'bloque': bloque})
                ubicada = True
                break
            if ubicada:
                break

        if not ubicada:
            # Recolocación acotada: intenta liberar el bloque de otra materia
            # que sí tenga una alternativa disponible en otro momento.
            reubicacion = _intentar_recolocar(
                materia, dias, grilla, asignaciones, materia_dias, conflictos_docente,
                aula_fija=aula_fija, conflictos_aula=conflictos_aula,
            )
            if reubicacion:
                asignaciones.append(reubicacion)
                ubicada = True

        if not ubicada:
            advertencias.append(
                f"No se pudo ubicar todas las horas de '{materia.nombre}' "
                f"({materia.horas_academicas} h/sem) por falta de bloques o conflictos de docente."
            )

    return asignaciones, advertencias


def _armar_disponibilidad_map(docentes_ids):
    """
    {docente_user_id: [DisponibilidadDocente, ...] | None}.
    None significa "sin franjas declaradas" == disponible siempre, para no
    romper docentes que aún no configuraron su disponibilidad.
    """
    mapa = {uid: [] for uid in docentes_ids}
    franjas = DisponibilidadDocente.objects.filter(
        docente__user_id__in=docentes_ids
    ).select_related('docente')
    for f in franjas:
        mapa[f.docente.user_id].append(f)
    return {uid: (franjas_docente or None) for uid, franjas_docente in mapa.items()}


def _docente_disponible_en_bloque(disponibilidad_map, docente_id, bloque):
    """True si el docente puede dictar en `bloque` (BloqueHorario). Un
    docente sin franjas declaradas (mapa[docente_id] es None) se considera
    disponible siempre."""
    franjas = disponibilidad_map.get(docente_id)
    if not franjas:
        return True
    for f in franjas:
        if (
            f.dia_semana == bloque.dia_semana
            and f.hora_inicio <= bloque.hora_inicio
            and f.hora_fin >= bloque.hora_fin
        ):
            return True
    return False


def _ejecutar_algoritmo_paquete(paquete, semilla=None):
    """
    Distribuye las materias de TODOS los grados de `paquete` en una sola
    pasada, usando los BloqueHorario del paquete como grilla (en vez de
    bloques calculados on-the-fly como el algoritmo legado por-grado). Esto
    permite detectar y evitar choques de docente/aula ENTRE los grados del
    paquete dentro de la misma corrida.

    Respeta:
      - HorarioClase.pineado=True: no se tocan ni se cuentan como libres
        los bloques que ya ocupan.
      - DisponibilidadDocente: si el docente declaró franjas, solo se le
        asigna dentro de ellas. Sin franjas declaradas = disponible siempre.
      - Conflicto de aula (ConfiguracionGrado.aula_fija por grado), igual
        que de docente.

    Retorna (colocadas, no_colocadas, advertencias):
      colocadas: [{'materia': Materia, 'bloque': BloqueHorario, 'aula': str}]
      no_colocadas: [{'materia': Materia, 'horas_faltantes': int, 'motivo': str}]
      advertencias: [str]
    """
    grados = list(
        PaqueteHorarioGrado.objects.filter(paquete=paquete)
        .values_list('grado_seccion', flat=True)
    )
    advertencias = []
    if not grados:
        return [], [], ['El paquete no tiene grados asociados.']

    bloques_clase = list(
        BloqueHorario.objects.filter(paquete=paquete, tipo='clase').order_by('dia_semana', 'orden')
    )
    if not bloques_clase:
        return [], [], ['El paquete no tiene bloques de clase definidos.']

    if semilla is not None:
        random.seed(semilla)

    materias = list(
        Materia.objects.filter(grado_seccion__in=grados, activa=True).select_related('docente')
    )
    if not materias:
        return [], [], ['No hay materias activas en los grados del paquete.']

    pineadas = list(
        HorarioClase.objects.filter(materia__grado_seccion__in=grados, pineado=True)
        .select_related('materia')
    )
    pineadas_por_materia = defaultdict(int)
    for hc in pineadas:
        pineadas_por_materia[hc.materia_id] += 1

    aula_fija_por_grado = {
        g: (ConfiguracionGrado.objects.filter(grado_seccion=g).values_list('aula_fija', flat=True).first() or '').strip()
        for g in grados
    }

    # Ocupación por bloque: qué docentes/aulas/grados ya están tomados ahí.
    ocupacion = {b.id: {'docentes': set(), 'aulas': set(), 'grados': set()} for b in bloques_clase}
    for hc in pineadas:
        if hc.bloque_id and hc.bloque_id in ocupacion:
            if hc.materia.docente_id:
                ocupacion[hc.bloque_id]['docentes'].add(hc.materia.docente_id)
            aula = (hc.aula or '').strip()
            if aula:
                ocupacion[hc.bloque_id]['aulas'].add(aula)
            ocupacion[hc.bloque_id]['grados'].add(hc.materia.grado_seccion)

    docentes_ids = {m.docente_id for m in materias if m.docente_id}
    disponibilidad_map = _armar_disponibilidad_map(docentes_ids)

    # Las clases de otros paquetes del mismo período también ocupan al
    # docente. Sin este índice el generador podía crear, por ejemplo, una
    # clase de Primaria y otra de Secundaria a la misma hora y dejar que la
    # validación manual descubriera el choque después.
    ocupacion_docente = defaultdict(list)
    horarios_otros_paquetes = HorarioClase.objects.filter(
        bloque__paquete__periodo_escolar=paquete.periodo_escolar,
        materia__docente_id__in=docentes_ids,
    ).exclude(bloque__paquete=paquete).select_related('materia')
    for horario in horarios_otros_paquetes:
        ocupacion_docente[(horario.materia.docente_id, horario.dia_semana)].append((
            horario.hora_inicio.strftime('%H:%M'), horario.hora_fin.strftime('%H:%M'),
        ))
    for horario in pineadas:
        if horario.materia.docente_id:
            ocupacion_docente[(horario.materia.docente_id, horario.dia_semana)].append((
                horario.hora_inicio.strftime('%H:%M'), horario.hora_fin.strftime('%H:%M'),
            ))

    # Cola de "unidades de bloque" a colocar: una por cada hora académica
    # pendiente (ya descontando lo que quedó pineado).
    cola = []
    for m in materias:
        faltan = max(0, m.horas_academicas - pineadas_por_materia.get(m.id, 0))
        cola.extend([m] * faltan)
    random.shuffle(cola)
    # Primero se ubican las materias más difíciles: docentes con franjas de
    # disponibilidad y cargas altas. El orden aleatorio previo mantiene una
    # distribución equilibrada cuando tienen la misma prioridad.
    cola.sort(key=lambda materia: (
        0 if materia.docente_id and disponibilidad_map.get(materia.docente_id) else 1,
        -materia.horas_academicas,
    ))

    materia_dias = {m.id: set() for m in materias}
    colocadas = []
    no_colocadas_map = {}

    bloques_por_grado = {g: list(bloques_clase) for g in grados}

    for materia in cola:
        grado = materia.grado_seccion
        aula_grado = aula_fija_por_grado.get(grado, '')
        candidatos = [b for b in bloques_por_grado[grado] if grado not in ocupacion[b.id]['grados']]
        random.shuffle(candidatos)

        ubicada = False
        for evitar_repetir_dia in (True, False):
            for bloque in candidatos:
                if grado in ocupacion[bloque.id]['grados']:
                    continue
                if evitar_repetir_dia and bloque.dia_semana in materia_dias[materia.id]:
                    continue
                if materia.docente_id and materia.docente_id in ocupacion[bloque.id]['docentes']:
                    continue
                if materia.docente_id and any(
                    _rangos_se_solapan(
                        bloque.hora_inicio.strftime('%H:%M'), bloque.hora_fin.strftime('%H:%M'),
                        inicio, fin,
                    )
                    for inicio, fin in ocupacion_docente.get((materia.docente_id, bloque.dia_semana), [])
                ):
                    continue
                if materia.docente_id and not _docente_disponible_en_bloque(
                    disponibilidad_map, materia.docente_id, bloque
                ):
                    continue
                if aula_grado and aula_grado in ocupacion[bloque.id]['aulas']:
                    continue

                ocupacion[bloque.id]['grados'].add(grado)
                if materia.docente_id:
                    ocupacion[bloque.id]['docentes'].add(materia.docente_id)
                    ocupacion_docente[(materia.docente_id, bloque.dia_semana)].append((
                        bloque.hora_inicio.strftime('%H:%M'), bloque.hora_fin.strftime('%H:%M'),
                    ))
                if aula_grado:
                    ocupacion[bloque.id]['aulas'].add(aula_grado)
                materia_dias[materia.id].add(bloque.dia_semana)
                colocadas.append({'materia': materia, 'bloque': bloque, 'aula': aula_grado})
                ubicada = True
                break
            if ubicada:
                break

        if not ubicada:
            entrada = no_colocadas_map.setdefault(materia.id, {
                'materia': materia, 'horas_faltantes': 0, 'motivo': None,
            })
            entrada['horas_faltantes'] += 1
            if entrada['motivo'] is None:
                if materia.docente_id and disponibilidad_map.get(materia.docente_id):
                    entrada['motivo'] = 'Sin bloques compatibles con la disponibilidad declarada del docente.'
                else:
                    entrada['motivo'] = 'Sin bloques libres por conflicto de docente/aula en el paquete.'

    return colocadas, list(no_colocadas_map.values()), advertencias


# ─────────────────────────────────────────────
# PAQUETES DE HORARIO (rediseño 2026-09)
# ─────────────────────────────────────────────
class PaquetesHorarioView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        if not IsSecretariaOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        qs = filtrar_sedes_academicas(
            request.user,
            PaqueteHorario.objects.select_related('sede', 'creado_por').prefetch_related('grados'),
            'sede',
        )
        sede = request.query_params.get('sede')
        periodo = request.query_params.get('periodo_escolar')
        periodo_id = request.query_params.get('periodo_id')
        estado = request.query_params.get('estado')
        if sede:
            qs = qs.filter(sede_id=sede)
        if periodo:
            qs = qs.filter(periodo_escolar=periodo)
        if periodo_id:
            periodo_obj = PeriodoEscolar.objects.filter(pk=periodo_id).first()
            if not periodo_obj or not sede_permitida(request.user, periodo_obj.sede_id):
                return Response({'error': 'Período no encontrado o no autorizado.'}, status=404)
            qs = qs.filter(periodo_id=periodo_id)
        if estado:
            qs = qs.filter(estado=estado)
        return Response(PaqueteHorarioSerializer(qs, many=True).data)

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'No tienes permisos para crear paquetes de horario.'}, status=status.HTTP_403_FORBIDDEN)
        _, _, error = _contexto_normalizado_autorizado(request.user, request.data)
        if error:
            return error
        serializer = PaqueteHorarioSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(creado_por=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class PaqueteHorarioDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def _get(self, request, pk):
        try:
            return filtrar_sedes_academicas(
                request.user,
                PaqueteHorario.objects.select_related('sede', 'creado_por'),
                'sede',
            ).get(pk=pk)
        except PaqueteHorario.DoesNotExist:
            return None

    def get(self, request, pk):
        if not IsSecretariaOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        paquete = self._get(request, pk)
        if not paquete:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(PaqueteHorarioSerializer(paquete).data)

    def put(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        paquete = self._get(request, pk)
        if not paquete:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        _, _, error = _contexto_normalizado_autorizado(request.user, request.data, paquete)
        if error:
            return error
        serializer = PaqueteHorarioSerializer(paquete, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        paquete = self._get(request, pk)
        if not paquete:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        paquete.delete()
        return Response({'mensaje': 'Paquete eliminado correctamente.'})


class PaqueteHorarioPublicarView(APIView):
    permission_classes = [IsAcademicoRead]

    def post(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            paquete = filtrar_sedes_academicas(
                request.user, PaqueteHorario.objects, 'sede'
            ).get(pk=pk)
        except PaqueteHorario.DoesNotExist:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not paquete.grados.exists():
            return Response({'error': 'El paquete debe tener al menos un grado para publicarse.'}, status=status.HTTP_400_BAD_REQUEST)
        if not paquete.bloques.exists():
            return Response({'error': 'El paquete debe tener al menos un bloque para publicarse.'}, status=status.HTTP_400_BAD_REQUEST)

        paquete.estado = 'publicado'
        paquete.save(update_fields=['estado', 'actualizado_en'])
        return Response(PaqueteHorarioSerializer(paquete).data)


class PaqueteHorarioGradosView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request, pk):
        if not IsSecretariaOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            paquete = filtrar_sedes_academicas(request.user, PaqueteHorario.objects, 'sede').get(pk=pk)
        except PaqueteHorario.DoesNotExist:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(PaqueteHorarioGradoSerializer(paquete.grados.all(), many=True).data)

    def post(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            paquete = filtrar_sedes_academicas(request.user, PaqueteHorario.objects, 'sede').get(pk=pk)
        except PaqueteHorario.DoesNotExist:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        seccion_id = request.data.get('seccion_id') or request.data.get('grado_id')
        seccion = None
        if seccion_id:
            seccion = GradoSeccion.objects.select_related('periodo').filter(pk=seccion_id).first()
            if not seccion or not sede_permitida(request.user, seccion.periodo.sede_id):
                return Response({'error': 'Sección no encontrada o no autorizada.'}, status=404)
            if paquete.periodo_id and seccion.periodo_id != paquete.periodo_id:
                return Response({'error': 'La sección pertenece a otro período.'}, status=400)
        grado_seccion = (request.data.get('grado_seccion') or (seccion.nombre if seccion else '')).strip()
        if not grado_seccion:
            return Response({'error': 'El campo grado_seccion es requerido.'}, status=status.HTTP_400_BAD_REQUEST)

        # Regla: un grado_seccion no puede estar en dos PaqueteHorario con el
        # mismo periodo_escolar Y sede a la vez, sin importar el estado del
        # otro paquete (ver decisión #2 del rediseño). Se filtra por sede
        # porque el mismo nombre de grado puede repetirse en sedes distintas.
        conflicto = PaqueteHorarioGrado.objects.filter(
            grado_seccion=grado_seccion,
            paquete__periodo_escolar=paquete.periodo_escolar,
            paquete__sede=paquete.sede,
        ).exclude(paquete=paquete).select_related('paquete').first()
        if conflicto:
            return Response(
                {
                    'error': (
                        f"El grado '{grado_seccion}' ya está asignado al paquete "
                        f"'{conflicto.paquete.nombre}' para el periodo {paquete.periodo_escolar}. "
                        "Un grado no puede tener dos paquetes de horario vigentes en el mismo periodo."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if PaqueteHorarioGrado.objects.filter(paquete=paquete, grado_seccion=grado_seccion).exists():
            return Response({'error': 'Ese grado ya está en este paquete.'}, status=status.HTTP_400_BAD_REQUEST)

        pg = PaqueteHorarioGrado.objects.create(
            paquete=paquete, grado_seccion=grado_seccion, grado=seccion
        )
        return Response(PaqueteHorarioGradoSerializer(pg).data, status=status.HTTP_201_CREATED)


class PaqueteHorarioGradoDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def delete(self, request, pk, grado_pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            pg = filtrar_sedes_academicas(
                request.user, PaqueteHorarioGrado.objects, 'paquete__sede'
            ).get(pk=grado_pk, paquete_id=pk)
        except PaqueteHorarioGrado.DoesNotExist:
            return Response({'error': 'Grado no encontrado en este paquete.'}, status=status.HTTP_404_NOT_FOUND)
        pg.delete()
        return Response({'mensaje': 'Grado removido del paquete.'})


class PaqueteHorarioBloquesView(APIView):
    """
    GET: lista los bloques del paquete.
    POST: agrega un bloque nuevo al final del día indicado. Recibe
    {dia_semana, duracion_min, tipo}. hora_inicio se calcula automáticamente
    como el hora_fin del último bloque de ese día (o '07:00' si es el primero).
    """
    permission_classes = [IsAcademicoRead]
    HORA_INICIO_JORNADA_DEFAULT = '07:00'

    def get(self, request, pk):
        if not IsSecretariaOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            paquete = filtrar_sedes_academicas(request.user, PaqueteHorario.objects, 'sede').get(pk=pk)
        except PaqueteHorario.DoesNotExist:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(BloqueHorarioSerializer(paquete.bloques.all(), many=True).data)

    def post(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            paquete = filtrar_sedes_academicas(request.user, PaqueteHorario.objects, 'sede').get(pk=pk)
        except PaqueteHorario.DoesNotExist:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        dia_semana = request.data.get('dia_semana')
        if dia_semana not in dict(HorarioClase.DIAS):
            return Response({'error': 'dia_semana inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            duracion_min = int(request.data.get('duracion_min', 45))
        except (TypeError, ValueError):
            return Response({'error': 'duracion_min debe ser un entero.'}, status=status.HTTP_400_BAD_REQUEST)
        if duracion_min <= 0:
            return Response({'error': 'duracion_min debe ser mayor a 0.'}, status=status.HTTP_400_BAD_REQUEST)
        tipo = request.data.get('tipo', 'clase')
        if tipo not in dict(BloqueHorario.TIPO_CHOICES):
            return Response({'error': 'tipo inválido.'}, status=status.HTTP_400_BAD_REQUEST)

        fmt = '%H:%M'
        try:
            with transaction.atomic():
                # select_for_update evita que dos POST concurrentes calculen
                # el mismo `orden` y choquen contra el unique_together.
                ultimo = (
                    paquete.bloques.select_for_update()
                    .filter(dia_semana=dia_semana).order_by('orden').last()
                )
                if ultimo:
                    hora_inicio = ultimo.hora_fin
                    orden = ultimo.orden + 1
                else:
                    hora_inicio = datetime.strptime(self.HORA_INICIO_JORNADA_DEFAULT, fmt).time()
                    orden = 1
                hora_fin = (datetime.combine(date.today(), hora_inicio) + timedelta(minutes=duracion_min)).time()

                bloque = BloqueHorario(
                    paquete=paquete, dia_semana=dia_semana, orden=orden,
                    hora_inicio=hora_inicio, hora_fin=hora_fin, tipo=tipo,
                )
                bloque.full_clean()
                bloque.save()
        except DjangoValidationError as e:
            return Response({'error': '; '.join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BloqueHorarioSerializer(bloque).data, status=status.HTTP_201_CREATED)


class PaqueteHorarioBloqueDetailView(APIView):
    """
    PUT: edita duración/tipo de un bloque. Al cambiar la duración, recalcula
    hora_fin y desplaza en cascada los bloques siguientes del mismo día.
    DELETE: elimina el bloque (no reordena ni desplaza los demás).
    """
    permission_classes = [IsAcademicoRead]

    def _get_bloque(self, request, pk, bloque_pk):
        try:
            return filtrar_sedes_academicas(
                request.user, BloqueHorario.objects, 'paquete__sede'
            ).get(pk=bloque_pk, paquete_id=pk)
        except BloqueHorario.DoesNotExist:
            return None

    def put(self, request, pk, bloque_pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        bloque = self._get_bloque(request, pk, bloque_pk)
        if not bloque:
            return Response({'error': 'Bloque no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        tipo = request.data.get('tipo')
        if tipo is not None:
            if tipo not in dict(BloqueHorario.TIPO_CHOICES):
                return Response({'error': 'tipo inválido.'}, status=status.HTTP_400_BAD_REQUEST)
            if tipo != 'clase' and bloque.tipo == 'clase' and bloque.clases.exists():
                return Response(
                    {'error': 'No se puede convertir un bloque con clases en receso o inicio. Mueve o elimina sus clases primero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            bloque.tipo = tipo

        duracion_min = request.data.get('duracion_min')
        try:
            with transaction.atomic():
                if duracion_min is not None:
                    try:
                        duracion_min = int(duracion_min)
                    except (TypeError, ValueError):
                        return Response({'error': 'duracion_min debe ser un entero.'}, status=status.HTTP_400_BAD_REQUEST)
                    if duracion_min <= 0:
                        return Response({'error': 'duracion_min debe ser mayor a 0.'}, status=status.HTTP_400_BAD_REQUEST)

                    nueva_hora_fin = (
                        datetime.combine(date.today(), bloque.hora_inicio) + timedelta(minutes=duracion_min)
                    ).time()
                    desplazamiento = (
                        datetime.combine(date.today(), nueva_hora_fin)
                        - datetime.combine(date.today(), bloque.hora_fin)
                    )
                    bloque.hora_fin = nueva_hora_fin
                    bloque.save()

                    if desplazamiento != timedelta(0):
                        siguientes = BloqueHorario.objects.filter(
                            paquete_id=pk, dia_semana=bloque.dia_semana, orden__gt=bloque.orden,
                        ).order_by('orden')
                        for sig in siguientes:
                            sig.hora_inicio = (datetime.combine(date.today(), sig.hora_inicio) + desplazamiento).time()
                            sig.hora_fin = (datetime.combine(date.today(), sig.hora_fin) + desplazamiento).time()
                            sig.save()
                    # HorarioClase duplica las horas del bloque para poder
                    # detectar solapamientos. Sin esta sincronización, al
                    # editar una duración el dato visible y el dato validado
                    # podían divergir.
                    for bloque_actualizado in BloqueHorario.objects.filter(
                        paquete_id=pk, dia_semana=bloque.dia_semana, orden__gte=bloque.orden,
                    ):
                        bloque_actualizado.clases.update(
                            dia_semana=bloque_actualizado.dia_semana,
                            hora_inicio=bloque_actualizado.hora_inicio,
                            hora_fin=bloque_actualizado.hora_fin,
                        )
                else:
                    bloque.save()
        except DjangoValidationError as e:
            return Response({'error': '; '.join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(BloqueHorarioSerializer(bloque).data)

    def delete(self, request, pk, bloque_pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        bloque = self._get_bloque(request, pk, bloque_pk)
        if not bloque:
            return Response({'error': 'Bloque no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        if bloque.clases.exists():
            return Response(
                {'error': 'No se puede eliminar un bloque con clases asignadas. Mueve o elimina sus clases primero.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        bloque.delete()
        return Response({'mensaje': 'Bloque eliminado correctamente.'})


# ─────────────────────────────────────────────
# DISPONIBILIDAD DEL DOCENTE (rediseño 2026-09)
# ─────────────────────────────────────────────
class DocenteDisponibilidadView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request, pk):
        if not IsSecretariaOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            docente = filtrar_sedes_academicas(request.user, Docente.objects, 'sede').get(pk=pk)
        except Docente.DoesNotExist:
            return Response({'error': 'Docente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(DisponibilidadDocenteSerializer(docente.disponibilidades.all(), many=True).data)

    def post(self, request, pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            docente = filtrar_sedes_academicas(request.user, Docente.objects, 'sede').get(pk=pk)
        except Docente.DoesNotExist:
            return Response({'error': 'Docente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        datos = request.data.copy()
        datos['docente'] = docente.id
        serializer = DisponibilidadDocenteSerializer(data=datos)
        if serializer.is_valid():
            try:
                serializer.save(docente=docente)
            except DjangoValidationError as e:
                return Response({'error': '; '.join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class DocenteDisponibilidadDetailView(APIView):
    permission_classes = [IsAcademicoRead]

    def delete(self, request, pk, disp_pk):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        try:
            disponibilidad = filtrar_sedes_academicas(
                request.user, DisponibilidadDocente.objects, 'docente__sede'
            ).get(pk=disp_pk, docente_id=pk)
        except DisponibilidadDocente.DoesNotExist:
            return Response({'error': 'Franja no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        disponibilidad.delete()
        return Response({'mensaje': 'Franja de disponibilidad eliminada.'})


class GenerarHorarioView(APIView):
    """
    POST /api/academico/horarios/generar/
    Genera automáticamente el horario de TODOS los grados de un
    PaqueteHorario en una sola pasada (así se detectan choques de
    docente/aula entre esos grados dentro de la misma corrida).
    Roles permitidos: director, sistemas, administrador.

    Body: {paquete_id, semilla? }
    Respuesta: {colocadas, no_colocadas, advertencias, snapshot_id}
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminOrAbove]

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'No tienes permisos para generar horarios.'},
                status=status.HTTP_403_FORBIDDEN
            )

        paquete_id = request.data.get('paquete_id')
        if not paquete_id:
            return Response({'error': 'El campo paquete_id es requerido.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            paquete = filtrar_sedes_academicas(
                request.user, PaqueteHorario.objects, 'sede'
            ).get(pk=paquete_id)
        except PaqueteHorario.DoesNotExist:
            return Response({'error': 'Paquete no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        semilla = request.data.get('semilla', None)
        if semilla is not None:
            semilla = int(semilla)

        reemplazar_existente = bool(request.data.get('reemplazar_existente', False))

        grados = list(paquete.grados.values_list('grado_seccion', flat=True))
        if not grados:
            return Response({'error': 'El paquete no tiene grados asociados.'}, status=status.HTTP_400_BAD_REQUEST)

        colocadas, no_colocadas, advertencias = _ejecutar_algoritmo_paquete(paquete, semilla=semilla)

        if not colocadas and not no_colocadas:
            return Response(
                {'error': 'No se pudo generar el horario.', 'advertencias': advertencias},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # ── Persistir: borrar clases no pineadas de estos grados, crear las
        # nuevas, y guardar un snapshot para poder deshacer la corrida ──────
        # El chequeo de "ya existe algo que se perdería" y el borrado viven en
        # la MISMA transacción, con select_for_update, para que dos POST
        # concurrentes (doble clic en "Generar") no pasen ambos el chequeo
        # antes de que ninguno haya confirmado — evita horarios duplicados.
        horarios_eliminados_snapshot = []
        creados = []
        with transaction.atomic():
            a_borrar = HorarioClase.objects.select_for_update().filter(
                materia__grado_seccion__in=grados, pineado=False,
            ).select_related('materia')
            if a_borrar.exists() and not reemplazar_existente:
                return Response(
                    {'error': 'Ya existen clases cargadas para uno o más grados de este paquete. Marca "Reemplazar horario existente" para regenerarlo.'},
                    status=status.HTTP_409_CONFLICT,
                )
            for hc in a_borrar:
                horarios_eliminados_snapshot.append({
                    'materia_id': hc.materia_id,
                    'dia_semana': hc.dia_semana,
                    'hora_inicio': hc.hora_inicio.strftime('%H:%M'),
                    'hora_fin': hc.hora_fin.strftime('%H:%M'),
                    'aula': hc.aula,
                    'bloque_id': hc.bloque_id,
                    'pineado': hc.pineado,
                })
            a_borrar.delete()

            for item in colocadas:
                materia = item['materia']
                bloque = item['bloque']
                try:
                    with transaction.atomic():
                        hc = HorarioClase.objects.create(
                            materia=materia,
                            dia_semana=bloque.dia_semana,
                            hora_inicio=bloque.hora_inicio,
                            hora_fin=bloque.hora_fin,
                            aula=item['aula'],
                            bloque=bloque,
                        )
                    creados.append(hc)
                except Exception as e:
                    advertencias.append(f"Error al guardar clase de '{materia.nombre}': {str(e)}")

            snapshot = GeneracionHorarioSnapshot.objects.create(
                paquete=paquete,
                horarios_creados_ids=[hc.id for hc in creados],
                horarios_eliminados=horarios_eliminados_snapshot,
                creado_por=request.user,
            )

        no_colocadas_data = [
            {
                'materia': item['materia'].nombre,
                'materia_id': item['materia'].id,
                'grado': item['materia'].grado_seccion,
                'horas_faltantes': item['horas_faltantes'],
                'motivo': item['motivo'],
            }
            for item in no_colocadas
        ]

        return Response({
            'generado': True,
            'clases_creadas': len(creados),
            'colocadas': HorarioClaseSerializer(creados, many=True).data,
            'no_colocadas': no_colocadas_data,
            'advertencias': list(dict.fromkeys(advertencias)),
            'snapshot_id': snapshot.id,
        }, status=status.HTTP_201_CREATED)


class DeshacerGeneracionHorarioView(APIView):
    """
    POST /api/academico/horarios/generar/deshacer/
    Body: {paquete_id}
    Revierte la última generación (no deshecha aún) de ese paquete: elimina
    los HorarioClase creados en esa corrida y recrea los que había borrado.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminOrAbove]

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response({'error': 'No tienes permisos para deshacer una generación de horario.'}, status=status.HTTP_403_FORBIDDEN)

        paquete_id = request.data.get('paquete_id')
        if not paquete_id:
            return Response({'error': 'El campo paquete_id es requerido.'}, status=status.HTTP_400_BAD_REQUEST)

        snapshot = (
            GeneracionHorarioSnapshot.objects
            .filter(paquete_id=paquete_id, deshecho=False)
            .order_by('-creado_en')
            .first()
        )
        if not snapshot:
            return Response({'error': 'No hay ninguna generación pendiente de deshacer para ese paquete.'}, status=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            HorarioClase.objects.filter(id__in=snapshot.horarios_creados_ids).delete()

            restaurados = []
            for datos in snapshot.horarios_eliminados:
                try:
                    materia = Materia.objects.get(pk=datos['materia_id'])
                except Materia.DoesNotExist:
                    continue
                hc = HorarioClase.objects.create(
                    materia=materia,
                    dia_semana=datos['dia_semana'],
                    hora_inicio=datos['hora_inicio'],
                    hora_fin=datos['hora_fin'],
                    aula=datos.get('aula', ''),
                    bloque_id=datos.get('bloque_id'),
                    pineado=datos.get('pineado', False),
                )
                restaurados.append(hc)

            snapshot.deshecho = True
            snapshot.save(update_fields=['deshecho'])

        return Response({
            'mensaje': 'Generación de horario deshecha correctamente.',
            'horarios_eliminados_de_la_corrida': len(snapshot.horarios_creados_ids),
            'horarios_restaurados': len(restaurados),
        })


# ─────────────────────────────────────────────
# HISTORIAL DE AUDITORÍA DE NOTAS
# ─────────────────────────────────────────────
class HistorialNotaView(APIView):
    """
    GET /api/academico/notas/<nota_id>/historial/
    Retorna el historial completo de cambios de una nota específica.
    Solo accesible para director y sistemas.
    """
    permission_classes = [IsAcademicoRead]

    def get(self, request, nota_id):
        # Solo director y sistemas pueden consultar el historial de auditoría
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not request.user.is_superuser and rol not in ('director', 'sistemas'):
            return Response({'error': 'Sin permiso. Se requiere rol director o sistemas.'}, status=403)

        try:
            nota = filtrar_sedes_academicas(
                request.user, Nota.objects, 'materia__sede'
            ).get(id=nota_id)
        except Nota.DoesNotExist:
            return Response({'error': 'Nota no encontrada.'}, status=404)

        historial = nota.history.all().order_by('-history_date').values(
            'history_id',
            'history_date',
            'history_type',
            'history_user_id',
            'evaluacion_1',
            'evaluacion_2',
            'evaluacion_3',
            'evaluacion_4',
            'definitiva',
            'observaciones',
        )
        return Response(list(historial))


# ─────────────────────────────────────────────
# LAPSO — DETALLE (GET / PUT / DELETE)
# ─────────────────────────────────────────────
class LapsoDetailView(APIView):
    """GET, PUT, DELETE para un lapso específico."""
    permission_classes = [IsAcademicoRead]

    def _verificar_rol(self, request):
        if request.user.is_superuser:
            return True
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        return rol in ROLES_LAPSOS_GESTION

    def get(self, request, pk):
        lapso = filtrar_sedes_academicas(
            request.user, Lapso.objects.select_related('periodo'), 'periodo__sede'
        ).filter(pk=pk).first()
        if not lapso:
            return Response({'error': 'Lapso no encontrado.'}, status=404)
        return Response(LapsoSerializer(lapso).data)

    def put(self, request, pk):
        if not self._verificar_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        lapso = filtrar_sedes_academicas(
            request.user, Lapso.objects.select_related('periodo'), 'periodo__sede'
        ).filter(pk=pk).first()
        if not lapso:
            return Response({'error': 'Lapso no encontrado.'}, status=404)
        if 'activo' in request.data and bool(request.data['activo']) != lapso.activo:
            return Response(
                {'error': 'Use los endpoints explícitos de cierre o reapertura para cambiar el estado del lapso.'},
                status=status.HTTP_409_CONFLICT,
            )
        _, _, error = _contexto_normalizado_autorizado(request.user, request.data, lapso)
        if error:
            return error
        serializer = LapsoSerializer(lapso, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)

    def delete(self, request, pk):
        return Response(
            {'error': 'El cierre requiere checklist. Use POST /lapsos/<id>/cerrar/.'},
            status=status.HTTP_409_CONFLICT,
        )


def _validar_privilegio_y_alcance_cierre(request, lapso=None):
    if not (request.user.is_superuser or _get_rol(request) in ROLES_LAPSOS_GESTION):
        return Response({'error': 'No tienes permisos para gestionar el cierre de un lapso.'}, status=403)
    permitidas = sedes_academicas_ids(request.user)
    if permitidas is None:
        return None
    if lapso is None:
        return None
    materias = Materia.objects.filter(activa=True)
    if lapso.periodo_id:
        materias = materias.filter(periodo_id=lapso.periodo_id)
    requeridas = set(materias.exclude(sede_id__isnull=True).values_list('sede_id', flat=True))
    sin_sede = materias.filter(sede_id__isnull=True).exists()
    faltantes = sorted(requeridas - set(permitidas))
    if faltantes or sin_sede:
        return Response({
            'error': 'El lapso es global y la cuenta no cubre todas las sedes académicas implicadas.',
            'codigo': 'LAPSO_ALCANCE_SEDES_INCOMPLETO',
            'impacto': {'sedes_faltantes': faltantes, 'materias_sin_sede': sin_sede},
        }, status=status.HTTP_403_FORBIDDEN)
    return None


class ChecklistCierreLapsoView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request, pk):
        error = _validar_privilegio_y_alcance_cierre(request)
        if error:
            return error
        try:
            lapso = Lapso.objects.get(pk=pk)
        except Lapso.DoesNotExist:
            return Response({'error': 'Lapso no encontrado.'}, status=404)
        error = _validar_privilegio_y_alcance_cierre(request, lapso)
        if error:
            return error
        return Response(construir_checklist_cierre(lapso))


class CerrarLapsoView(APIView):
    permission_classes = [IsAcademicoRead]

    @staticmethod
    def _autorizado(request):
        return request.user.is_superuser or _get_rol(request) in ROLES_LAPSOS_GESTION

    def post(self, request, pk):
        error = _validar_privilegio_y_alcance_cierre(request)
        if error:
            return error
        with transaction.atomic():
            try:
                lapso = Lapso.objects.select_for_update().get(pk=pk)
            except Lapso.DoesNotExist:
                return Response({'error': 'Lapso no encontrado.'}, status=404)
            error = _validar_privilegio_y_alcance_cierre(request, lapso)
            if error:
                return error
            if not lapso.activo:
                return Response({'error': 'El lapso ya está cerrado.', 'codigo': 'LAPSO_YA_CERRADO'}, status=409)
            checklist = construir_checklist_cierre(lapso)
            override = bool(request.data.get('override', False))
            justificacion = str(request.data.get('justificacion') or '').strip()
            if not checklist['puede_cerrar'] and not override:
                return Response(
                    {'error': 'El lapso está incompleto.', 'codigo': 'LAPSO_INCOMPLETO', 'impacto': checklist},
                    status=status.HTTP_409_CONFLICT,
                )
            if override and not justificacion:
                return Response({'error': 'La justificación es obligatoria para el override.'}, status=400)
            lapso.activo = False
            lapso.save(update_fields=['activo'])
            version = (CierreLapso.objects.filter(lapso=lapso).aggregate(m=Max('version'))['m'] or 0) + 1
            cierre = CierreLapso.objects.create(
                lapso=lapso, version=version, checklist=checklist,
                snapshot=construir_snapshot_cierre(lapso), override=override,
                justificacion=justificacion or str(request.data.get('motivo') or '').strip(),
                cerrado_por=request.user,
            )
        return Response({
            'mensaje': f'Lapso "{lapso.nombre}" cerrado correctamente.',
            'cierre': {
                'id': cierre.id, 'version': cierre.version, 'cerrado_en': cierre.cerrado_en,
                'override': cierre.override, 'checklist': cierre.checklist, 'snapshot': cierre.snapshot,
            },
        })


class ReabrirLapsoView(CerrarLapsoView):
    def post(self, request, pk):
        error = _validar_privilegio_y_alcance_cierre(request)
        if error:
            return error
        motivo = str(request.data.get('motivo') or '').strip()
        if not motivo:
            return Response({'error': 'El motivo de reapertura es obligatorio.'}, status=400)
        with transaction.atomic():
            try:
                lapso = Lapso.objects.select_for_update().get(pk=pk)
            except Lapso.DoesNotExist:
                return Response({'error': 'Lapso no encontrado.'}, status=404)
            error = _validar_privilegio_y_alcance_cierre(request, lapso)
            if error:
                return error
            if lapso.activo:
                return Response({'error': 'El lapso ya está abierto.', 'codigo': 'LAPSO_YA_ABIERTO'}, status=409)
            cierre = CierreLapso.objects.select_for_update().filter(
                lapso=lapso, reabierto_en__isnull=True,
            ).order_by('-version').first()
            if cierre is None:
                return Response({'error': 'No existe un cierre auditable para reabrir.'}, status=409)
            ahora = timezone.now()
            cierre.reabierto_por = request.user
            cierre.reabierto_en = ahora
            cierre.motivo_reapertura = motivo
            cierre.save(update_fields=['reabierto_por', 'reabierto_en', 'motivo_reapertura'])
            lapso.activo = True
            lapso.save(update_fields=['activo'])
        return Response({
            'mensaje': f'Lapso "{lapso.nombre}" reabierto correctamente.',
            'reapertura': {'id': cierre.id, 'motivo': motivo, 'reabierto_en': ahora},
        })


class UltimoCierreLapsoView(APIView):
    permission_classes = [IsAcademicoRead]

    def get(self, request, pk):
        error = _validar_privilegio_y_alcance_cierre(request)
        if error:
            return error
        lapso = Lapso.objects.filter(pk=pk).first()
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=404)
        error = _validar_privilegio_y_alcance_cierre(request, lapso)
        if error:
            return error
        cierre = CierreLapso.objects.filter(lapso=lapso).order_by('-version').first()
        if cierre is None:
            return Response({'error': 'El lapso no tiene cierres auditables.'}, status=404)
        return Response({
            'id': cierre.id, 'lapso_id': cierre.lapso_id, 'version': cierre.version,
            'cerrado_en': cierre.cerrado_en, 'cerrado_por_id': cierre.cerrado_por_id,
            'override': cierre.override, 'justificacion': cierre.justificacion,
            'checklist': cierre.checklist, 'snapshot': cierre.snapshot,
            'reabierto_en': cierre.reabierto_en, 'reabierto_por_id': cierre.reabierto_por_id,
            'motivo_reapertura': cierre.motivo_reapertura,
        })


# ─────────────────────────────────────────────
# INCIDENTES DISCIPLINARIOS
# ─────────────────────────────────────────────
class IncidentesListCreateView(APIView):
    """
    GET: lista incidentes. Secretaria+ ve todos (con filtros); docente ve solo
    los de las secciones donde tiene una materia activa asignada.
    POST: crea un incidente (multipart si incluye adjunto).
    """
    permission_classes = [IsAcademicoRead]

    def _grado_seccion_objetivo(self, request):
        return request.data.get('grado_seccion') or request.query_params.get('grado_seccion')

    def get(self, request):
        rol = _get_rol(request)
        qs = filtrar_sedes_academicas(
            request.user,
            IncidenteDisciplinario.objects.select_related('alumno', 'registrado_por'),
            'alumno__sede',
        )

        if not (request.user.is_superuser or IsSecretariaOrAbove().has_permission(request, self)):
            if rol != 'docente':
                return Response({'error': 'No tienes permisos para ver incidentes.'}, status=status.HTTP_403_FORBIDDEN)
            secciones = Materia.objects.filter(
                docente=request.user, activa=True
            ).values_list('grado_seccion', flat=True)
            qs = qs.filter(alumno__grado_seccion__in=list(secciones))

        filterset = IncidenteFilter(request.query_params, queryset=qs)
        if filterset.is_valid():
            qs = filterset.qs

        return _response_lista_con_timestamp(IncidenteDisciplinarioSerializer(qs, many=True).data)

    def post(self, request):
        """Roles permitidos: docente (solo alumnos de su sección), secretaria+."""
        alumno_id = request.data.get('alumno_id')
        try:
            # Aplica sede antes del lookup; la sección se comprueba aparte
            # para responder 403 cuando el alumno existe pero no está asignado.
            alumno = filtrar_sedes_academicas(
                request.user, Alumno.objects, 'sede'
            ).get(pk=alumno_id)
        except (Alumno.DoesNotExist, TypeError, ValueError):
            return Response({'error': 'Alumno no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or not _docente_tiene_seccion(
                request.user, alumno.grado_seccion, alumno.sede_id
            ):
                return Response(
                    {'error': 'No tienes permisos para registrar incidentes de este alumno.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        serializer = IncidenteDisciplinarioSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(registrado_por=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class IncidenteDetailView(APIView):
    """GET de un incidente puntual. Mismo scoping que la lista."""
    permission_classes = [IsAcademicoRead]

    def get(self, request, pk):
        try:
            incidente = filtrar_sedes_academicas(
                request.user,
                IncidenteDisciplinario.objects.select_related('alumno', 'registrado_por'),
                'alumno__sede',
            ).get(pk=pk)
        except IncidenteDisciplinario.DoesNotExist:
            return Response({'error': 'Incidente no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or not _docente_tiene_seccion(request.user, incidente.alumno.grado_seccion):
                return Response({'error': 'No tienes permisos para ver este incidente.'}, status=status.HTTP_403_FORBIDDEN)

        return Response(IncidenteDisciplinarioSerializer(incidente).data)


def _meta_docente_dashboard(request, universo, fuentes, periodo_etiqueta=None, advertencias=None):
    """Construye (calculado_en, meta) consistente para respuestas dict del dashboard docente."""
    ahora_local = timezone.localtime()
    hoy = timezone.localdate()
    ids_sede = sedes_academicas_ids(request.user)
    if ids_sede is None:
        sede_info = {
            'alcance': 'todas',
            'id': None,
            'nombre': None,
            'sedes_incluidas': None,
        }
    elif len(ids_sede) == 1:
        sede_info = {
            'alcance': 'unica',
            'id': ids_sede[0],
            'nombre': None,
            'sedes_incluidas': 1,
        }
    else:
        sede_info = {
            'alcance': 'filtrada',
            'id': None,
            'nombre': None,
            'sedes_incluidas': len(ids_sede),
        }
    lista_advertencias = list(advertencias or [])
    calculado_en = ahora_local.isoformat()
    return calculado_en, {
        'calculado_en': calculado_en,
        'timezone': settings.TIME_ZONE,
        'periodo': {
            'tipo': 'corte_actual',
            'etiqueta': periodo_etiqueta or hoy.strftime('%Y-%m-%d'),
            'desde': None,
            'hasta': hoy.isoformat(),
        },
        'sede': sede_info,
        'universo': universo,
        'fuentes': list(fuentes),
        'calidad': {
            'estado': 'ok' if not lista_advertencias else 'con_advertencias',
            'advertencias': lista_advertencias,
        },
    }


def _response_lista_con_timestamp(data):
    """Mantiene contrato de lista directa y expone timestamp en header X-Calculado-En."""
    response = Response(data)
    response['X-Calculado-En'] = timezone.localtime().isoformat()
    return response


# ─────────────────────────────────────────────
# PORTAL DOCENTE — MIS MATERIAS
# ─────────────────────────────────────────────
class DocenteMisMateriasView(APIView):
    """
    GET /api/academico/docente/mis-materias/
    Retorna las materias activas asignadas al docente autenticado.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar sus materias.'}, status=status.HTTP_403_FORBIDDEN)
        materias = Materia.objects.filter(docente=request.user, activa=True)
        return _response_lista_con_timestamp(MateriaDocenteSerializer(materias, many=True).data)


# ─────────────────────────────────────────────
# PORTAL DOCENTE — PRÓXIMAS EVALUACIONES (hero del dashboard)
# ─────────────────────────────────────────────
class DocenteProximasEvaluacionesView(APIView):
    """
    GET /api/academico/docente/proximas-evaluaciones/?limite=5
    Ítems de evaluación (de cualquier plan de evaluación de las materias del
    docente autenticado) con fecha hoy o futura, ordenados por fecha. Solo
    lectura — alimenta el slide "Evaluaciones próximas" del hero del
    dashboard del portal docente.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar sus evaluaciones.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            limite = max(0, int(request.query_params.get('limite', 5)))
        except (TypeError, ValueError):
            limite = 5

        hoy = timezone.localdate()
        items = (
            ItemEvaluacion.objects
            .filter(
                bloque__plan__materia__docente=request.user,
                bloque__plan__materia__activa=True,
                fecha__gte=hoy,
            )
            .select_related('bloque', 'bloque__plan__materia')
            .order_by('fecha')[:limite]
        )

        data = [
            {
                'id': item.id,
                'nombre': item.nombre,
                'fecha': item.fecha,
                'materia_id': item.bloque.plan.materia_id,
                'materia_nombre': item.bloque.plan.materia.nombre,
                'bloque_nombre': item.bloque.nombre,
            }
            for item in items
        ]
        return _response_lista_con_timestamp(data)


# ─────────────────────────────────────────────
# PORTAL DOCENTE — MI HORARIO (próximas clases)
# ─────────────────────────────────────────────
class DocenteMiHorarioView(APIView):
    """
    GET /api/academico/docente/mi-horario/?limite=5
    Retorna las próximas clases del docente autenticado, ordenadas desde el
    momento actual hacia adelante en la semana (lunes-viernes).
    """
    permission_classes = [permissions.IsAuthenticated]
    DIAS_ORDEN = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes']

    def get(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar su horario.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            limite = max(0, int(request.query_params.get('limite', 5)))
        except (TypeError, ValueError):
            limite = 5

        horarios = HorarioClase.objects.filter(
            materia__docente=request.user,
            materia__activa=True,
        ).select_related('materia')

        ahora = datetime.now()
        dia_actual_idx = ahora.weekday()  # lunes=0 ... domingo=6
        hora_actual = ahora.time()

        def posicion_en_semana(h):
            """Distancia (en días) desde hoy hasta la próxima ocurrencia de este horario."""
            dia_idx = self.DIAS_ORDEN.index(h.dia_semana)
            delta_dias = (dia_idx - dia_actual_idx) % 7
            if delta_dias == 0 and h.hora_inicio < hora_actual:
                delta_dias = 7  # ya pasó hoy, va a la semana siguiente
            return (delta_dias, h.hora_inicio)

        proximos = sorted(horarios, key=posicion_en_semana)[:limite]
        return _response_lista_con_timestamp(HorarioClaseSerializer(proximos, many=True).data)


# ─────────────────────────────────────────────
# PORTAL DOCENTE — ALERTAS DE RIESGO (hero del dashboard)
# ─────────────────────────────────────────────
class AlertasRiesgoDocenteView(APIView):
    """
    GET /api/academico/docente/alertas-riesgo/
    AlertaRendimiento activas de las materias del docente autenticado.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar sus alertas.'}, status=status.HTTP_403_FORBIDDEN)
        return _response_lista_con_timestamp(calcular_alertas_riesgo_docente(request.user))


# ─────────────────────────────────────────────
# PORTAL DOCENTE — RADAR DE CIERRE DE LAPSO
# ─────────────────────────────────────────────
class RadarCierreLapsoView(APIView):
    """
    GET /api/academico/docente/radar-cierre-lapso/?dias_anticipacion=5
    Materias sin plan de evaluación e ítems vencidos/por vencer con alumnos
    sin nota cargada, del lapso activo del docente autenticado.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar el radar de cierre.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            dias_anticipacion = max(0, int(request.query_params.get('dias_anticipacion', 5)))
        except (TypeError, ValueError):
            dias_anticipacion = 5

        payload = dict(calcular_radar_cierre_lapso(request.user, dias_anticipacion))
        advertencias = []
        if payload.get('lapso') is None:
            advertencias.append('No hay lapso activo configurado en el período escolar actual.')
        calculado_en, meta = _meta_docente_dashboard(
            request,
            universo='Materias activas e ítems de evaluación del docente autenticado',
            fuentes=['academico.Materia', 'academico.Lapso', 'academico.PlanEvaluacion', 'academico.ItemEvaluacion'],
            periodo_etiqueta=payload.get('lapso'),
            advertencias=advertencias,
        )
        payload['calculado_en'] = calculado_en
        payload['meta'] = meta
        return Response(payload)


# ─────────────────────────────────────────────
# PORTAL DOCENTE — COMPARACIÓN DE SECCIÓN
# ─────────────────────────────────────────────
class ComparacionMateriaView(APIView):
    """
    GET /api/academico/docente/comparacion-materia/<materia_id>/?lapso_id=
    % de aprobados de la sección del docente vs. el promedio de otras
    secciones que dictan la misma materia (mismo nombre), en el mismo lapso.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, materia_id):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar esta comparación.'}, status=status.HTTP_403_FORBIDDEN)

        lapso_id = request.query_params.get('lapso_id')
        if not lapso_id:
            return Response({'error': 'Se requiere el parámetro lapso_id.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            materia = Materia.objects.get(pk=materia_id)
        except Materia.DoesNotExist:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        if materia.docente_id != request.user.id:
            return Response({'error': 'No tienes permisos para consultar esta materia.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            lapso = Lapso.objects.get(pk=lapso_id)
        except Lapso.DoesNotExist:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        payload = dict(calcular_comparacion_materia(materia, lapso))
        calculado_en, meta = _meta_docente_dashboard(
            request,
            universo='Estudiantes evaluados de la materia y otras secciones equivalentes',
            fuentes=['academico.Materia', 'academico.Lapso', 'academico.Nota'],
            periodo_etiqueta=str(lapso),
        )
        payload['calculado_en'] = calculado_en
        payload['meta'] = meta
        return Response(payload)


# ─────────────────────────────────────────────
# PORTAL DOCENTE — MI PERFIL
# ─────────────────────────────────────────────
class DocenteMiPerfilView(APIView):
    """
    GET   /api/academico/docente/mi-perfil/ — perfil del docente autenticado.
    PATCH /api/academico/docente/mi-perfil/ — edita first_name/last_name/email.
    username, rol y foto no se pueden editar desde este endpoint (la foto
    tiene endpoint propio: DocenteFotoPerfilView).
    """
    permission_classes = [permissions.IsAuthenticated]
    CAMPOS_EDITABLES = ('first_name', 'last_name', 'email')

    def get(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden consultar este perfil.'}, status=status.HTTP_403_FORBIDDEN)
        payload = dict(PerfilDocenteSerializer(request.user).data)
        calculado_en, meta = _meta_docente_dashboard(
            request,
            universo='Perfil del docente autenticado',
            fuentes=['auth.User', 'authentication.PerfilUsuario'],
        )
        payload['calculado_en'] = calculado_en
        payload['meta'] = meta
        return Response(payload)

    def patch(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden editar este perfil.'}, status=status.HTTP_403_FORBIDDEN)

        for campo in self.CAMPOS_EDITABLES:
            if campo in request.data:
                setattr(request.user, campo, request.data[campo])
        request.user.save(update_fields=list(self.CAMPOS_EDITABLES))

        return Response(PerfilDocenteSerializer(request.user).data)


class DocenteFotoPerfilView(APIView):
    """
    POST /api/academico/docente/mi-perfil/foto/ (multipart, campo 'foto')
    Reemplaza la foto de perfil del docente autenticado.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if _get_rol(request) != 'docente':
            return Response({'error': 'Solo docentes pueden actualizar su foto de perfil.'}, status=status.HTTP_403_FORBIDDEN)

        if not request.data.get('foto'):
            return Response({'error': "Debes adjuntar un archivo en el campo 'foto'."}, status=status.HTTP_400_BAD_REQUEST)

        perfil = request.user.perfil
        serializer = PerfilFotoSerializer(perfil, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(PerfilDocenteSerializer(request.user).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ─────────────────────────────────────────────
# EVENTOS DE CALENDARIO (personales, cualquier usuario autenticado)
# ─────────────────────────────────────────────
class EventosCalendarioView(APIView):
    """
    GET  /api/academico/eventos-calendario/?mes=8&anio=2026 — eventos propios del mes.
    POST /api/academico/eventos-calendario/ — crea un evento propio.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = EventoCalendario.objects.filter(propietario=request.user)
        mes = request.query_params.get('mes')
        anio = request.query_params.get('anio')
        mes_int = anio_int = None
        if mes and anio:
            try:
                mes_int, anio_int = int(mes), int(anio)
                qs = qs.filter(fecha__month=mes_int, fecha__year=anio_int)
            except ValueError:
                return Response({'error': 'mes/anio inválidos.'}, status=status.HTTP_400_BAD_REQUEST)

        data = list(EventoCalendarioSerializer(qs, many=True).data)

        # Sincronización de solo lectura: las fechas de evaluación del Plan
        # de Evaluación del docente se muestran como eventos en el calendario
        # (no son EventoCalendario reales, así que no se pueden borrar desde
        # aquí — se editan desde el Plan de Evaluación de la materia).
        if _get_rol(request) == 'docente':
            items_qs = ItemEvaluacion.objects.filter(
                bloque__plan__materia__docente=request.user,
                bloque__plan__materia__activa=True,
                fecha__isnull=False,
            ).select_related('bloque', 'bloque__plan__materia')
            if mes_int and anio_int:
                items_qs = items_qs.filter(fecha__month=mes_int, fecha__year=anio_int)

            for item in items_qs:
                data.append({
                    'id': f'evaluacion-{item.id}',
                    'titulo': f'{item.nombre} — {item.bloque.plan.materia.nombre}',
                    'fecha': item.fecha,
                    'hora': None,
                    'descripcion': '',
                    'tipo': 'evaluacion',
                    'tipo_label': 'Evaluación',
                    'solo_lectura': True,
                })

        data.sort(key=lambda e: (str(e['fecha']), e['hora'] or ''))
        return _response_lista_con_timestamp(data)

    def post(self, request):
        serializer = EventoCalendarioSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(propietario=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class EventoCalendarioDetailView(APIView):
    """DELETE /api/academico/eventos-calendario/<pk>/ — solo el propietario del evento."""
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk):
        try:
            evento = EventoCalendario.objects.get(pk=pk, propietario=request.user)
        except EventoCalendario.DoesNotExist:
            return Response({'error': 'Evento no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        evento.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─────────────────────────────────────────────
# MATERIAL DE ESTUDIO
# ─────────────────────────────────────────────
class MaterialEstudioListCreateView(APIView):
    """
    GET: lista material de estudio, filtrable por ?materia_id=. Cualquier autenticado.
    POST (multipart): crea material nuevo. Roles permitidos: docente dueño de la
    materia (Materia.docente = request.user), o secretaria+.
    """
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        qs = filtrar_sedes_academicas(
            request.user,
            MaterialEstudio.objects.select_related('materia', 'publicado_por'),
            'materia__sede',
        )
        materia_id = request.query_params.get('materia_id')
        if materia_id:
            try:
                materia = materia_queryset_para(request.user, Materia.objects).get(pk=materia_id)
            except (Materia.DoesNotExist, TypeError, ValueError):
                return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

            if not IsSecretariaOrAbove().has_permission(request, self):
                if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                    return Response(
                        {'error': 'No tienes permisos para consultar el material de esta materia.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
            qs = qs.filter(materia_id=materia_id)
        elif not IsSecretariaOrAbove().has_permission(request, self):
            # Sin materia_id un docente vería material de todas las materias
            # del colegio — se restringe el listado a sus propias materias
            # en vez de exigir el parámetro, para no romper un listado general.
            if _get_rol(request) != 'docente':
                return Response(
                    {'error': 'No tienes permisos para consultar material de estudio.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            qs = qs.filter(materia__docente=request.user)
        return Response(MaterialEstudioSerializer(qs, many=True).data)

    def post(self, request):
        materia_id = request.data.get('materia_id')
        try:
            materia = _materia_operacion_para(request, materia_id)
        except (Materia.DoesNotExist, TypeError, ValueError):
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para publicar material en esta materia.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        serializer = MaterialEstudioSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(publicado_por=request.user)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class MaterialEstudioDetailView(APIView):
    """GET de un material puntual. DELETE: docente dueño de la materia o secretaria+."""
    permission_classes = [IsAcademicoRead]

    def _get_material(self, request, pk):
        try:
            return filtrar_sedes_academicas(
                request.user,
                MaterialEstudio.objects.select_related('materia', 'publicado_por'),
                'materia__sede',
            ).get(pk=pk)
        except MaterialEstudio.DoesNotExist:
            return None

    def get(self, request, pk):
        material = self._get_material(request, pk)
        if not material:
            return Response({'error': 'Material no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or material.materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para consultar este material.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        return Response(MaterialEstudioSerializer(material).data)

    def delete(self, request, pk):
        material = self._get_material(request, pk)
        if not material:
            return Response({'error': 'Material no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or material.materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para eliminar este material.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        material.delete()
        return Response({'mensaje': 'Material eliminado correctamente.'}, status=status.HTTP_200_OK)


# ─────────────────────────────────────────────
# RENDIMIENTO (Fase 4 — Seguimiento Gráfico, panel admin)
# ─────────────────────────────────────────────
class RendimientoAlumnoView(APIView):
    """GET — promedios por lapso/materia + asistencia de un alumno.
    Roles: director, sistemas, administrador."""
    permission_classes = [permissions.IsAuthenticated, IsAdminOrAbove]

    def get(self, request, alumno_id):
        try:
            alumno = alumno_queryset_para(
                request.user, Alumno.objects
            ).get(pk=alumno_id)
        except Alumno.DoesNotExist:
            return Response({'error': 'Alumno no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(calcular_rendimiento_alumno(alumno))


class RendimientoSeccionView(APIView):
    """GET — % de aprobados por materia de una sección (mapa de calor).
    Roles: director, sistemas, administrador."""
    permission_classes = [permissions.IsAuthenticated, IsAdminOrAbove]

    def get(self, request, grado_seccion):
        lapso_id = request.query_params.get('lapso_id')
        lapso = None
        if lapso_id:
            try:
                lapso = Lapso.objects.get(pk=lapso_id)
            except Lapso.DoesNotExist:
                return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        materias = filtrar_sedes_academicas(
            request.user, Materia.objects, 'sede'
        )
        sede_id = request.query_params.get('sede')
        if sede_id:
            if not _sede_id_autorizada(request.user, sede_id):
                return Response({'error': 'Sede no autorizada.'}, status=status.HTTP_404_NOT_FOUND)
            materias = materias.filter(sede_id=sede_id)
        return Response(calcular_rendimiento_seccion(
            grado_seccion, lapso=lapso, materias_queryset=materias,
        ))


class AlertasRendimientoView(APIView):
    """GET — alumnos en riesgo académico (alertas activas).
    Roles: director, sistemas, administrador."""
    permission_classes = [permissions.IsAuthenticated, IsAdminOrAbove]

    def get(self, request):
        alertas = filtrar_sedes_academicas(
            request.user, AlertaRendimiento.objects.filter(activa=True), 'alumno__sede'
        ).select_related(
            'alumno', 'materia', 'lapso'
        ).order_by('alumno__grado_seccion', 'alumno__apellido')

        data = [{
            'id': a.id,
            'alumno_id': a.alumno_id,
            'alumno': f"{a.alumno.nombre} {a.alumno.apellido}",
            'grado_seccion': a.alumno.grado_seccion,
            'materia_id': a.materia_id,
            'materia': a.materia.nombre if a.materia else None,
            'lapso': a.lapso.nombre,
            'promedio_actual': float(a.promedio_actual),
            'umbral_minimo': float(a.umbral_minimo),
            'created_at': a.created_at,
        } for a in alertas]

        return Response(data)


# ─────────────────────────────────────────────
# PLAN DE EVALUACIÓN (sistema nuevo, opcional por materia+lapso)
# ─────────────────────────────────────────────
def _sync_plan_bloques(plan, bloques_data):
    """
    Sincroniza bloques+items de un PlanEvaluacion con el payload recibido
    (usado tanto por POST como por PATCH de PlanEvaluacionView):
      - Un bloque/item con 'id' que coincide con uno existente se ACTUALIZA
        en el mismo registro (conserva su PK).
      - Un bloque/item sin 'id' (o con un 'id' que ya no existe) se CREA.
      - Un bloque/item existente que NO aparece en el payload se ELIMINA.
    Se eligió sincronización por id (en vez de borrar-y-recrear todo en cada
    PATCH) para no destruir las notas ya cargadas (NotaItemEvaluacion cuelga
    de ItemEvaluacion): mientras el frontend reenvíe los ids de los items que
    no cambiaron, esas notas sobreviven a la edición del plan.
    """
    bloques_existentes = {b.id: b for b in plan.bloques.prefetch_related('items').all()}
    bloques_vistos = set()

    for orden_b, b_data in enumerate(bloques_data):
        b_id = b_data.get('id')
        items_data = b_data.get('items', [])
        campos_bloque = {
            'nombre': b_data['nombre'],
            'total_puntos': b_data.get('total_puntos'),
            'modo': b_data.get('modo') or 'puntos',
            'orden': b_data.get('orden', orden_b),
        }

        if b_id and b_id in bloques_existentes:
            bloque = bloques_existentes[b_id]
            for campo, valor in campos_bloque.items():
                setattr(bloque, campo, valor)
            bloque.save()
            bloques_vistos.add(b_id)
            items_existentes = {i.id: i for i in bloque.items.all()}
        else:
            bloque = BloqueEvaluacion.objects.create(plan=plan, **campos_bloque)
            items_existentes = {}

        items_vistos = set()
        for orden_i, i_data in enumerate(items_data):
            i_id = i_data.get('id')
            campos_item = {
                'nombre': i_data['nombre'],
                'fecha': i_data.get('fecha'),
                'valor_maximo': i_data.get('valor_maximo'),
                'orden': i_data.get('orden', orden_i),
            }
            if i_id and i_id in items_existentes:
                item = items_existentes[i_id]
                for campo, valor in campos_item.items():
                    setattr(item, campo, valor)
                item.save()
                items_vistos.add(i_id)
            else:
                ItemEvaluacion.objects.create(bloque=bloque, **campos_item)

        # Items que ya no vienen en el payload: se eliminan (junto con sus
        # NotaItemEvaluacion vía CASCADE — el item deja de existir en el plan).
        for old_id, old_item in items_existentes.items():
            if old_id not in items_vistos:
                old_item.delete()

    for old_id, old_bloque in bloques_existentes.items():
        if old_id not in bloques_vistos:
            old_bloque.delete()


def _contenido_plan(plan):
    return PlanEvaluacionSerializer(
        PlanEvaluacion.objects.filter(pk=plan.pk).prefetch_related('bloques__items').get()
    ).data


def _impacto_edicion_plan(plan, bloques_data):
    """Valida ownership de IDs y calcula notas que el PATCH intentaría borrar."""
    bloques = {b.id: b for b in plan.bloques.prefetch_related('items__notas').all()}
    ids_bloques_payload = {b['id'] for b in bloques_data if b.get('id')}
    ids_items_payload = {
        i['id'] for bloque in bloques_data for i in bloque.get('items', []) if i.get('id')
    }
    ids_bloques_ajenos = [b['id'] for b in bloques_data if b.get('id') and b['id'] not in bloques]
    items_del_plan = {i.id: i for bloque in bloques.values() for i in bloque.items.all()}
    ids_items_ajenos = [
        i['id'] for bloque in bloques_data for i in bloque.get('items', [])
        if i.get('id') and i['id'] not in items_del_plan
    ]
    afectados = []
    for item in items_del_plan.values():
        bloque_eliminado = item.bloque_id not in ids_bloques_payload
        if (bloque_eliminado or item.id not in ids_items_payload) and item.notas.exists():
            afectados.append({
                'id': item.id, 'nombre': item.nombre,
                'bloque_id': item.bloque_id, 'notas_afectadas': item.notas.count(),
            })
    return {
        'ids_bloques_ajenos': ids_bloques_ajenos,
        'ids_items_ajenos': ids_items_ajenos,
        'items': afectados,
        'total_notas': sum(i['notas_afectadas'] for i in afectados),
    }


def _presupuesto_plan_existente(materia, lapso):
    plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).prefetch_related('bloques').first()
    if not plan:
        return Decimal('0')
    return sum((b.total_puntos or Decimal('0')) for b in plan.bloques.all())


def _validar_payload_plan(materia, lapso, bloques):
    """Valida presupuesto/duplicados antes de persistir el árbol del plan."""
    errores = []
    if not bloques:
        return ['El plan debe contener al menos un bloque.']
    nombres_bloques = [b['nombre'].strip().casefold() for b in bloques]
    if len(nombres_bloques) != len(set(nombres_bloques)):
        errores.append('No puede haber bloques duplicados.')
    presupuesto = Decimal('0')
    for bloque in bloques:
        items = bloque.get('items', [])
        if not items:
            errores.append(f'El bloque "{bloque["nombre"]}" debe tener al menos un ítem.')
            continue
        nombres_items = [i['nombre'].strip().casefold() for i in items]
        if len(nombres_items) != len(set(nombres_items)):
            errores.append(f'El bloque "{bloque["nombre"]}" tiene ítems duplicados.')
        for item in items:
            fecha_item = item.get('fecha')
            if fecha_item and not (lapso.fecha_inicio <= fecha_item <= lapso.fecha_fin):
                errores.append(
                    f'La fecha de "{item["nombre"]}" debe estar entre '
                    f'{lapso.fecha_inicio:%d/%m/%Y} y {lapso.fecha_fin:%d/%m/%Y}.'
                )
        if materia.tipo_evaluacion == 'numerica':
            peso = bloque.get('total_puntos')
            if peso is None or peso <= 0:
                errores.append(f'El bloque "{bloque["nombre"]}" requiere un peso positivo.')
                continue
            presupuesto += peso
            if bloque.get('modo', 'puntos') == 'puntos':
                maximos = [i.get('valor_maximo') for i in items]
                if any(v is None for v in maximos) or sum((v or Decimal('0')) for v in maximos) != peso:
                    errores.append(f'Los máximos de "{bloque["nombre"]}" deben sumar su peso.')
            else:
                maximos = [i.get('valor_maximo') for i in items]
                if any(v is None or v <= 0 for v in maximos):
                    errores.append(
                        f'Cada ítem de "{bloque["nombre"]}" requiere un máximo positivo para normalizar el promedio.'
                    )
    if materia.tipo_evaluacion == 'numerica':
        aportantes = Materia.objects.filter(
            activa=True,
            sede_id=materia.sede_id,
            grado_seccion=materia.grado_seccion,
            tipo_evaluacion='numerica',
            aporta_a_todas_las_materias=True,
            configuraciones_calificacion__lapso=lapso,
            configuraciones_calificacion__motor='plan',
        ).exclude(pk=materia.pk)
        if materia.periodo_id:
            aportantes = aportantes.filter(periodo_id=materia.periodo_id)
        presupuesto += sum(presupuesto_aporte_externo(m, lapso) for m in aportantes)
    if materia.tipo_evaluacion == 'numerica' and presupuesto > Decimal('20'):
        errores.append('El presupuesto total del plan no puede superar 20 puntos.')
    if materia.tipo_evaluacion == 'numerica' and materia.aporta_a_todas_las_materias:
        aporte_a_destinos = (
            Decimal(str(materia.puntos_aporte_externo))
            if materia.puntos_aporte_externo is not None and materia.puntos_aporte_externo > 0
            else presupuesto
        )
        destinos = Materia.objects.filter(
            activa=True,
            sede_id=materia.sede_id,
            grado_seccion=materia.grado_seccion,
            tipo_evaluacion='numerica',
            configuraciones_calificacion__lapso=lapso,
            configuraciones_calificacion__motor='plan',
        ).exclude(pk=materia.pk)
        if materia.periodo_id:
            destinos = destinos.filter(periodo_id=materia.periodo_id)
        for destino in destinos:
            total_destino = _presupuesto_plan_existente(destino, lapso) + aporte_a_destinos
            if total_destino > Decimal('20'):
                errores.append(
                    f'El aporte haría que el plan de "{destino.nombre}" supere 20 puntos.'
                )
    return errores


class PlanEvaluacionView(APIView):
    """
    GET/POST/PATCH /api/academico/docente/plan-evaluacion/?materia_id=&lapso_id=

    GET   : devuelve el plan (con bloques e items anidados) o `null` (200)
            si la materia+lapso todavía no tiene plan configurado.
    POST  : crea el plan con su árbol completo de bloques+items en un solo
            payload. 409 si ya existe un plan para esa materia+lapso.
    PATCH : sincroniza bloques+items del plan existente (upsert por 'id' +
            elimina lo que no venga en el payload — ver _sync_plan_bloques).
            404 si el plan aún no existe (usar POST primero).

    Permiso (mismo criterio que NotasGradoView/MaterialEstudioListCreateView):
    secretaria+ sin restricciones, o docente dueño de la materia
    (Materia.docente_id == request.user.id).
    """
    permission_classes = [IsAcademicoRead]

    def _resolver_materia_lapso(self, request):
        """Retorna (materia, lapso, error_response). error_response es None
        si todo resolvió correctamente."""
        materia_id = request.query_params.get('materia_id')
        lapso_id   = request.query_params.get('lapso_id')
        if not materia_id or not lapso_id:
            return None, None, Response(
                {'error': 'Se requieren los parámetros materia_id y lapso_id.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            materia = _materia_operacion_para(request, materia_id)
        except Materia.DoesNotExist:
            return None, None, Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        lapso = _lapso_para_materia(request, materia, lapso_id)
        if lapso is None:
            return None, None, Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return materia, lapso, None

    def _verificar_permiso(self, request, materia, *, solo_lectura=False):
        if solo_lectura and IsSecretariaOrAbove().has_permission(request, self):
            return None
        if not solo_lectura and IsAdminOrAbove().has_permission(request, self):
            return None
        if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
            return Response(
                {'error': 'No tienes permisos sobre el plan de evaluación de esta materia.'},
                status=status.HTTP_403_FORBIDDEN
            )
        return None

    def _verificar_lapso_activo(self, lapso):
        if not lapso.activo:
            return Response(
                {'error': 'El lapso está cerrado — no se puede crear ni editar el plan de evaluación.'},
                status=status.HTTP_409_CONFLICT
            )
        return None

    def _serializar_plan_con_contexto(self, plan, materia, lapso):
        data = PlanEvaluacionSerializer(plan).data
        config = ConfiguracionCalificacion.objects.filter(materia=materia, lapso=lapso).first()
        data['motor_activo'] = config.motor if config else None
        aportes_externos_plan = []
        if materia.tipo_evaluacion == 'numerica':
            aportantes = Materia.objects.filter(
                activa=True,
                sede_id=materia.sede_id,
                grado_seccion=materia.grado_seccion,
                tipo_evaluacion='numerica',
                aporta_a_todas_las_materias=True,
                configuraciones_calificacion__lapso=lapso,
                configuraciones_calificacion__motor='plan',
            ).exclude(pk=materia.pk)
            if materia.periodo_id:
                aportantes = aportantes.filter(periodo_id=materia.periodo_id)
            for aportante in aportantes:
                pts = presupuesto_aporte_externo(aportante, lapso)
                if pts > 0:
                    aportes_externos_plan.append({
                        'materia_id': aportante.id,
                        'materia_nombre': aportante.nombre,
                        'puntos': float(pts),
                    })
        total_externo = sum(a['puntos'] for a in aportes_externos_plan)
        data['aportes_externos_plan'] = aportes_externos_plan
        data['presupuesto_disponible'] = max(0.0, round(20.0 - total_externo, 2))
        return data

    def get(self, request):
        materia, lapso, error = self._resolver_materia_lapso(request)
        if error:
            return error

        # GET también valida ownership: el plan expone la estructura completa
        # de evaluación de la materia (bloques, ítems, valores máximos) — un
        # docente no debe poder leer la de una materia ajena solo cambiando
        # materia_id en la URL.
        error = self._verificar_permiso(request, materia, solo_lectura=True)
        if error:
            return error

        plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).prefetch_related(
            'bloques__items'
        ).first()
        if plan is None:
            # Decisión documentada: 200 con body null (no 404) — el frontend
            # trata "sin plan configurado" como un estado válido, no un error.
            return Response(None, status=status.HTTP_200_OK)
        return Response(self._serializar_plan_con_contexto(plan, materia, lapso))

    def post(self, request):
        materia, lapso, error = self._resolver_materia_lapso(request)
        if error:
            return error

        error = self._verificar_permiso(request, materia, solo_lectura=False)
        if error:
            return error

        error = self._verificar_lapso_activo(lapso)
        if error:
            return error

        # Respuesta rápida y estable para el caso habitual; la misma
        # comprobación se repite bajo bloqueo dentro de la transacción para
        # cubrir dos solicitudes concurrentes.
        if PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).exists():
            return Response(
                {'error': 'Ya existe un plan de evaluación para esta materia y lapso. Use PATCH para editarlo.'},
                status=status.HTTP_409_CONFLICT,
            )

        serializer = PlanEvaluacionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        errores_plan = _validar_payload_plan(materia, lapso, serializer.validated_data['bloques'])
        if errores_plan:
            codigo = 'FECHA_EVALUACION_FUERA_LAPSO' if any('debe estar entre' in e for e in errores_plan) else 'PLAN_INVALIDO'
            return Response({'error': errores_plan, 'codigo': codigo}, status=status.HTTP_400_BAD_REQUEST)

        # La creación y el árbol anidado son una sola operación: un error de
        # persistencia no debe dejar un plan vacío o parcialmente configurado.
        try:
            with transaction.atomic():
                lapso = Lapso.objects.select_for_update().get(pk=lapso.pk)
                if not lapso.activo:
                    return Response(
                        {'error': 'El lapso fue cerrado mientras se preparaba la creación.',
                         'codigo': 'LAPSO_CERRADO'},
                        status=status.HTTP_409_CONFLICT,
                    )
                if PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).exists():
                    return Response(
                        {'error': 'Ya existe un plan de evaluación para esta materia y lapso. Use PATCH para editarlo.'},
                        status=status.HTTP_409_CONFLICT,
                    )
                plan = PlanEvaluacion.objects.create(materia=materia, lapso=lapso)
                _sync_plan_bloques(plan, serializer.validated_data['bloques'])
                config, _ = ConfiguracionCalificacion.objects.get_or_create(
                    materia=materia, lapso=lapso,
                    defaults={'motor': None, 'origen': 'plan_manual'},
                )
                # Un plan nuevo solo se activa automáticamente cuando no existen
                # notas clásicas con datos reales. Filas vacías sin evaluaciones
                # ni observaciones se depuran para evitar falsas coexistencias.
                if not tiene_notas_legacy_reales(materia, lapso):
                    limpiar_notas_legacy_vacias(materia, lapso)
                    config.motor = 'plan'
                    config.origen = 'plan_manual'
                    config.version += 1
                    config.save(update_fields=['motor', 'origen', 'version', 'actualizado_en'])
        except IntegrityError:
            # La unicidad materia+lapso es la última defensa ante dos POST
            # concurrentes; el segundo recibe un conflicto, nunca un 500.
            return Response(
                {'error': 'Ya existe un plan de evaluación para esta materia y lapso. Use PATCH para editarlo.'},
                status=status.HTTP_409_CONFLICT,
            )

        plan = PlanEvaluacion.objects.filter(pk=plan.pk).prefetch_related('bloques__items').first()
        return Response(self._serializar_plan_con_contexto(plan, materia, lapso), status=status.HTTP_201_CREATED)

    def patch(self, request):
        materia, lapso, error = self._resolver_materia_lapso(request)
        if error:
            return error

        error = self._verificar_permiso(request, materia, solo_lectura=False)
        if error:
            return error

        error = self._verificar_lapso_activo(lapso)
        if error:
            return error

        if not PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).exists():
            return Response(
                {'error': 'No existe un plan de evaluación para esta materia y lapso. Use POST para crearlo.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = PlanEvaluacionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        expected_version = serializer.validated_data.get('expected_version')
        if expected_version is None:
            return Response(
                {'error': 'expected_version es obligatorio para editar el plan.',
                 'codigo': 'PLAN_VERSION_REQUIRED'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        errores_plan = _validar_payload_plan(materia, lapso, serializer.validated_data['bloques'])
        if errores_plan:
            codigo = 'FECHA_EVALUACION_FUERA_LAPSO' if any('debe estar entre' in e for e in errores_plan) else 'PLAN_INVALIDO'
            return Response({'error': errores_plan, 'codigo': codigo}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            lapso = Lapso.objects.select_for_update().get(pk=lapso.pk)
            if not lapso.activo:
                return Response(
                    {'error': 'El lapso fue cerrado mientras se preparaba la edición.',
                     'codigo': 'LAPSO_CERRADO'},
                    status=status.HTTP_409_CONFLICT,
                )
            plan = PlanEvaluacion.objects.select_for_update().filter(materia=materia, lapso=lapso).first()
            if plan is None:
                return Response(
                    {'error': 'No existe un plan de evaluación para esta materia y lapso. Use POST para crearlo.'},
                    status=status.HTTP_404_NOT_FOUND
                )
            if plan.version != expected_version:
                return Response({
                    'error': 'El plan cambió desde que fue cargado.',
                    'codigo': 'PLAN_VERSION_CONFLICT',
                    'expected_version': expected_version,
                    'current_version': plan.version,
                }, status=status.HTTP_409_CONFLICT)
            impacto = _impacto_edicion_plan(plan, serializer.validated_data['bloques'])
            if impacto['ids_bloques_ajenos'] or impacto['ids_items_ajenos']:
                return Response(
                    {'error': 'El payload contiene bloques o ítems que no pertenecen a este plan.',
                     'codigo': 'PLAN_IDS_AJENOS', 'impacto': impacto},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if impacto['total_notas']:
                return Response(
                    {'error': 'La edición eliminaría ítems que ya tienen calificaciones.',
                     'codigo': 'PLAN_ITEMS_CON_NOTAS', 'impacto': impacto},
                    status=status.HTTP_409_CONFLICT,
                )
            VersionPlanEvaluacion.objects.create(
                plan=plan, numero=plan.version, contenido=_contenido_plan(plan), creado_por=request.user,
            )
            _sync_plan_bloques(plan, serializer.validated_data['bloques'])
            plan.version += 1
            plan.save(update_fields=['version', 'actualizado_en'])
            config = ConfiguracionCalificacion.objects.select_for_update().filter(
                materia=materia, lapso=lapso
            ).first()
            if not tiene_notas_legacy_reales(materia, lapso):
                limpiar_notas_legacy_vacias(materia, lapso)
                if config is None:
                    ConfiguracionCalificacion.objects.create(
                        materia=materia, lapso=lapso, motor='plan', origen='plan_manual',
                    )
                else:
                    config.motor = 'plan'
                    config.origen = 'plan_manual'
                    config.version += 1
                    config.save(update_fields=['motor', 'origen', 'version', 'actualizado_en'])
            elif config is not None:
                config.version += 1
                config.save(update_fields=['version', 'actualizado_en'])

        plan = PlanEvaluacion.objects.filter(pk=plan.pk).prefetch_related('bloques__items').first()
        return Response(self._serializar_plan_con_contexto(plan, materia, lapso), status=status.HTTP_200_OK)


class PlanEvaluacionNotasView(APIView):
    """
    GET/POST /api/academico/docente/plan-evaluacion/notas/?materia_id=&lapso_id=

    GET : por cada alumno del grado_seccion de la materia, devuelve el
          desglose de bloques (con su total ya calculado según las reglas de
          negocio — ver services.calcular_plan_notas) y el total final de la
          materia, incluyendo el aporte de otras materias con
          aporta_a_todas_las_materias=True del mismo grado_seccion+lapso.
          404 si la materia+lapso no tiene PlanEvaluacion configurado.
    POST: guarda notas por ítem en bloque. Body:
          {materia_id, lapso_id, notas: [{item_id, alumno_id, valor_numerico|valor_letra}]}
          Mismo estilo bulk que NotasGradoView/AsistenciaView (reporta
          guardadas/errores en vez de fallar todo el request).

    Permiso: igual que PlanEvaluacionView (secretaria+ o docente dueño).
    """
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        materia_id = request.query_params.get('materia_id')
        lapso_id   = request.query_params.get('lapso_id')
        if not materia_id or not lapso_id:
            return Response(
                {'error': 'Se requieren los parámetros materia_id y lapso_id.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            materia = _materia_operacion_para(request, materia_id)
        except Materia.DoesNotExist:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        lapso = _lapso_para_materia(request, materia, lapso_id)
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        # Mismo criterio de ownership que PlanEvaluacionView: esto expone
        # notas reales de alumnos, no solo estructura — un docente no debe
        # poder leer las de una materia que no es suya.
        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para consultar las notas de esta materia.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        plan, alumnos_data = calcular_plan_notas(materia, lapso)
        if plan is None:
            return Response(
                {'error': 'No hay un plan de evaluación configurado para esta materia y lapso.'},
                status=status.HTTP_404_NOT_FOUND
            )

        resultados = calcular_calificaciones_seccion(materia, lapso)
        resultados_map = {r['alumno_id']: r for r in resultados}
        for fila in alumnos_data:
            resultado = resultados_map.get(fila['alumno_id'])
            fila['resultado'] = resultado
            fila['total'] = float(resultado['valor_provisional']) if resultado and resultado['valor_provisional'] is not None else None
            fila['total_letra'] = resultado['valor_literal_provisional'] if resultado else None
        config = ConfiguracionCalificacion.objects.filter(materia=materia, lapso=lapso).first()
        return Response({
            'plan_id':          plan.id,
            'materia_id':       materia.id,
            'materia_nombre':   materia.nombre,
            'tipo_evaluacion':  materia.tipo_evaluacion,
            'lapso_id':         lapso.id,
            'lapso_nombre':     str(lapso),
            'alumnos':          alumnos_data,
            'resultados':       resultados,
            'motor_activo':     config.motor if config else None,
        })

    def post(self, request):
        serializer = NotaItemBulkSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        datos      = serializer.validated_data
        materia_id = datos['materia_id']
        lapso_id   = datos['lapso_id']
        notas_data = datos['notas']

        try:
            materia = _materia_operacion_para(request, materia_id)
        except Materia.DoesNotExist:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        if not IsSecretariaOrAbove().has_permission(request, self):
            if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                return Response(
                    {'error': 'No tienes permisos para registrar notas en esta materia.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        lapso = _lapso_para_materia(request, materia, lapso_id)
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not lapso.activo:
            return Response(
                {'error': 'El lapso está cerrado — no se pueden registrar ni editar notas.'},
                status=status.HTTP_409_CONFLICT
            )

        try:
            resultado_guardado = guardar_calificaciones(
                request.user,
                materia,
                lapso,
                motor_esperado='plan',
                cambios=notas_data,
                motivo_asistencia=request.data.get('motivo_asistencia', ''),
                exigir_motivo=False,
            )
        except ErrorCalificacion as exc:
            return Response(exc.to_dict(), status=exc.status_code)

        resultados = calcular_calificaciones_seccion(materia, lapso)
        return Response({
            'guardadas': resultado_guardado['guardadas'],
            'errores':   [],
            'resultados': resultados,
        }, status=status.HTTP_200_OK)


class FuenteCalificacionView(APIView):
    """
    GET  /api/academico/notas/fuente/?materia_id=&lapso_id=
         Retorna el resumen de fuentes (clásica vs plan) y estado de activación.
         Sin materia_id (solo administración): lista todos los pares pendientes
         de reconciliación dentro de las sedes permitidas.
    POST /api/academico/notas/fuente/
         Body: {materia_id, lapso_id, motor: 'legacy'|'plan'}
         Activa explícitamente la fuente canónica (solo roles de gestión académica).
    """
    permission_classes = [IsAcademicoRead]

    def _obtener_pares_pendientes(self, user, lapso_id=None):
        materias_qs = materia_queryset_para(user, Materia.objects)
        materia_ids = set(materias_qs.values_list('id', flat=True))
        if not materia_ids:
            return []

        filtros_lapso = {'lapso_id': lapso_id} if lapso_id else {}
        configs_sin_motor = set(
            ConfiguracionCalificacion.objects.filter(
                materia_id__in=materia_ids, motor__isnull=True, **filtros_lapso,
            ).values_list('materia_id', 'lapso_id')
        )
        pares_legacy = set(
            Nota.objects.filter(
                materia_id__in=materia_ids, **filtros_lapso,
            ).values_list('materia_id', 'lapso_id').distinct()
        )
        pares_plan = set(
            PlanEvaluacion.objects.filter(
                materia_id__in=materia_ids, **filtros_lapso,
            ).values_list('materia_id', 'lapso_id').distinct()
        )
        configs_resueltas = set(
            ConfiguracionCalificacion.objects.filter(
                materia_id__in=materia_ids, motor__isnull=False, **filtros_lapso,
            ).values_list('materia_id', 'lapso_id')
        )
        pares_pendientes = sorted((configs_sin_motor | (pares_legacy & pares_plan)) - configs_resueltas)
        if not pares_pendientes:
            return []

        materias_map = {
            m.id: m for m in materias_qs.filter(pk__in={m_id for m_id, _ in pares_pendientes})
        }
        lapsos_map = {
            l.id: l for l in Lapso.objects.filter(pk__in={l_id for _, l_id in pares_pendientes})
        }
        resultado = []
        for m_id, l_id in pares_pendientes:
            materia = materias_map.get(m_id)
            lapso = lapsos_map.get(l_id)
            if materia is not None and lapso is not None:
                resultado.append((materia, lapso))
        return resultado

    def get(self, request):
        materia_id = request.query_params.get('materia_id')
        lapso_id = request.query_params.get('lapso_id')
        puede_reconciliar = IsAdminOrAbove().has_permission(request, self)

        if materia_id and lapso_id:
            try:
                materia = _materia_operacion_para(request, materia_id)
            except Materia.DoesNotExist:
                return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

            if not IsSecretariaOrAbove().has_permission(request, self):
                if _get_rol(request) != 'docente' or materia.docente_id != request.user.id:
                    return Response(
                        {'error': 'No tienes permisos para consultar esta materia.'},
                        status=status.HTTP_403_FORBIDDEN,
                    )

            lapso = _lapso_para_materia(request, materia, lapso_id)
            if lapso is None:
                return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

            resumen = resumen_fuentes_calificacion(materia, lapso)
            resumen['puede_reconciliar'] = puede_reconciliar
            return Response(resumen)

        if not puede_reconciliar:
            return Response(
                {'error': 'No tienes permisos para listar fuentes pendientes.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        pendientes = []
        for materia, lapso in self._obtener_pares_pendientes(request.user, lapso_id=lapso_id):
            item = resumen_fuentes_calificacion(materia, lapso)
            item['puede_reconciliar'] = True
            pendientes.append(item)

        return Response({'pendientes': pendientes})

    def post(self, request):
        if not IsAdminOrAbove().has_permission(request, self):
            return Response(
                {'error': 'Solo Dirección, Coordinación o Administración pueden definir la fuente de calificaciones.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        motor = request.data.get('motor')
        if motor not in ('legacy', 'plan'):
            return Response(
                {'error': "Debe indicar motor ('legacy' o 'plan')."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Activación masiva en 1 clic para todas las materias pendientes
        if request.data.get('activar_todos'):
            lapso_id = request.data.get('lapso_id') or None
            activadas = 0
            omitidas = []
            con_ajustes = []
            for materia, lapso in self._obtener_pares_pendientes(request.user, lapso_id=lapso_id):
                try:
                    reconciliar_fuente_calificacion(
                        materia,
                        lapso,
                        motor,
                        origen='reconciliacion_masiva',
                        auto_reparar=True,
                        permitir_ajustes=True,
                    )
                    activadas += 1
                    resumen = resumen_fuentes_calificacion(materia, lapso)
                    if motor == 'plan' and resumen['plan']['inconsistencias']:
                        con_ajustes.append(f'{materia.nombre} ({materia.grado_seccion})')
                except ValueError as exc:
                    omitidas.append({
                        'materia_id': materia.id,
                        'materia_nombre': materia.nombre,
                        'lapso_id': lapso.id,
                        'motivo': str(exc),
                    })
            restantes = [
                resumen_fuentes_calificacion(m, l) | {'puede_reconciliar': True}
                for m, l in self._obtener_pares_pendientes(request.user, lapso_id=lapso_id)
            ]
            return Response({
                'activadas': activadas,
                'omitidas': omitidas,
                'con_ajustes': con_ajustes,
                'pendientes': restantes,
            }, status=status.HTTP_200_OK)

        materia_id = request.data.get('materia_id')
        lapso_id = request.data.get('lapso_id')

        if not materia_id or not lapso_id:
            return Response(
                {'error': "Debe indicar materia_id, lapso_id y motor ('legacy' o 'plan')."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            materia = _materia_operacion_para(request, materia_id)
        except Materia.DoesNotExist:
            return Response({'error': 'Materia no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        lapso = _lapso_para_materia(request, materia, lapso_id)
        if lapso is None:
            return Response({'error': 'Lapso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            reconciliar_fuente_calificacion(
                materia,
                lapso,
                motor,
                origen='reconciliacion_web',
                auto_reparar=True,
                permitir_ajustes=True,
            )
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_409_CONFLICT)

        resumen = resumen_fuentes_calificacion(materia, lapso)
        resumen['puede_reconciliar'] = True
        return Response(resumen, status=status.HTTP_200_OK)


# ─────────────────────────────────────────────
# API CANÓNICA UNIFICADA DE CALIFICACIONES
# ─────────────────────────────────────────────
class CalificacionesContextoView(APIView):
    """
    GET /api/academico/calificaciones/contexto/?materia_id=&lapso_id=
    Devuelve contexto canónico (materia, docente responsable, lapso, motor activo,
    permisos, estructura editable, versión lógica e última intervención).
    """
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        materia_id = request.query_params.get('materia_id')
        lapso_id = request.query_params.get('lapso_id')
        try:
            materia, lapso = resolver_materia_y_lapso(request.user, materia_id, lapso_id)
            data = construir_contexto(request.user, materia, lapso)
            return Response(data, status=status.HTTP_200_OK)
        except ErrorCalificacion as exc:
            return Response(exc.to_dict(), status=exc.status_code)


class CalificacionesView(APIView):
    """
    GET  /api/academico/calificaciones/?materia_id=&lapso_id=
    POST /api/academico/calificaciones/
    Contrato unificado neutral al portal para leer y guardar calificaciones
    bajo el motor canónico activo (legacy o plan), con control de concurrencia
    y trazabilidad de asistencia administrativa.
    """
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        materia_id = request.query_params.get('materia_id')
        lapso_id = request.query_params.get('lapso_id')
        try:
            materia, lapso = resolver_materia_y_lapso(request.user, materia_id, lapso_id)
            data = dict(obtener_calificaciones(request.user, materia, lapso))
            calculado_en, meta = _meta_docente_dashboard(
                request,
                universo='Calificaciones de estudiantes en la materia y lapso consultados',
                fuentes=['academico.Materia', 'academico.Lapso', 'academico.Nota', 'academico.NotaItemEvaluacion'],
                periodo_etiqueta=str(lapso),
            )
            data['calculado_en'] = calculado_en
            data['meta'] = meta
            return Response(data, status=status.HTTP_200_OK)
        except ErrorCalificacion as exc:
            return Response(exc.to_dict(), status=exc.status_code)

    def post(self, request):
        materia_id = request.data.get('materia_id')
        lapso_id = request.data.get('lapso_id')
        motor_esperado = request.data.get('motor_esperado')
        version_esperada = request.data.get('version_esperada')
        motivo_asistencia = request.data.get('motivo_asistencia', '')
        origen = request.data.get('origen')
        cambios = request.data.get('cambios')

        if not isinstance(cambios, list):
            return Response(
                {'error': 'El campo cambios debe ser una lista.', 'codigo': 'CAMBIOS_INVALIDOS'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if version_esperada is not None:
            try:
                version_esperada = int(version_esperada)
            except (TypeError, ValueError):
                return Response(
                    {'error': 'version_esperada debe ser un número entero.', 'codigo': 'VERSION_INVALIDA'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            materia, lapso = resolver_materia_y_lapso(request.user, materia_id, lapso_id)
            data = guardar_calificaciones(
                request.user,
                materia,
                lapso,
                motor_esperado=motor_esperado,
                version_esperada=version_esperada,
                cambios=cambios,
                motivo_asistencia=motivo_asistencia,
                origen=origen,
                exigir_motivo=True,
            )
            return Response(data, status=status.HTTP_200_OK)
        except ErrorCalificacion as exc:
            return Response(exc.to_dict(), status=exc.status_code)


class CalificacionesHistorialView(APIView):
    """
    GET /api/academico/calificaciones/historial/?materia_id=&lapso_id=&alumno_id=
    Retorna intervenciones administrativas/docentes y el historial granular
    de cambios de celdas con actor real y docente responsable.
    """
    permission_classes = [IsAcademicoRead]

    def get(self, request):
        materia_id = request.query_params.get('materia_id')
        lapso_id = request.query_params.get('lapso_id')
        alumno_id_raw = request.query_params.get('alumno_id')
        alumno_id = None
        if alumno_id_raw not in (None, ''):
            try:
                alumno_id = int(alumno_id_raw)
            except (TypeError, ValueError):
                return Response(
                    {'error': 'alumno_id debe ser un número entero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        try:
            materia, lapso = resolver_materia_y_lapso(request.user, materia_id, lapso_id)
            data = obtener_historial_calificaciones(request.user, materia, lapso, alumno_id=alumno_id)
            return Response(data, status=status.HTTP_200_OK)
        except ErrorCalificacion as exc:
            return Response(exc.to_dict(), status=exc.status_code)
