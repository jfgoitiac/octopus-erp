from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from multisede.models import PermisoSede, Sede
from multisede.views import _sedes_accesibles, _verificar_acceso_sede

from .models import FeedbackDashboard
from .serializers import FeedbackDashboardSerializer


ROLES_POST_PERMITIDOS = frozenset({
    'director',
    'sistemas',
    'administrador',
    'secretaria',
    'cobranza',
    'directivo_red',
    'cantina',
})

ROLES_GET_PERMITIDOS = frozenset({
    'director',
    'sistemas',
    'directivo_red',
})


def _roles_usuario(user):
    """Retorna el conjunto de roles activos del usuario (perfil + PermisoSede)."""
    roles = set()
    perfil = getattr(user, 'perfil', None)
    if perfil is not None:
        if not perfil.esta_activo and not getattr(user, 'is_superuser', False):
            return set()
        if perfil.rol == 'representante' and not getattr(user, 'is_superuser', False):
            return set()
        if perfil.rol:
            roles.add(perfil.rol)

    permisos_roles = PermisoSede.objects.filter(
        user=user, activo=True
    ).values_list('rol', flat=True)
    roles.update(permisos_roles)
    return roles


def _tiene_rol_permitido(user, roles_permitidos):
    if not user or not user.is_authenticated:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    perfil = getattr(user, 'perfil', None)
    if perfil is not None and (not perfil.esta_activo or perfil.rol == 'representante'):
        return False
    return bool(_roles_usuario(user) & roles_permitidos)


def _es_acceso_global(user):
    if getattr(user, 'is_superuser', False):
        return True
    roles = _roles_usuario(user)
    return 'directivo_red' in roles


def _usuario_tiene_acceso_sede(user, sede_id):
    if getattr(user, 'is_superuser', False):
        return Sede.objects.filter(pk=sede_id).exists()

    tiene_acceso, _ = _verificar_acceso_sede(user, sede_id)
    if tiene_acceso:
        return True

    # Compatibilidad single-sede: si el usuario no tiene PermisoSede explícitos
    # y existe exactamente una sede activa que coincide con sede_id.
    sin_permisos_explicitos = not PermisoSede.objects.filter(user=user, activo=True).exists()
    if sin_permisos_explicitos and Sede.objects.filter(activa=True).count() == 1:
        return Sede.objects.filter(activa=True, pk=sede_id).exists()

    return False


def _inferir_sede_usuario(user):
    sedes = _sedes_accesibles(user)
    activas = sedes.filter(activa=True)
    if activas.count() == 1:
        return activas.first()
    return activas.order_by('id').first() or sedes.order_by('id').first()


class FeedbackDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _tiene_rol_permitido(request.user, ROLES_POST_PERMITIDOS):
            return Response(
                {'detail': 'No tiene permisos para registrar feedback de dashboards.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        sede_raw = request.data.get('sede')
        if sede_raw in (None, ''):
            sede_raw = request.headers.get('X-Sede-ID') or request.META.get('HTTP_X_SEDE_ID')

        sede_obj = None
        if sede_raw not in (None, ''):
            try:
                sede_id = int(sede_raw)
            except (TypeError, ValueError):
                return Response(
                    {'detail': 'El identificador de sede debe ser numérico.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not _usuario_tiene_acceso_sede(request.user, sede_id):
                return Response(
                    {'detail': 'No tiene acceso a la sede indicada.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

            sede_obj = Sede.objects.filter(pk=sede_id).first()
            if sede_obj is None:
                return Response(
                    {'detail': 'Sede no encontrada.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
        else:
            sede_obj = _inferir_sede_usuario(request.user)

        serializer = FeedbackDashboardSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        feedback = serializer.save(usuario=request.user, sede=sede_obj)
        return Response(
            FeedbackDashboardSerializer(feedback).data,
            status=status.HTTP_201_CREATED,
        )

    def get(self, request):
        if not _tiene_rol_permitido(request.user, ROLES_GET_PERMITIDOS):
            return Response(
                {'detail': 'No tiene permisos para consultar el feedback de dashboards.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        es_global = _es_acceso_global(request.user)
        sedes_accesibles = _sedes_accesibles(request.user)
        sede_ids_accesibles = list(sedes_accesibles.values_list('id', flat=True))

        qs = FeedbackDashboard.objects.select_related('usuario', 'sede', 'revisado_por')

        if not es_global:
            total_sedes = Sede.objects.count()
            if total_sedes <= 1:
                if sede_ids_accesibles:
                    qs = qs.filter(Q(sede_id__in=sede_ids_accesibles) | Q(sede__isnull=True))
                else:
                    qs = qs.filter(sede__isnull=True)
            else:
                qs = qs.filter(sede_id__in=sede_ids_accesibles)

        sede_param = request.query_params.get('sede')
        if sede_param not in (None, ''):
            try:
                sede_id = int(sede_param)
            except (TypeError, ValueError):
                return Response(
                    {'detail': 'El parámetro sede debe ser numérico.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not _usuario_tiene_acceso_sede(request.user, sede_id):
                return Response(
                    {'detail': 'No tiene acceso a la sede solicitada.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            qs = qs.filter(sede_id=sede_id)

        dashboard_param = request.query_params.get('dashboard')
        if dashboard_param:
            qs = qs.filter(dashboard=dashboard_param.strip())

        tipo_param = request.query_params.get('tipo')
        if tipo_param:
            qs = qs.filter(tipo=tipo_param.strip())

        estado_param = request.query_params.get('estado')
        if estado_param:
            qs = qs.filter(estado=estado_param.strip())

        data = FeedbackDashboardSerializer(qs, many=True).data
        ahora = timezone.now()

        return Response({
            'results': data,
            'count': len(data),
            'meta': {
                'calculado_en': ahora.isoformat(),
                'timezone': settings.TIME_ZONE,
                'sedes_alcance': sede_ids_accesibles,
                'es_alcance_global': es_global,
            },
        })
