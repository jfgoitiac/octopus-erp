import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Greatest
from django.utils import timezone
from rest_framework import permissions
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from .models import Sede, PermisoSede
from .serializers import (
    SedeSerializer, PermisoSedeSerializer,
    SedeResumenSerializer, DashboardConsolidadoSerializer,
)

ZERO = Decimal('0.00')


def _parse_mes_anio(request, hoy):
    """Lee ?mes=<1-12>&anio=<YYYY> con fallback al mes/año local actual."""
    raw_mes = request.query_params.get('mes')
    raw_anio = request.query_params.get('anio')
    try:
        mes = int(raw_mes) if raw_mes else hoy.month
    except (TypeError, ValueError):
        mes = hoy.month
    try:
        anio = int(raw_anio) if raw_anio else hoy.year
    except (TypeError, ValueError):
        anio = hoy.year
    if not (1 <= mes <= 12):
        mes = hoy.month
    if not (2000 <= anio <= 2100):
        anio = hoy.year
    return mes, anio


# ─────────────────────────────────────────────
# HELPERS: queries que respetan registros sin sede
# ─────────────────────────────────────────────
def _get_alumnos_de_sede(sede, total_sedes):
    """
    Retorna QuerySet de alumnos de una sede.
    Si es la única sede, incluye también los que tienen sede=null
    (datos históricos migrados).
    """
    from secretaria.models import Alumno
    if total_sedes == 1:
        # Única sede: todos los alumnos (con o sin sede asignada)
        return Alumno.todos.filter(
            Q(sede=sede) | Q(sede__isnull=True),
            activo=True
        )
    return Alumno.todos.filter(sede=sede, activo=True)


def _get_pagos_de_sede(sede, total_sedes, mes=None, anio=None):
    """
    Retorna QuerySet de pagos completados de una sede.
    Si es la única sede, incluye también los que tienen sede=null
    (datos históricos migrados).
    """
    from cobranza.models import Pago
    if total_sedes == 1:
        qs = Pago.objects.filter(
            Q(sede=sede) | Q(sede__isnull=True), estatus='completado'
        ).select_related('alumno')
    else:
        qs = Pago.objects.filter(sede=sede, estatus='completado').select_related('alumno')

    if mes and anio:
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime(anio, mes, 1, 0, 0, 0), tz)
        if mes == 12:
            fin = timezone.make_aware(datetime(anio + 1, 1, 1, 0, 0, 0), tz)
        else:
            fin = timezone.make_aware(datetime(anio, mes + 1, 1, 0, 0, 0), tz)
        qs = qs.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin)
    elif anio:
        tz = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime(anio, 1, 1, 0, 0, 0), tz)
        fin = timezone.make_aware(datetime(anio + 1, 1, 1, 0, 0, 0), tz)
        qs = qs.filter(fecha_pago__gte=inicio, fecha_pago__lt=fin)
    return qs


def _calcular_metricas_sede(sede, total_sedes, mes, anio, hoy):
    """
    Calcula todas las métricas operativas y financieras normalizadas de una sede
    en 4 queries compactas (sin duplicar consultas):
      1. Conteo de alumnos activos, becados y morosos con el criterio canónico en vivo (cobranza/mora.py).
      2. Agregación de Mensualidad: saldo vencido real (sin cuotas futuras),
         exigible del mes y cobrado devengo del mes.
      3. Pagos completados del mes seleccionado y del mes calendario anterior (caja).
      4. Comprobantes del portal pendientes de revisión.
    """
    from cobranza.models import Mensualidad
    from cobranza.mora import annotate_en_mora, q_mensualidad_vencida
    from portal.models import ComprobantePago

    alumnos_qs = _get_alumnos_de_sede(sede, total_sedes)
    alumnos_agg = annotate_en_mora(alumnos_qs, hoy=hoy).aggregate(
        total=Count('id'),
        becados=Count('id', filter=Q(estatus_financiero='becado')),
        morosos=Count('id', filter=~Q(estatus_financiero='becado') & Q(en_mora=True)),
    )
    alumnos_activos = alumnos_agg['total'] or 0
    becados = alumnos_agg['becados'] or 0
    base_cobrable = max(alumnos_activos - becados, 0)
    morosos = alumnos_agg['morosos'] or 0

    alumnos_no_becados = alumnos_qs.exclude(estatus_financiero='becado')

    zero_dec = Value(ZERO, output_field=DecimalField(max_digits=12, decimal_places=2))
    saldo_expr = Greatest(F('monto_usd') - F('monto_pagado'), zero_dec)
    mens_agg = Mensualidad.objects.filter(alumno__in=alumnos_no_becados).aggregate(
        deuda_vencida=Sum(saldo_expr, filter=q_mensualidad_vencida(hoy)),
        exigible_mes=Sum('monto_usd', filter=Q(mes=mes, anio=anio)),
        cobrado_devengo_mes=Sum('monto_pagado', filter=Q(mes=mes, anio=anio)),
    )
    deuda_total_dec = mens_agg['deuda_vencida'] or ZERO
    exigible_mes_dec = mens_agg['exigible_mes'] or ZERO
    cobrado_devengo_dec = mens_agg['cobrado_devengo_mes'] or ZERO

    mes_anterior, anio_anterior = (12, anio - 1) if mes == 1 else (mes - 1, anio)
    tz = timezone.get_current_timezone()
    dt_ant_ini = timezone.make_aware(datetime(anio_anterior, mes_anterior, 1, 0, 0, 0), tz)
    dt_mes_ini = timezone.make_aware(datetime(anio, mes, 1, 0, 0, 0), tz)
    if mes == 12:
        dt_mes_fin = timezone.make_aware(datetime(anio + 1, 1, 1, 0, 0, 0), tz)
    else:
        dt_mes_fin = timezone.make_aware(datetime(anio, mes + 1, 1, 0, 0, 0), tz)

    pagos_agg = _get_pagos_de_sede(sede, total_sedes).filter(
        fecha_pago__gte=dt_ant_ini, fecha_pago__lt=dt_mes_fin
    ).aggregate(
        actual=Sum('monto_usd', filter=Q(fecha_pago__gte=dt_mes_ini)),
        anterior=Sum('monto_usd', filter=Q(fecha_pago__lt=dt_mes_ini)),
    )
    pagos_mes_dec = pagos_agg['actual'] or ZERO
    pagos_mes_ant_dec = pagos_agg['anterior'] or ZERO

    comprobantes_pendientes = (
        ComprobantePago.objects.filter(estatus='pendiente')
        .filter(
            Q(mensualidad__alumno__in=alumnos_qs)
            | Q(mensualidades__alumno__in=alumnos_qs)
        )
        .distinct()
        .count()
    )

    deuda_total_usd = round(float(deuda_total_dec), 2)
    pagos_mes_actual = round(float(pagos_mes_dec), 2)
    pagos_mes_anterior = round(float(pagos_mes_ant_dec), 2)
    exigible_mes_usd = round(float(exigible_mes_dec), 2)
    cobrado_devengo_mes_usd = round(float(cobrado_devengo_dec), 2)

    if base_cobrable > 0:
        porcentaje_morosidad = round(morosos / base_cobrable * 100.0, 2)
        tasa_morosidad_pct = round(morosos / base_cobrable * 100.0, 1)
        tasa_solvencia_pct = round(max(base_cobrable - morosos, 0) / base_cobrable * 100.0, 1)
        deuda_por_alumno_usd = round(deuda_total_usd / base_cobrable, 2)
        recaudacion_por_alumno_usd = round(pagos_mes_actual / base_cobrable, 2)
    else:
        porcentaje_morosidad = None
        tasa_morosidad_pct = 0.0
        tasa_solvencia_pct = 0.0
        deuda_por_alumno_usd = 0.0
        recaudacion_por_alumno_usd = None

    variacion_pagos_pct = (
        round((pagos_mes_actual - pagos_mes_anterior) / pagos_mes_anterior * 100.0, 2)
        if pagos_mes_anterior > 0
        else None
    )

    cumplimiento_mes_pct = (
        round(cobrado_devengo_mes_usd / exigible_mes_usd * 100.0, 1)
        if exigible_mes_usd > 0
        else 0.0
    )

    return {
        'alumnos_activos': alumnos_activos,
        'alumnos_cobrables': base_cobrable,
        'alumnos_becados': becados,
        'becados': becados,
        'base_cobrable': base_cobrable,
        'deuda_total_usd': deuda_total_usd,
        'pagos_mes_actual': pagos_mes_actual,
        'pagos_mes_anterior': pagos_mes_anterior,
        'variacion_pagos_pct': variacion_pagos_pct,
        'morosos': morosos,
        'porcentaje_morosidad': porcentaje_morosidad,
        'tasa_morosidad_pct': tasa_morosidad_pct,
        'tasa_solvencia_pct': tasa_solvencia_pct,
        'deuda_por_alumno_usd': deuda_por_alumno_usd,
        'recaudacion_por_alumno_usd': recaudacion_por_alumno_usd,
        'exigible_mes_usd': exigible_mes_usd,
        'cumplimiento_mes_pct': cumplimiento_mes_pct,
        'comprobantes_pendientes': comprobantes_pendientes,
        '_cobrado_devengo_mes_usd': cobrado_devengo_mes_usd,
    }


# ─────────────────────────────────────────────
# HELPER: verificar acceso a una sede
# ─────────────────────────────────────────────
def _verificar_acceso_sede(user, sede_id):
    """
    Retorna (tiene_acceso: bool, es_directivo_red: bool).
    Es directivo_red si su PerfilUsuario.rol == 'directivo_red'
    o si tiene algún PermisoSede activo con rol 'directivo_red'.
    """
    # Verificar rol en perfil de usuario
    es_directivo_red = False
    try:
        if user.perfil.rol == 'directivo_red':
            es_directivo_red = True
    except Exception:
        pass

    # También verificar en PermisoSede
    if not es_directivo_red:
        es_directivo_red = PermisoSede.objects.filter(
            user=user, rol='directivo_red', activo=True
        ).exists()

    if es_directivo_red:
        tiene_acceso = Sede.objects.filter(pk=sede_id).exists()
        return tiene_acceso, True

    tiene_acceso = PermisoSede.objects.filter(
        user=user, sede_id=sede_id, activo=True
    ).exists()
    return tiene_acceso, False


def _sedes_accesibles(user):
    """Retorna queryset de sedes accesibles para el usuario."""
    if getattr(user, 'is_superuser', False):
        return Sede.objects.filter(activa=True)

    try:
        if user.perfil.rol == 'directivo_red':
            return Sede.objects.all()
    except Exception:
        pass

    if PermisoSede.objects.filter(user=user, rol='directivo_red', activo=True).exists():
        return Sede.objects.all()

    sede_ids = PermisoSede.objects.filter(user=user, activo=True).values_list('sede_id', flat=True)
    qs = Sede.objects.filter(pk__in=sede_ids)
    if not qs.exists() and Sede.objects.filter(activa=True).count() == 1:
        # Compatibilidad single-sede: coincide con academico.permissions.sedes_academicas_ids
        return Sede.objects.filter(activa=True)
    return qs


# ─────────────────────────────────────────────
# SEDES — lista y creación
# ─────────────────────────────────────────────
class SedesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sedes = _sedes_accesibles(request.user)
        serializer = SedeSerializer(sedes, many=True)
        return Response(serializer.data)

    def post(self, request):
        # Solo directivo_red o director pueden crear sedes
        _, es_directivo_red = _verificar_acceso_sede(request.user, 0)
        rol_perfil = ''
        try:
            rol_perfil = request.user.perfil.rol
        except Exception:
            pass

        if not es_directivo_red and rol_perfil not in ('director', 'directivo_red'):
            return Response(
                {'detail': 'No tiene permisos para crear sedes.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = SedeSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ─────────────────────────────────────────────
# SEDE — detalle, edición y soft-delete
# ─────────────────────────────────────────────
class SedeDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_sede(self, pk):
        try:
            return Sede.objects.get(pk=pk)
        except Sede.DoesNotExist:
            return None

    def get(self, request, pk):
        tiene_acceso, _ = _verificar_acceso_sede(request.user, pk)
        if not tiene_acceso:
            return Response({'detail': 'No tiene acceso a esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        sede = self._get_sede(pk)
        if not sede:
            return Response({'detail': 'Sede no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        return Response(SedeSerializer(sede).data)

    def put(self, request, pk):
        tiene_acceso, es_directivo_red = _verificar_acceso_sede(request.user, pk)
        if not tiene_acceso:
            return Response({'detail': 'No tiene acceso a esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        # Solo directivo_red o director de esa sede puede editar
        es_director_sede = PermisoSede.objects.filter(
            user=request.user, sede_id=pk, rol__in=('director', 'directivo_red'), activo=True
        ).exists()
        if not es_directivo_red and not es_director_sede:
            return Response({'detail': 'No tiene permisos para editar esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        sede = self._get_sede(pk)
        if not sede:
            return Response({'detail': 'Sede no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = SedeSerializer(sede, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        tiene_acceso, es_directivo_red = _verificar_acceso_sede(request.user, pk)
        if not tiene_acceso or not es_directivo_red:
            return Response({'detail': 'No tiene permisos para desactivar esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        sede = self._get_sede(pk)
        if not sede:
            return Response({'detail': 'Sede no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        # Soft delete: marcar como inactiva
        sede.activa = False
        sede.save(update_fields=['activa'])
        return Response({'detail': f'Sede "{sede.nombre}" desactivada correctamente.'})


# ─────────────────────────────────────────────
# USUARIOS DE SEDE
# ─────────────────────────────────────────────
class UsuariosSedeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sede_id, user_id=None):
        tiene_acceso, _ = _verificar_acceso_sede(request.user, sede_id)
        if not tiene_acceso:
            return Response({'detail': 'No tiene acceso a esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        permisos = PermisoSede.objects.filter(sede_id=sede_id).select_related('user', 'sede')
        return Response(PermisoSedeSerializer(permisos, many=True).data)

    def post(self, request, sede_id, user_id=None):
        tiene_acceso, es_directivo_red = _verificar_acceso_sede(request.user, sede_id)
        es_director_sede = PermisoSede.objects.filter(
            user=request.user, sede_id=sede_id, rol__in=('director', 'directivo_red'), activo=True
        ).exists()
        if not tiene_acceso or (not es_directivo_red and not es_director_sede):
            return Response({'detail': 'No tiene permisos para asignar usuarios en esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        uid      = request.data.get('user_id')
        username = request.data.get('username')
        rol      = request.data.get('rol')

        # Aceptar user_id numérico o username como identificador
        if not uid and username:
            from django.contrib.auth import get_user_model
            User = get_user_model()
            try:
                uid = User.objects.get(username=username).pk
            except User.DoesNotExist:
                return Response({'detail': f'Usuario "{username}" no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if not uid or not rol:
            return Response({'detail': 'Se requieren user_id (o username) y rol.'}, status=status.HTTP_400_BAD_REQUEST)

        permiso, creado = PermisoSede.objects.get_or_create(
            user_id=uid, sede_id=sede_id,
            defaults={'rol': rol, 'activo': True}
        )
        if not creado:
            permiso.rol    = rol
            permiso.activo = True
            permiso.save(update_fields=['rol', 'activo'])

        return Response(PermisoSedeSerializer(permiso).data, status=status.HTTP_201_CREATED if creado else status.HTTP_200_OK)

    def delete(self, request, sede_id, user_id):
        tiene_acceso, es_directivo_red = _verificar_acceso_sede(request.user, sede_id)
        es_director_sede = PermisoSede.objects.filter(
            user=request.user, sede_id=sede_id, rol__in=('director', 'directivo_red'), activo=True
        ).exists()
        if not tiene_acceso or (not es_directivo_red and not es_director_sede):
            return Response({'detail': 'No tiene permisos para revocar usuarios en esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            permiso = PermisoSede.objects.get(user_id=user_id, sede_id=sede_id)
        except PermisoSede.DoesNotExist:
            return Response({'detail': 'Permiso no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        permiso.activo = False
        permiso.save(update_fields=['activo'])
        return Response({'detail': 'Acceso revocado correctamente.'})


# ─────────────────────────────────────────────
# DASHBOARD CONSOLIDADO
# ─────────────────────────────────────────────
class DashboardConsolidadoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        ahora_local = timezone.localtime()
        hoy = ahora_local.date()
        fecha_corte = ahora_local.isoformat()
        mes, anio = _parse_mes_anio(request, hoy)

        sedes = _sedes_accesibles(request.user)
        total_sedes = sedes.filter(activa=True).count()

        metricas_cache = {}
        resumen_sedes = SedeResumenSerializer(
            sedes,
            many=True,
            context={
                'total_sedes': total_sedes,
                'mes': mes,
                'anio': anio,
                'hoy': hoy,
                'fecha_corte': ahora_local,
                'metricas_cache': metricas_cache,
            },
        ).data

        # Totales globales derivados de resumen_sedes (sin re-consultar BD)
        total_alumnos = sum(s['alumnos_activos'] for s in resumen_sedes)
        total_becados = sum(s['becados'] for s in resumen_sedes)
        total_base_cobrable = sum(s['base_cobrable'] for s in resumen_sedes)
        total_deuda = round(sum(s['deuda_total_usd'] for s in resumen_sedes), 2)
        total_pagos_mes = round(sum(s['pagos_mes_actual'] for s in resumen_sedes), 2)
        total_pagos_mes_anterior = round(sum(s['pagos_mes_anterior'] for s in resumen_sedes), 2)
        total_morosos = sum(s['morosos'] for s in resumen_sedes)
        total_exigible_mes = round(sum(s['exigible_mes_usd'] for s in resumen_sedes), 2)
        total_cobrado_devengo = sum(
            m['_cobrado_devengo_mes_usd'] for m in metricas_cache.values()
        )
        total_comprobantes = sum(s['comprobantes_pendientes'] for s in resumen_sedes)

        if total_base_cobrable > 0:
            porcentaje_morosidad = round(total_morosos / total_base_cobrable * 100.0, 2)
            tasa_morosidad_pct = round(total_morosos / total_base_cobrable * 100.0, 1)
            tasa_solvencia_pct = round(
                max(total_base_cobrable - total_morosos, 0) / total_base_cobrable * 100.0, 1
            )
            deuda_por_alumno_usd = round(total_deuda / total_base_cobrable, 2)
            recaudacion_por_alumno_usd = round(total_pagos_mes / total_base_cobrable, 2)
        else:
            porcentaje_morosidad = None
            tasa_morosidad_pct = 0.0
            tasa_solvencia_pct = 0.0
            deuda_por_alumno_usd = 0.0
            recaudacion_por_alumno_usd = None

        variacion_pagos_pct = (
            round((total_pagos_mes - total_pagos_mes_anterior) / total_pagos_mes_anterior * 100.0, 2)
            if total_pagos_mes_anterior > 0
            else None
        )

        cumplimiento_mes_pct = (
            round(total_cobrado_devengo / total_exigible_mes * 100.0, 1)
            if total_exigible_mes > 0
            else 0.0
        )

        nota_datos_historicos = (total_sedes == 1)

        totales = {
            'alumnos_activos':            total_alumnos,
            'alumnos_cobrables':          total_base_cobrable,
            'alumnos_becados':            total_becados,
            'becados':                    total_becados,
            'base_cobrable':              total_base_cobrable,
            'deuda_total_usd':            float(total_deuda),
            'pagos_mes_actual':           float(total_pagos_mes),
            'pagos_mes_anterior':         float(total_pagos_mes_anterior),
            'variacion_pagos_pct':        variacion_pagos_pct,
            'morosos':                    total_morosos,
            'porcentaje_morosidad':       porcentaje_morosidad,
            'tasa_morosidad_pct':         tasa_morosidad_pct,
            'tasa_solvencia_pct':         tasa_solvencia_pct,
            'deuda_por_alumno_usd':       deuda_por_alumno_usd,
            'recaudacion_por_alumno_usd': recaudacion_por_alumno_usd,
            'exigible_mes_usd':           float(total_exigible_mes),
            'cumplimiento_mes_pct':       cumplimiento_mes_pct,
            'comprobantes_pendientes':    total_comprobantes,
            'sedes_activas':              total_sedes,
            'nota_datos_historicos':      nota_datos_historicos,
        }

        num_sedes = len(resumen_sedes)
        if total_sedes <= 1 and num_sedes <= 1:
            alcance = 'unica'
            sede_id = resumen_sedes[0]['id'] if num_sedes == 1 else None
            sede_nombre = resumen_sedes[0]['nombre'] if num_sedes == 1 else None
        elif num_sedes >= total_sedes and total_sedes > 1:
            alcance = 'red'
            sede_id = None
            sede_nombre = 'Todas las sedes'
        else:
            alcance = 'filtrada'
            sede_id = resumen_sedes[0]['id'] if num_sedes == 1 else None
            sede_nombre = (
                resumen_sedes[0]['nombre']
                if num_sedes == 1
                else (', '.join(s['nombre'] for s in resumen_sedes) if num_sedes else None)
            )

        periodo_desde = date(anio, mes, 1)
        periodo_hasta = (
            hoy
            if (mes, anio) == (hoy.month, hoy.year)
            else date(anio, mes, calendar.monthrange(anio, mes)[1])
        )

        meta = {
            'calculado_en': fecha_corte,
            'timezone': settings.TIME_ZONE,
            'periodo': {
                'tipo': 'mes',
                'etiqueta': f'{anio:04d}-{mes:02d}',
                'desde': periodo_desde.isoformat(),
                'hasta': periodo_hasta.isoformat(),
            },
            'sede': {
                'alcance': alcance,
                'id': sede_id,
                'nombre': sede_nombre,
                'sedes_incluidas': num_sedes,
            },
            'universo': 'Alumnos activos por sede; morosidad y recaudación por alumno calculadas sobre cobrables (excluye becados)',
            'fuentes': ['multisede.Sede', 'secretaria.Alumno', 'cobranza.Mensualidad', 'cobranza.Pago'],
            'calidad': {
                'estado': 'ok',
                'advertencias': (
                    ['Modo sede única: incluye registros históricos sin sede asignada.']
                    if nota_datos_historicos else []
                ),
            },
        }

        return Response({
            'mes':          mes,
            'anio':         anio,
            'sedes':        resumen_sedes,
            'totales':      totales,
            'fecha_corte':  fecha_corte,
            'calculado_en': fecha_corte,
            'meta':         meta,
        })


# ─────────────────────────────────────────────
# DASHBOARD POR SEDE (detalle)
# ─────────────────────────────────────────────
class DashboardSedeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sede_id):
        from academico.models import Asistencia
        from cobranza.mora import annotate_en_mora

        tiene_acceso, _ = _verificar_acceso_sede(request.user, sede_id)
        if not tiene_acceso:
            return Response({'detail': 'No tiene acceso a esta sede.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            sede = Sede.objects.get(pk=sede_id)
        except Sede.DoesNotExist:
            return Response({'detail': 'Sede no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        ahora_local = timezone.localtime()
        hoy = ahora_local.date()
        fecha_corte = ahora_local.isoformat()
        mes, anio = _parse_mes_anio(request, hoy)

        # Determinar total de sedes activas para aplicar lógica de datos históricos
        total_sedes = Sede.objects.filter(activa=True).count()
        nota_datos_historicos = (total_sedes == 1)

        # Métricas generales y normalizadas (reutiliza el mismo cálculo canónico)
        metricas_sede = _calcular_metricas_sede(sede, total_sedes, mes, anio, hoy)
        alumnos_qs = _get_alumnos_de_sede(sede, total_sedes)

        # Últimos 5 pagos
        ultimos_pagos = _get_pagos_de_sede(sede, total_sedes).order_by('-fecha_pago')[:5]
        pagos_data = [
            {
                'id':          p.pk,
                'factura_id':  p.factura_id,
                'alumno':      f"{p.alumno.nombre} {p.alumno.apellido}",
                'monto_usd':   float(p.monto_usd),
                'metodo_pago': p.metodo_pago,
                'fecha_pago':  p.fecha_pago,
            }
            for p in ultimos_pagos
        ]

        # Alumnos por grado
        por_grado = (
            alumnos_qs
            .values('grado_seccion')
            .annotate(total=Count('id'))
            .order_by('grado_seccion')
        )

        # Detalle de hasta 20 morosos (el conteo real total ya viene en
        # `metricas_sede['morosos']`, sin truncar por el slice [:20]).
        morosos_detalle = list(
            annotate_en_mora(
                alumnos_qs.exclude(estatus_financiero='becado'), hoy=hoy
            )
            .filter(en_mora=True)
            .values('id', 'nombre', 'apellido', 'grado_seccion')[:20]
        )

        # Porcentaje de asistencia hoy — incluir asistencias de alumnos sin sede si corresponde
        if nota_datos_historicos:
            asistencia_filter = Q(alumno__sede=sede) | Q(alumno__sede__isnull=True)
        else:
            asistencia_filter = Q(alumno__sede=sede)
        asist_agg = Asistencia.objects.filter(asistencia_filter, fecha=hoy).aggregate(
            total=Count('id'),
            presentes=Count('id', filter=Q(presente=True)),
        )
        total_hoy = asist_agg['total'] or 0
        presentes_hoy = asist_agg['presentes'] or 0
        pct_asistencia = round((presentes_hoy / total_hoy * 100), 1) if total_hoy > 0 else None

        metricas_payload = {
            k: v for k, v in metricas_sede.items() if not k.startswith('_')
        }
        metricas_payload['porcentaje_asistencia_hoy'] = pct_asistencia

        periodo_desde = date(anio, mes, 1)
        periodo_hasta = (
            hoy
            if (mes, anio) == (hoy.month, hoy.year)
            else date(anio, mes, calendar.monthrange(anio, mes)[1])
        )

        meta = {
            'calculado_en': fecha_corte,
            'timezone': settings.TIME_ZONE,
            'periodo': {
                'tipo': 'mes',
                'etiqueta': f'{anio:04d}-{mes:02d}',
                'desde': periodo_desde.isoformat(),
                'hasta': periodo_hasta.isoformat(),
            },
            'sede': {
                'alcance': 'unica' if total_sedes == 1 else 'filtrada',
                'id': sede.id,
                'nombre': sede.nombre,
                'sedes_incluidas': 1,
            },
            'universo': 'Alumnos activos en la sede; morosidad y recaudación por alumno calculadas sobre cobrables (excluye becados)',
            'fuentes': ['multisede.Sede', 'secretaria.Alumno', 'cobranza.Mensualidad', 'cobranza.Pago', 'academico.Asistencia'],
            'calidad': {
                'estado': 'ok',
                'advertencias': (
                    ['Modo sede única: incluye registros históricos sin sede asignada.']
                    if nota_datos_historicos else []
                ),
            },
        }

        return Response({
            'mes':                   mes,
            'anio':                  anio,
            'sede':                  SedeSerializer(sede).data,
            'metricas':              metricas_payload,
            'ultimos_pagos':         pagos_data,
            'alumnos_por_grado':     list(por_grado),
            'morosos_detalle':       morosos_detalle,
            'nota_datos_historicos': nota_datos_historicos,
            'fecha_corte':           fecha_corte,
            'calculado_en':          fecha_corte,
            'meta':                  meta,
        })


# ─────────────────────────────────────────────
# ASIGNAR SEDE EN MASA A REGISTROS SIN SEDE
# ─────────────────────────────────────────────
class AsignarSedeExistenteView(APIView):
    """
    Asigna una sede a todos los registros (alumnos, pagos, materias) que tienen sede=null.
    Útil al configurar multi-sede por primera vez.
    Solo directivo_red o director.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if rol not in ('directivo_red', 'director'):
            return Response({'error': 'Sin permiso.'}, status=403)

        sede_id = request.data.get('sede_id')
        if not sede_id:
            return Response({'error': 'sede_id es requerido.'}, status=400)

        try:
            sede = Sede.objects.get(id=sede_id, activa=True)
        except Sede.DoesNotExist:
            return Response({'error': 'Sede no encontrada.'}, status=404)

        from secretaria.models import Alumno
        from cobranza.models import Pago
        from academico.models import Materia

        alumnos   = Alumno.todos.filter(sede__isnull=True).update(sede=sede)
        pagos     = Pago.objects.filter(sede__isnull=True).update(sede=sede)
        materias  = Materia.objects.filter(sede__isnull=True).update(sede=sede)

        return Response({
            'mensaje':              f'Registros asignados a {sede.nombre}.',
            'alumnos_actualizados': alumnos,
            'pagos_actualizados':   pagos,
            'materias_actualizadas': materias,
        })
