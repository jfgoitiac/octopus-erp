import hashlib
import logging
import os
import secrets
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from secretaria.models import Alumno
from cobranza.models import CuotaInscripcion, CuotaProyectoInversion, Mensualidad, Pago

from authentication.serializers import PerfilFotoSerializer

from pagos_comunes.comprobantes import validar_comprobante
from pagos_comunes.media_views import url_archivo_comprobante

from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.contrib.auth.tokens import default_token_generator

from .authentication import PortalJWTAuthentication
from .models import ComprobantePago, RepresentanteUser
from .serializers import (
    AlumnoDashboardSerializer,
    ComprobantePagoSerializer,
    MensualidadSerializer,
    ConsumoCantinaPortalSerializer,
    PagoHistorialSerializer,
    PortalConfirmarResetSerializer,
    PortalPerfilSerializer,
    PortalSolicitarResetSerializer,
    PortalTokenSerializer,
    PagoDeudaTarjetaPortalSerializer,
    RecargaTarjetaPortalSerializer,
    TarjetaCantinaPortalSerializer,
)

# Métodos de pago del portal que REQUIEREN número de referencia bancaria.
# El efectivo genera su propio identificador automáticamente.
_METODOS_CON_REFERENCIA_OBLIGATORIA = {
    'transferencia', 'pago_movil', 'punto_de_venta', 'zelle',
}

# ──────────────────────────────────────────────────────────────────────────────
# THROTTLE: limita intentos de login a 5 por minuto por IP
# ──────────────────────────────────────────────────────────────────────────────

class PortalLoginThrottle(AnonRateThrottle):
    rate = '5/min'
    scope = 'portal_login'


class PortalPasswordResetThrottle(AnonRateThrottle):
    # Mismo límite que el login: evita usar el endpoint para floodear de
    # emails a una cédula/correo ajena, o para tantear por fuerza bruta
    # qué cédulas tienen portal activo (aunque la respuesta ya sea genérica).
    rate = '5/min'
    scope = 'portal_password_reset'

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# COOKIE DEL REFRESH TOKEN DEL PORTAL
# Mismo patrón que authentication/cookie_views.py (REFRESH_COOKIE='refresh_token'
# del panel admin) pero con nombre y path propios para que la cookie del portal
# NUNCA viaje hacia rutas del panel administrativo (ni viceversa).
# ──────────────────────────────────────────────────────────────────────────────

PORTAL_REFRESH_COOKIE = 'portal_refresh_token'
PORTAL_REFRESH_COOKIE_PATH = '/api/portal/'


def _portal_cookie_settings():
    # AUTH_COOKIE_SECURE permite forzar False en producción sobre HTTP puro,
    # igual que en authentication/cookie_views.py::_cookie_settings().
    secure = getattr(settings, 'AUTH_COOKIE_SECURE', not settings.DEBUG)
    return {
        'httponly': True,
        'secure': secure,
        'samesite': 'Lax',
        'max_age': int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()),
        'path': PORTAL_REFRESH_COOKIE_PATH,
    }


# ──────────────────────────────────────────────────────────────────────────────
# HELPER: obtener representante del request autenticado
# ──────────────────────────────────────────────────────────────────────────────

def _get_representante(request):
    """
    Retorna el objeto Representante asociado al usuario autenticado del portal.
    Lanza una excepción si el vínculo no existe (no debería ocurrir si
    PortalJWTAuthentication está bien configurada).
    """
    return request.user.representante_portal.representante


# ──────────────────────────────────────────────────────────────────────────────
# LOGIN DEL PORTAL
# ──────────────────────────────────────────────────────────────────────────────

class PortalTokenView(APIView):
    """
    Endpoint de autenticación exclusivo para representantes.
    Acepta cédula o correo + contraseña y retorna tokens JWT separados
    de los tokens del panel administrativo.
    SEGURIDAD: protegido con throttle de 5 intentos/minuto por IP.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # login: no debe evaluar tokens previos del header
    throttle_classes = [PortalLoginThrottle]

    def post(self, request):
        serializer = PortalTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        tokens = serializer.validated_data['tokens']
        representante = serializer.validated_data['representante']

        # El refresh token viaja SOLO via cookie HttpOnly — nunca en el body
        # JSON — mismo patrón que CookieTokenObtainPairView del panel admin
        # (authentication/cookie_views.py). El access token se sigue
        # devolviendo en el body (vida corta, guardado en localStorage por
        # ahora — fuera de alcance de esta migración).
        response = Response({
            'access': tokens['access'],
            'representante_id': representante.id,
            'nombre': representante.nombre,
            'apellido': representante.apellido,
            'cedula': representante.cedula,
            'debe_cambiar_password': serializer.validated_data['debe_cambiar_password'],
        }, status=status.HTTP_200_OK)
        response.set_cookie(PORTAL_REFRESH_COOKIE, tokens['refresh'], **_portal_cookie_settings())
        return response


# ──────────────────────────────────────────────────────────────────────────────
# LOGOUT DEL PORTAL
# ──────────────────────────────────────────────────────────────────────────────

class PortalLogoutView(APIView):
    """
    Invalida (blacklist) el refresh token del portal y borra la cookie
    HttpOnly. Mismo patrón que authentication/views.py::LogoutView (panel
    admin), pero exclusivo del portal de representantes: usa la cookie
    PORTAL_REFRESH_COOKIE (nombre y path propios) en vez de la del admin.
    POST /api/portal/logout/
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        refresh = request.COOKIES.get(PORTAL_REFRESH_COOKIE)
        if refresh:
            try:
                RefreshToken(refresh).blacklist()
            except (TokenError, AttributeError):
                # Token ya inválido/expirado/malformado o ya en blacklist:
                # no es un error para el usuario, igual se cierra la sesión.
                pass

        response = Response({'mensaje': 'Sesión cerrada correctamente.'}, status=status.HTTP_200_OK)
        response.delete_cookie(PORTAL_REFRESH_COOKIE, path=PORTAL_REFRESH_COOKIE_PATH)
        return response


# ──────────────────────────────────────────────────────────────────────────────
# RECUPERACIÓN DE CONTRASEÑA (self-service — el representante no depende de
# que un admin le resetee la clave a mano desde el panel)
# ──────────────────────────────────────────────────────────────────────────────

# Mensaje único para ambos casos (cédula/correo existe o no) — evita username
# enumeration, mismo criterio que PortalTokenSerializer._ERROR_GENERICO.
_MENSAJE_RESET_SOLICITADO = (
    'Si la cédula o correo corresponde a una cuenta del portal, se envió un '
    'enlace de recuperación al correo registrado.'
)


class PortalSolicitarResetView(APIView):
    """
    POST /api/portal/reset-password/solicitar/ — { cedula_o_email }
    Envía (si corresponde) un email con un link de un solo uso para
    restablecer la contraseña. La respuesta HTTP es idéntica exista o no
    la cuenta, para no filtrar qué cédulas tienen portal activo.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [PortalPasswordResetThrottle]

    def post(self, request):
        serializer = PortalSolicitarResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        representante = serializer.validated_data['representante']

        if representante and representante.correo:
            rep_user = representante.portal_user
            uid = urlsafe_base64_encode(force_bytes(rep_user.pk))
            token = default_token_generator.make_token(rep_user.user)
            from notificaciones.services import notificar_reset_password_portal
            notificar_reset_password_portal(representante, uid, token)
            logger.info(f'Solicitud de reset de password enviada para representante {representante.cedula}.')

        return Response({'mensaje': _MENSAJE_RESET_SOLICITADO}, status=status.HTTP_200_OK)


class PortalConfirmarResetView(APIView):
    """
    POST /api/portal/reset-password/confirmar/ — { uid, token, contrasena_nueva, confirmar }
    Aplica la nueva contraseña si el uid/token del link son válidos y no expiraron.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [PortalPasswordResetThrottle]

    def post(self, request):
        serializer = PortalConfirmarResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rep_user = serializer.validated_data['rep_user']

        rep_user.user.set_password(serializer.validated_data['contrasena_nueva'])
        rep_user.user.save()
        if rep_user.debe_cambiar_password:
            rep_user.debe_cambiar_password = False
            rep_user.save(update_fields=['debe_cambiar_password'])

        logger.info(f'Representante {rep_user.representante.cedula} restableció su contraseña vía link de recuperación.')
        return Response({'mensaje': 'Contraseña actualizada. Ya puedes iniciar sesión.'}, status=status.HTTP_200_OK)


# ──────────────────────────────────────────────────────────────────────────────
# DASHBOARD DEL REPRESENTANTE
# ──────────────────────────────────────────────────────────────────────────────

class PortalDashboardView(APIView):
    """
    Dashboard principal del portal.
    Retorna datos del representante, lista de alumnos y resumen financiero.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from cobranza.models import CuotaSolvencia
        from cobranza.mora import (
            annotate_en_mora, estatus_financiero_actual, fecha_vencimiento_mensualidad,
        )

        representante = _get_representante(request)
        ahora_local = timezone.localtime()
        # Estatus EN VIVO (criterio canónico) para que el portal coincida con
        # los módulos de alumnos y morosos sin esperar la corrida nocturna.
        alumnos = list(annotate_en_mora(Alumno.objects.filter(
            representante=representante, activo=True
        ).select_related('sede')))
        for a in alumnos:
            a.estatus_financiero = estatus_financiero_actual(a)

        hoy = timezone.localdate()

        # Una sola query para las mensualidades pendientes de todos los alumnos
        # (antes: 2 queries de Mensualidad por alumno, N+1 con varios hijos).
        # El orden ('anio', 'mes') coincide con Meta.ordering de Mensualidad,
        # así que al agrupar por alumno cada lista queda cronológica.
        pendientes_por_alumno = defaultdict(list)
        # select_related('alumno'): fecha_vencimiento_mensualidad lee el
        # dia_limite_pago del alumno en cuotas antiguas sin fecha congelada.
        mensualidades_pendientes = list(Mensualidad.objects.filter(
            alumno__in=alumnos, pagado=False
        ).select_related('alumno').prefetch_related(
            'lineas_recargo', 'lineas_descuento'
        ).order_by('anio', 'mes'))
        for m in mensualidades_pendientes:
            pendientes_por_alumno[m.alumno_id].append(m)

        # Cuotas de inscripción pendientes de todos los alumnos (una sola query,
        # igual que con las mensualidades más arriba).
        inscripcion_por_alumno = defaultdict(list)
        for c in CuotaInscripcion.objects.filter(alumno__in=alumnos, pagado=False):
            inscripcion_por_alumno[c.alumno_id].append(c)

        # Cuotas de solvencia: mismo criterio que cobranza/mora.py (impagas con
        # monto > 0), para que el portal muestre lo mismo que cobra WhatsApp.
        solvencia_por_alumno = defaultdict(list)
        for c in CuotaSolvencia.objects.filter(alumno__in=alumnos, pagado=False, monto_usd__gt=0):
            solvencia_por_alumno[c.alumno_id].append(c)

        # Cargos especiales (Proyecto de Inversión y otros): cuota por
        # REPRESENTANTE (no por alumno), se cobra una sola vez por período
        # aunque tenga varios hijos inscritos (ver
        # cobranza/models.py::CuotaProyectoInversion).
        proyectos_inversion = list(
            CuotaProyectoInversion.objects.filter(
                representante=representante, pagado=False
            ).select_related('tipo_concepto')
        )

        # Calcular resumen financiero consolidado de todos los alumnos
        total_deuda_usd = Decimal('0.00')
        deuda_vencida_mensualidades_usd = Decimal('0.00')
        deuda_por_vencer_usd = Decimal('0.00')
        total_inscripcion_usd = Decimal('0.00')
        total_solvencia_usd = Decimal('0.00')
        total_proyecto_inversion_usd = Decimal('0.00')
        monto_total_por_mensualidad = {}
        mensualidades_vencidas = []
        proximos_vencimientos = []
        otros_conceptos_pendientes = []

        # Compartida entre todas las mensualidades de todos los alumnos para
        # que MensualidadSerializer resuelva la regla de recargo una sola vez
        # por request (a lo sumo 1 query), no una por mensualidad (N+1, ver
        # PortalDashboardNPlusOneTest).
        from cobranza.recargos import precargar_contexto_recargos
        cache_reglas_recargo = precargar_contexto_recargos(mensualidades_pendientes)

        # Subtotal de deuda por hijo: el total de arriba es la suma de todos
        # los hijos; esto le permite al portal mostrar cuánto debe cada uno.
        deuda_por_alumno = []

        for alumno in alumnos:
            deuda_alumno_antes = total_deuda_usd
            pendientes = pendientes_por_alumno.get(alumno.id, [])

            # Vencida = su fecha de vencimiento real ya llegó (mismo criterio
            # que morosos y el cobro por WhatsApp, ver cobranza/mora.py). La
            # cuota del mes que todavía no vence va a próximos vencimientos.
            vencidas = [m for m in pendientes if fecha_vencimiento_mensualidad(m) <= hoy]

            # Cuotas sin pagar que aún no vencen (se acumula el total por vencer
            # y se exponen las próximas 2 en proximos_vencimientos).
            todas_futuras = [m for m in pendientes if fecha_vencimiento_mensualidad(m) > hoy]
            for m in todas_futuras:
                deuda_por_vencer_usd += max(
                    Decimal('0.00'),
                    (m.monto_usd or Decimal('0.00')) - (m.monto_pagado or Decimal('0.00')),
                )
            futuras = todas_futuras[:2]

            serializer_context = {'cache_reglas': cache_reglas_recargo}
            vencidas_data = MensualidadSerializer(vencidas, many=True, context=serializer_context).data
            futuras_data = MensualidadSerializer(futuras, many=True, context=serializer_context).data

            # Acumular datos enriquecidos con nombre del alumno
            alumno_nombre = f"{alumno.nombre} {alumno.apellido}"
            for item in vencidas_data:
                item['alumno_nombre'] = alumno_nombre
                item['alumno_id'] = alumno.id
                # monto_total parte del saldo real (monto_usd - monto_pagado)
                # e incluye el recargo/descuento prospectivo (ver
                # MensualidadSerializer.get_monto_total), para que el resumen
                # financiero del portal coincida con lo que se cobraría en caja.
                monto_item = Decimal(str(item['monto_total']))
                total_deuda_usd += monto_item
                deuda_vencida_mensualidades_usd += monto_item
                monto_total_por_mensualidad[item['id']] = monto_item
            for item in futuras_data:
                item['alumno_nombre'] = alumno_nombre
                item['alumno_id'] = alumno.id

            mensualidades_vencidas.extend(vencidas_data)
            proximos_vencimientos.extend(futuras_data)

            # Cuota de inscripción: no tiene fecha límite propia, se considera
            # vencida desde que se genera (mismo criterio que cobranza/mora.py).
            for c in inscripcion_por_alumno.get(alumno.id, []):
                saldo_inscripcion = max(Decimal('0.00'), c.saldo)
                total_deuda_usd += saldo_inscripcion
                total_inscripcion_usd += saldo_inscripcion
                otros_conceptos_pendientes.append({
                    'id': c.id,
                    'tipo': 'inscripcion',
                    'concepto': f'Inscripción {c.periodo_escolar}',
                    'periodo_escolar': c.periodo_escolar,
                    # Saldo pendiente (no el monto bruto): tras un abono
                    # parcial el representante debe ver lo que aún falta.
                    'monto_usd': str(saldo_inscripcion),
                    'alumno_nombre': alumno_nombre,
                    'alumno_id': alumno.id,
                })

            # Cuota de solvencia: tampoco tiene fecha límite propia.
            for c in solvencia_por_alumno.get(alumno.id, []):
                saldo = max(Decimal('0.00'), c.monto_usd - c.monto_pagado)
                total_deuda_usd += saldo
                total_solvencia_usd += saldo
                otros_conceptos_pendientes.append({
                    'id': c.id,
                    'tipo': 'solvencia',
                    'concepto': c.concepto or f'Solvencia {c.periodo_escolar}',
                    'periodo_escolar': c.periodo_escolar,
                    'monto_usd': str(saldo),
                    'alumno_nombre': alumno_nombre,
                    'alumno_id': alumno.id,
                })

            deuda_por_alumno.append({
                'alumno_id': alumno.id,
                'alumno_nombre': alumno_nombre,
                'deuda_usd': float((total_deuda_usd - deuda_alumno_antes).quantize(Decimal('0.01'))),
            })

        # El proyecto de inversión se cobra una sola vez por representante,
        # aunque tenga varios hijos: se agrega una sola vez al total.
        # Se suma el saldo (no el monto bruto), igual que inscripción y que el
        # cobro por WhatsApp: tras un abono parcial solo se debe lo que falta.
        for p in proyectos_inversion:
            saldo = max(Decimal('0.00'), p.monto_usd - p.monto_pagado)
            total_deuda_usd += saldo
            total_proyecto_inversion_usd += saldo
            otros_conceptos_pendientes.append({
                'id': p.id,
                'tipo': 'proyecto_inversion',
                'concepto': f'{p.tipo_concepto.nombre} {p.periodo_escolar}',
                'periodo_escolar': p.periodo_escolar,
                'monto_usd': str(saldo),
                'alumno_nombre': None,
                'alumno_id': None,
            })

        from cobranza.saldos_recargos_convenio import items_penalidades_convenio
        penalidades = items_penalidades_convenio(
            representante_ids=[representante.id], hoy=hoy,
        )
        total_penalidades = sum((p['monto_usd'] for p in penalidades), Decimal('0.00'))
        total_deuda_usd += total_penalidades
        for detalle in deuda_por_alumno:
            importe = sum((p['monto_usd'] for p in penalidades
                           if p['alumno_id'] == detalle['alumno_id']), Decimal('0.00'))
            detalle['penalidades_convenio_usd'] = str(importe)
            detalle['deuda_usd'] = float(
                (Decimal(str(detalle['deuda_usd'])) + importe).quantize(Decimal('0.01'))
            )

        ids_detallados = {d['alumno_id'] for d in deuda_por_alumno}
        for alumno_id in {p['alumno_id'] for p in penalidades} - ids_detallados:
            cargos = [p for p in penalidades if p['alumno_id'] == alumno_id]
            importe = sum((p['monto_usd'] for p in cargos), Decimal('0.00'))
            deuda_por_alumno.append({
                'alumno_id': alumno_id, 'alumno_nombre': cargos[0]['alumno_nombre'],
                'deuda_usd': float(importe.quantize(Decimal('0.01'))),
                'penalidades_convenio_usd': str(importe),
            })

        # Comprobantes en revisión: se reportan explícitamente sin descontarlos
        # del saldo familiar hasta que administración los apruebe.
        comprobantes_pendientes = list(
            ComprobantePago.objects.filter(
                Q(mensualidad__alumno__representante=representante)
                | Q(mensualidades__alumno__representante=representante),
                estatus='pendiente',
            ).distinct().select_related('mensualidad').prefetch_related('mensualidades')
        )
        mensualidades_en_revision_vistas = set()
        monto_comprobantes_pendientes = Decimal('0.00')
        for comp in comprobantes_pendientes:
            for m in comp.mensualidades_incluidas():
                if m.id in mensualidades_en_revision_vistas:
                    continue
                mensualidades_en_revision_vistas.add(m.id)
                if m.id in monto_total_por_mensualidad:
                    monto_comprobantes_pendientes += monto_total_por_mensualidad[m.id]
                else:
                    monto_comprobantes_pendientes += max(
                        Decimal('0.00'),
                        (m.monto_usd or Decimal('0.00')) - (m.monto_pagado or Decimal('0.00')),
                    )

        comprobantes_pendientes_resumen = {
            'cantidad': len(comprobantes_pendientes),
            'monto_total_usd': float(monto_comprobantes_pendientes.quantize(Decimal('0.01'))),
            'afecta_saldo': False,
            'nota': (
                'Los comprobantes en revisión aún no se descuentan del saldo '
                'hasta ser aprobados por administración.'
            ),
        }

        cuotas_especiales_usd = (
            total_inscripcion_usd
            + total_solvencia_usd
            + total_proyecto_inversion_usd
            + total_penalidades
        )
        composicion_saldo_familiar = {
            'deuda_vencida_usd': float(deuda_vencida_mensualidades_usd.quantize(Decimal('0.01'))),
            'deuda_por_vencer_usd': float(deuda_por_vencer_usd.quantize(Decimal('0.01'))),
            'cuotas_especiales_usd': float(cuotas_especiales_usd.quantize(Decimal('0.01'))),
            'cuotas_especiales_detalle': {
                'inscripcion_usd': float(total_inscripcion_usd.quantize(Decimal('0.01'))),
                'solvencia_usd': float(total_solvencia_usd.quantize(Decimal('0.01'))),
                'proyecto_inversion_usd': float(total_proyecto_inversion_usd.quantize(Decimal('0.01'))),
                'penalidades_convenio_usd': float(total_penalidades.quantize(Decimal('0.01'))),
            },
            'total_saldo_familiar_usd': float(total_deuda_usd.quantize(Decimal('0.01'))),
        }

        # Tasa BCV vigente (la misma que usa caja al cobrar): el portal muestra
        # los montos como REF. en dólares y su equivalente en bolívares.
        from cobranza.models import TasaCambio
        tasa = TasaCambio.objects.order_by('-fecha').first()
        tasa_bcv_obj = {
            'valor': str(tasa.valor_bs),
            'fecha': tasa.fecha.isoformat(),
        } if tasa else None
        tasa_bcv_valor = float(tasa.valor_bs) if tasa else None
        tasa_bcv_fecha = tasa.fecha.isoformat() if tasa else None
        saldo_familiar_ves = (
            float((total_deuda_usd * tasa.valor_bs).quantize(Decimal('0.01')))
            if tasa else None
        )

        # Últimas 3 operaciones de pago confirmadas de todos los alumnos del
        # representante (consolidadas por operacion_uuid para no duplicar pagos mixtos).
        from cobranza.deudas import operaciones_principales_qs, resumenes_operaciones_pagos
        ultimos_pagos = list(
            operaciones_principales_qs(
                Pago.objects.filter(
                    alumno__representante=representante,
                    alumno__activo=True,
                    estatus='completado',
                )
            ).order_by('-fecha_pago', '-id')[:3]
        )
        resumenes_ultimos = resumenes_operaciones_pagos(ultimos_pagos)

        sedes_map = {}
        for a in alumnos:
            if a.sede_id is not None and a.sede is not None:
                sedes_map[a.sede_id] = a.sede.nombre
        num_sedes = len(sedes_map)
        if num_sedes == 1:
            sede_id, sede_nombre = next(iter(sedes_map.items()))
            sede_alcance = 'unica'
        elif num_sedes > 1:
            sede_id, sede_nombre = None, None
            sede_alcance = 'filtrada'
        else:
            sede_id, sede_nombre = None, None
            sede_alcance = 'unica'

        advertencias = []
        if tasa is None:
            advertencias.append('No hay tasa BCV registrada; saldo_familiar_ves no disponible.')

        meta = {
            'calculado_en': ahora_local.isoformat(),
            'timezone': settings.TIME_ZONE,
            'periodo': {
                'tipo': 'corte_actual',
                'etiqueta': hoy.strftime('%Y-%m-%d'),
                'desde': None,
                'hasta': hoy.isoformat(),
            },
            'sede': {
                'alcance': sede_alcance,
                'id': sede_id,
                'nombre': sede_nombre,
                'sedes_incluidas': num_sedes,
            },
            'universo': 'Alumnos activos vinculados al representante autenticado',
            'fuentes': [
                'portal.ComprobantePago',
                'cobranza.Mensualidad',
                'cobranza.TasaBCV',
                'secretaria.Alumno',
            ],
            'calidad': {
                'estado': 'ok' if not advertencias else 'con_advertencias',
                'advertencias': advertencias,
            },
        }

        response = Response({
            'representante': {
                'nombre': representante.nombre,
                'apellido': representante.apellido,
                'cedula': representante.cedula,
                'correo': representante.correo,
                'telefono': representante.telefono,
            },
            'alumnos': AlumnoDashboardSerializer(alumnos, many=True).data,
            'resumen_financiero': {
                'total_deuda_usd': float(total_deuda_usd.quantize(Decimal('0.01'))),
                'total_penalidades_convenio_usd': str(total_penalidades),
                'penalidades_convenio': penalidades,
                'deuda_por_alumno': deuda_por_alumno,
                'tasa_bcv': tasa_bcv_obj,
                'tasa_bcv_fecha': tasa_bcv_fecha,
                'saldo_familiar_ves': saldo_familiar_ves,
                'comprobantes_pendientes_resumen': comprobantes_pendientes_resumen,
                'composicion_saldo_familiar': composicion_saldo_familiar,
                'mensualidades_vencidas': mensualidades_vencidas,
                'proximos_vencimientos': proximos_vencimientos,
                'otros_conceptos_pendientes': otros_conceptos_pendientes,
            },
            'tasa_bcv': tasa_bcv_valor,
            'tasa_bcv_fecha': tasa_bcv_fecha,
            'saldo_familiar_ves': saldo_familiar_ves,
            'comprobantes_pendientes_resumen': comprobantes_pendientes_resumen,
            'composicion_saldo_familiar': composicion_saldo_familiar,
            'ultimos_pagos': PagoHistorialSerializer(
                ultimos_pagos, many=True,
                context={'resumenes_operacion': resumenes_ultimos},
            ).data,
            'calculado_en': ahora_local.isoformat(),
            'meta': meta,
        })
        response['Cache-Control'] = 'no-store'
        return response


# ──────────────────────────────────────────────────────────────────────────────
# HISTORIAL DE PAGOS
# ──────────────────────────────────────────────────────────────────────────────

class PortalHistorialPagosView(APIView):
    """
    Historial de pagos de un alumno específico del representante autenticado.
    Soporta paginación mediante query params: page, page_size (máx. 50).
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        representante = _get_representante(request)

        alumno_id = request.query_params.get('alumno_id')
        if not alumno_id:
            return Response(
                {'error': 'El parámetro alumno_id es requerido.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verificar que el alumno pertenece al representante autenticado
        try:
            alumno = Alumno.objects.get(
                id=alumno_id,
                representante=representante,
                activo=True
            )
        except Alumno.DoesNotExist:
            return Response(
                {'error': 'Alumno no encontrado o no pertenece a este representante.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Paginación
        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 10))))
        except (ValueError, TypeError):
            page, page_size = 1, 10

        from cobranza.deudas import operaciones_principales_qs, resumenes_operaciones_pagos
        from cobranza.services import pagos_de_alumno
        # Incluye pagos donde el alumno fue el titular de la transacción y
        # también aquellos donde fue uno de los hermanos cuya deuda se saldó
        # en una operación conjunta (ver cobranza/services.py::pagos_de_alumno).
        # Se consolida por operacion_uuid para que pagos mixtos se muestren
        # como una única operación con su monto total real.
        pagos_qs = operaciones_principales_qs(pagos_de_alumno(alumno)).order_by('-fecha_pago', '-id')
        total = pagos_qs.count()
        offset = (page - 1) * page_size
        pagos_pagina = list(pagos_qs[offset:offset + page_size])
        resumenes = resumenes_operaciones_pagos(pagos_pagina)

        return Response({
            'alumno': f"{alumno.nombre} {alumno.apellido}",
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': max(1, (total + page_size - 1) // page_size),
            'results': PagoHistorialSerializer(
                pagos_pagina, many=True,
                context={'resumenes_operacion': resumenes},
            ).data,
        })


def _pago_confirmado_del_representante(representante, pago_id):
    """Pago 'completado' en el que participó algún alumno del representante
    (titular o hermano de una operación conjunta), o None si no existe o no
    le pertenece."""
    from django.db.models import Q
    return Pago.objects.filter(
        Q(alumno__representante=representante)
        | Q(mensualidades_pagadas__alumno__representante=representante)
        | Q(cuotas_inscripcion_pagadas__alumno__representante=representante)
        | Q(cuotas_solvencia_pagadas__alumno__representante=representante)
    ).distinct().filter(id=pago_id, estatus='completado').first()


class PortalReciboPagoView(APIView):
    """
    GET /api/portal/recibo/<pago_id>/
    Descarga el recibo de cobranza en PDF de un pago confirmado del
    representante autenticado. Usa el motor único del recibo
    (cobranza.recibo_cobranza): es el mismo documento, con el mismo N° de
    recibo, que imprime el panel al cobrar y el que llega por correo.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pago_id):
        from django.http import FileResponse
        from cobranza.recibo_cobranza import generar_pdf_recibo, nombre_archivo_recibo

        representante = _get_representante(request)
        pago = _pago_confirmado_del_representante(representante, pago_id)
        if pago is None:
            return Response(
                {'error': 'Pago no encontrado, no está confirmado, o no pertenece a sus alumnos.'},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            pdf_buffer = generar_pdf_recibo(pago)
        except Exception as e:
            logger.error(f'Error generando PDF de recibo {pago_id} (portal): {e}')
            return Response(
                {'error': 'No se pudo generar el recibo PDF.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        return FileResponse(
            pdf_buffer,
            as_attachment=True,
            filename=nombre_archivo_recibo(pago),
            content_type='application/pdf'
        )


# ──────────────────────────────────────────────────────────────────────────────
# SUBIDA DE COMPROBANTE DE PAGO
# ──────────────────────────────────────────────────────────────────────────────

class PortalComprobantePagoView(APIView):
    """
    Permite al representante subir un comprobante de transferencia o depósito
    para una o varias mensualidades vencidas. El personal administrativo revisará
    y aprobará o rechazará el comprobante desde el panel interno.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    MAX_MENSUALIDADES = 24

    def post(self, request):
        representante = _get_representante(request)

        # El representante SOLO envía el archivo y las mensualidades. Referencia,
        # método y banco los llena el revisor al aprobar; si un cliente viejo
        # los manda se ignoran (y el antifraude de referencia se hace allá).
        valores_ids = (
            request.data.getlist('mensualidad_ids')
            if hasattr(request.data, 'getlist') else request.data.get('mensualidad_ids', [])
        )
        if not valores_ids:
            # Compatibilidad con clientes anteriores que enviaban una sola.
            mensualidad_id = request.data.get('mensualidad_id')
            valores_ids = [mensualidad_id] if mensualidad_id else []
        elif not isinstance(valores_ids, (list, tuple)):
            valores_ids = [valores_ids]

        try:
            mensualidad_ids = list(dict.fromkeys(int(valor) for valor in valores_ids))
        except (TypeError, ValueError):
            return Response(
                {'error': 'La selección de mensualidades no es válida.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if not mensualidad_ids:
            return Response(
                {'error': 'Selecciona al menos una mensualidad vencida.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(mensualidad_ids) > self.MAX_MENSUALIDADES:
            return Response(
                {'error': f'Puedes incluir hasta {self.MAX_MENSUALIDADES} mensualidades por comprobante.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        archivo = request.FILES.get('archivo')
        if not archivo:
            return Response(
                {'error': 'Debe adjuntar un archivo de comprobante.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verificar que todas las mensualidades pertenecen al representante,
        # siguen impagas y ya vencieron. La regla se aplica en servidor para
        # que no pueda burlarse manipulando el frontend.
        # Se hace ANTES de cualquier validación de campos (ej. referencia
        # obligatoria) para que un intento sobre una mensualidad ajena
        # devuelva 404 (IDOR) sin importar qué otros campos falten en el
        # payload — mismo criterio que el resto del portal (ver
        # PortalHistorialPagosView). Antes vivía después del chequeo de
        # referencia y un intento sobre una mensualidad ajena sin referencia
        # devolvía 400 en vez de 404, filtrando por accidente el requisito
        # de validación de un objeto al que el representante no debería ni
        # poder consultar.
        mensualidades = list(
            Mensualidad.objects.select_related('alumno__representante').filter(
                id__in=mensualidad_ids,
                alumno__representante=representante,
                alumno__activo=True,
                pagado=False,
            )
        )
        if len(mensualidades) != len(mensualidad_ids):
            return Response(
                {'error': 'Una o más mensualidades no existen, ya fueron pagadas o no pertenecen a tus estudiantes.'},
                status=status.HTTP_404_NOT_FOUND
            )

        from cobranza.mora import fecha_vencimiento_mensualidad
        hoy = timezone.localdate()
        no_vencidas = [
            mensualidad for mensualidad in mensualidades
            if fecha_vencimiento_mensualidad(mensualidad) > hoy
        ]
        if no_vencidas:
            return Response(
                {'error': 'Solo puedes reportar pagos de mensualidades vencidas.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mensualidades.sort(key=lambda mensualidad: (
            fecha_vencimiento_mensualidad(mensualidad),
            mensualidad.alumno_id,
            mensualidad.id,
        ))
        mensualidad_ancla = mensualidades[0]

        # --- ANTIFRAUDE 2: bloquear múltiples comprobantes pendientes por mensualidad ---
        comprobante_pendiente = ComprobantePago.objects.filter(
            Q(mensualidad__in=mensualidades) | Q(mensualidades__in=mensualidades),
            estatus='pendiente',
        ).distinct().first()
        if comprobante_pendiente:
            return Response(
                {
                    'error': (
                        'Una de las mensualidades seleccionadas ya tiene un comprobante en revisión '
                        f'(#{comprobante_pendiente.id}, enviado el '
                        f'{comprobante_pendiente.fecha_subida.strftime("%d/%m/%Y %H:%M")}). '
                        'Espere la respuesta del equipo de cobranza antes de enviar otro.'
                    )
                },
                status=status.HTTP_409_CONFLICT
            )

        # Validar tamaño, extensión, content-type y magic bytes (pagos_comunes.comprobantes)
        error_comprobante = validar_comprobante(archivo)
        if error_comprobante:
            return Response({'error': error_comprobante}, status=status.HTTP_400_BAD_REQUEST)

        # --- ANTIFRAUDE 3: hash SHA-256 del archivo para detectar duplicados exactos ---
        archivo.seek(0)
        hash_sha256 = hashlib.sha256(archivo.read()).hexdigest()
        archivo.seek(0)

        comprobante_mismo_hash = ComprobantePago.objects.filter(
            hash_archivo=hash_sha256,
            estatus__in=['pendiente', 'aprobado'],
        ).first()
        if comprobante_mismo_hash:
            return Response(
                {
                    'error': (
                        'Este archivo ya fue enviado anteriormente '
                        f'(comprobante #{comprobante_mismo_hash.id}, '
                        f'mensualidad: {comprobante_mismo_hash.mensualidad.get_mes_display()} '
                        f'{comprobante_mismo_hash.mensualidad.anio}). '
                        'No puede presentar el mismo comprobante para mensualidades distintas.'
                    )
                },
                status=status.HTTP_409_CONFLICT
            )

        # Obtener IP del cliente
        ip_cliente = (
            request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
            or request.META.get('REMOTE_ADDR', '')
        )

        with transaction.atomic():
            comprobante = ComprobantePago.objects.create(
                mensualidad=mensualidad_ancla,
                archivo=archivo,
                hash_archivo=hash_sha256,
                subido_por_ip=ip_cliente,
            )
            comprobante.mensualidades.set(mensualidades)

        # Notificar al equipo de cobranza de forma asíncrona
        try:
            from .tasks import notificar_comprobante_subido
            notificar_comprobante_subido.delay(comprobante.id)
        except Exception as e:
            logger.warning(f'No se pudo encolar notificación de comprobante: {e}')

        logger.info(
            "Comprobante #%s subido por representante %s para mensualidades %s (hash=%s…)",
            comprobante.id, representante.cedula, mensualidad_ids, hash_sha256[:12],
        )

        return Response(
            ComprobantePagoSerializer(comprobante).data,
            status=status.HTTP_201_CREATED
        )

    def get(self, request):
        """
        Consulta el estado de los comprobantes del representante autenticado.
        Permite filtrar por alumno_id o mensualidad_id.
        """
        representante = _get_representante(request)

        comprobantes_qs = ComprobantePago.objects.filter(
            mensualidad__alumno__representante=representante
        ).select_related('mensualidad__alumno', 'pago').prefetch_related('mensualidades__alumno')

        alumno_id = request.query_params.get('alumno_id')
        if alumno_id:
            comprobantes_qs = comprobantes_qs.filter(
                Q(mensualidad__alumno_id=alumno_id) | Q(mensualidades__alumno_id=alumno_id)
            ).distinct()

        response = Response(
            ComprobantePagoSerializer(comprobantes_qs, many=True).data
        )
        response['Cache-Control'] = 'no-store'
        return response

# ──────────────────────────────────────────────────────────────────────────────
# CANTINA — SALDO, HISTORIAL DE CONSUMO Y RECARGA DE TARJETA PREPAGO
# (Fase 3 del portal — cantina.md §5.6/§7.5. El portal solo lee cantina.models
#  y crea RecargaTarjeta en 'pendiente' — nunca acredita saldo directamente,
#  eso solo ocurre cuando cantina aprueba la recarga, fuera de este módulo.)
# ──────────────────────────────────────────────────────────────────────────────

# Métodos de pago que el portal ofrece para recargar la tarjeta de cantina.
# "efectivo" (USD) y "tarjeta_prepago" quedan excluidos deliberadamente: el
# representante que quiere pagar en efectivo lo hace presencialmente en la
# cantina (RecargarTarjetaCajeroView, fuera de este módulo), no por la app.
_METODOS_RECARGA_CANTINA_PORTAL = {'transferencia', 'pago_movil', 'zelle', 'efectivo_ves'}
# Solo transferencia/pago_movil piden a qué cuenta del colegio se transfirió.
_METODOS_RECARGA_CON_BANCO_RECEPTOR = {'transferencia', 'pago_movil'}
# efectivo_ves no tiene rastro bancario que referenciar (se entrega físicamente).
_METODOS_RECARGA_CON_REFERENCIA_OBLIGATORIA = {'transferencia', 'pago_movil', 'zelle'}
_METODOS_RECARGA_CON_COMPROBANTE_OBLIGATORIO = {'transferencia', 'pago_movil', 'zelle'}


class PortalSaldoTarjetaView(APIView):
    """
    GET /api/portal/cantina/saldo/
    Devuelve, para cada alumno activo del representante autenticado, el
    estado de su tarjeta de cantina. Un alumno sin tarjeta asignada aparece
    con tiene_tarjeta=False (nunca se omite ni se responde con error).
    Soporta ?alumno_id= para pedir solo uno (debe pertenecer al representante).
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        representante = _get_representante(request)
        alumnos_qs = Alumno.objects.filter(
            representante=representante, activo=True
        ).select_related('tarjeta_cantina')

        alumno_id = request.query_params.get('alumno_id')
        if alumno_id:
            try:
                alumnos_qs = alumnos_qs.filter(id=alumno_id)
                encontrado = alumnos_qs.exists()
            except (ValueError, TypeError):
                encontrado = False
            if not encontrado:
                return Response(
                    {'error': 'Alumno no encontrado o no pertenece a este representante.'},
                    status=status.HTTP_404_NOT_FOUND
                )

        hoy = date.today()
        resultados = []
        for alumno in alumnos_qs:
            # getattr con default funciona porque el descriptor reverso de un
            # OneToOneField levanta una excepción que también es AttributeError
            # cuando no existe la fila relacionada (TarjetaPrepago.alumno).
            tarjeta = getattr(alumno, 'tarjeta_cantina', None)
            alumno_nombre = f'{alumno.nombre} {alumno.apellido}'

            if tarjeta is None:
                resultados.append({
                    'alumno_id': alumno.id,
                    'alumno_nombre': alumno_nombre,
                    'grado_seccion': alumno.grado_seccion,
                    'tiene_tarjeta': False,
                    'tarjeta_id': None,
                    'saldo': None,
                    'estado': None,
                    'estado_display': None,
                    'limite_credito': None,
                    'en_negativo': False,
                    'saldo_negativo_desde': None,
                    'dias_en_negativo': 0,
                })
                continue

            dias_negativo = (hoy - tarjeta.saldo_negativo_desde).days if tarjeta.saldo_negativo_desde else 0
            resultados.append({
                'alumno_id': alumno.id,
                'alumno_nombre': alumno_nombre,
                'grado_seccion': alumno.grado_seccion,
                'tiene_tarjeta': True,
                'tarjeta_id': tarjeta.id,
                'saldo': str(tarjeta.saldo),
                'estado': tarjeta.estado,
                'estado_display': tarjeta.get_estado_display(),
                'limite_credito': str(tarjeta.limite_credito),
                'en_negativo': tarjeta.saldo < 0,
                'saldo_negativo_desde': tarjeta.saldo_negativo_desde,
                'dias_en_negativo': dias_negativo,
            })

        return Response(TarjetaCantinaPortalSerializer(resultados, many=True).data)


class PortalConsumosCantinaView(APIView):
    """
    GET /api/portal/cantina/consumos/?alumno_id=X&page=&page_size=
    Estado de cuenta de consumos de un alumno del representante autenticado:
    sus compras de cantina/librería con el detalle de productos.
    Parte de VentaCantina y no de MovimientoTarjeta para incluir también las
    compras que no mueven la tarjeta (efectivo, banco o cargo a cuenta).
    Las ventas anuladas se listan marcadas, pero no suman en los totales.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from django.db.models import Sum
        from django.utils import timezone
        from cantina.models import VentaCantina

        representante = _get_representante(request)

        alumno_id = request.query_params.get('alumno_id')
        if not alumno_id:
            return Response(
                {'error': 'El parámetro alumno_id es requerido.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            alumno = Alumno.objects.get(id=alumno_id, representante=representante, activo=True)
        except (Alumno.DoesNotExist, ValueError, TypeError):
            return Response(
                {'error': 'Alumno no encontrado o no pertenece a este representante.'},
                status=status.HTTP_404_NOT_FOUND
            )

        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 10))))
        except (ValueError, TypeError):
            page, page_size = 1, 10

        ventas_qs = VentaCantina.objects.filter(alumno=alumno)
        completadas = ventas_qs.filter(estado='completada')
        hoy = timezone.localdate()
        total_mes = completadas.filter(
            creado_en__year=hoy.year, creado_en__month=hoy.month
        ).aggregate(total=Sum('total_usd'))['total']
        total_consumido = completadas.aggregate(total=Sum('total_usd'))['total']

        total = ventas_qs.count()
        offset = (page - 1) * page_size
        pagina = (
            ventas_qs.select_related('alumno', 'cargo')
            .prefetch_related('detalles__producto')
            .order_by('-creado_en', '-id')[offset:offset + page_size]
        )

        return Response({
            'alumno': f'{alumno.nombre} {alumno.apellido}',
            'total_mes_usd': str(total_mes or Decimal('0.00')),
            'total_consumido_usd': str(total_consumido or Decimal('0.00')),
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': max(1, (total + page_size - 1) // page_size),
            'results': ConsumoCantinaPortalSerializer(pagina, many=True).data,
        })


class PortalRecargarTarjetaView(APIView):
    """
    POST /api/portal/cantina/recargar/ (multipart)
    Crea una RecargaTarjeta en estatus='pendiente' con registrado_por_portal=True
    para la tarjeta de cantina de un alumno del representante autenticado.
    NUNCA acredita saldo: eso solo pasa cuando cantina aprueba la recarga
    (AprobarRecargaView, en la app cantina, fuera del alcance de esta vista).

    Payload (multipart/form-data):
      - alumno_id (obligatorio): la tarjeta se resuelve desde el alumno,
        siempre validando que pertenezca al representante autenticado.
      - metodo_pago (obligatorio): 'transferencia' | 'pago_movil' | 'zelle' | 'efectivo_ves'.
      - monto_usd o monto_ves (al menos uno): el campo no enviado se deriva
        con la tasa vigente (TasaCambio.objects.latest('fecha')) y NUNCA se
        vuelve a recalcular después.
      - banco_receptor_id (obligatorio solo si metodo_pago es transferencia/pago_movil).
      - banco_procedencia (opcional).
      - referencia (obligatorio solo si metodo_pago es transferencia/pago_movil/zelle).
      - archivo (obligatorio solo si metodo_pago es transferencia/pago_movil/zelle).
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from cantina.models import RecargaTarjeta
        from cobranza.models import BancoInstitucional, TasaCambio
        from pagos_comunes.referencias import buscar_referencia_duplicada, normalizar_referencia

        representante = _get_representante(request)

        alumno_id          = request.data.get('alumno_id')
        metodo_pago        = (request.data.get('metodo_pago') or '').strip().lower()
        archivo             = request.FILES.get('archivo')
        banco_receptor_id  = request.data.get('banco_receptor_id')
        banco_procedencia  = (request.data.get('banco_procedencia') or '').strip() or None
        referencia_raw     = (request.data.get('referencia') or '').strip()

        if not alumno_id:
            return Response(
                {'error': 'El campo alumno_id es requerido.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if metodo_pago not in _METODOS_RECARGA_CANTINA_PORTAL:
            return Response(
                {
                    'error': (
                        "Método de pago no permitido desde el portal. Use "
                        "transferencia, pago_movil, zelle o efectivo_ves. Efectivo en "
                        "divisas y pago con tarjeta prepago solo se procesan "
                        "presencialmente en la cantina."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Verificar que el alumno pertenece al representante autenticado
        # (nunca se confía en un alumno_id sin verificar contra el dueño del token).
        try:
            alumno = Alumno.objects.select_related('tarjeta_cantina').get(
                id=alumno_id, representante=representante, activo=True
            )
        except (Alumno.DoesNotExist, ValueError, TypeError):
            return Response(
                {'error': 'Alumno no encontrado o no pertenece a este representante.'},
                status=status.HTTP_404_NOT_FOUND
            )

        tarjeta = getattr(alumno, 'tarjeta_cantina', None)
        if tarjeta is None:
            return Response(
                {'error': 'Este alumno no tiene una tarjeta de cantina asignada todavía.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if tarjeta.estado != 'activa':
            return Response(
                {
                    'error': (
                        f'La tarjeta de este alumno está en estado '
                        f'"{tarjeta.get_estado_display()}" y no puede recibir recargas.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # --- Monto: se requiere USD o VES; el que no llega se deriva con la tasa vigente ---
        monto_usd_raw = request.data.get('monto_usd')
        monto_ves_raw = request.data.get('monto_ves')
        if not monto_usd_raw and not monto_ves_raw:
            return Response(
                {'error': 'Se requiere monto en USD o VES.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            monto_usd_in = Decimal(str(monto_usd_raw)) if monto_usd_raw else None
            monto_ves_in = Decimal(str(monto_ves_raw)) if monto_ves_raw else None
        except InvalidOperation:
            return Response({'error': 'Monto inválido.'}, status=status.HTTP_400_BAD_REQUEST)

        if (monto_usd_in is not None and monto_usd_in <= 0) or (monto_ves_in is not None and monto_ves_in <= 0):
            return Response({'error': 'El monto debe ser mayor a cero.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            tasa = TasaCambio.objects.latest('fecha')
        except TasaCambio.DoesNotExist:
            return Response(
                {'error': 'No se ha registrado ninguna tasa de cambio.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if monto_usd_in is not None:
            monto_usd = monto_usd_in
            monto_ves = (monto_usd * tasa.valor_bs).quantize(Decimal('0.01'))
        else:
            monto_ves = monto_ves_in
            monto_usd = (monto_ves / tasa.valor_bs).quantize(Decimal('0.01'))

        # --- Banco receptor (solo transferencia/pago_movil) ---
        banco_receptor = None
        if metodo_pago in _METODOS_RECARGA_CON_BANCO_RECEPTOR:
            if not banco_receptor_id:
                return Response(
                    {'error': 'Debe indicar el banco receptor.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            try:
                banco_receptor = BancoInstitucional.objects.get(id=banco_receptor_id, activo=True)
            except (BancoInstitucional.DoesNotExist, ValueError, TypeError):
                return Response(
                    {'error': 'Banco receptor no encontrado.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # --- Referencia obligatoria según método ---
        if metodo_pago in _METODOS_RECARGA_CON_REFERENCIA_OBLIGATORIA and not referencia_raw:
            return Response(
                {'error': 'Debe ingresar el número de referencia o confirmación de la transacción.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        referencia = normalizar_referencia(referencia_raw) if referencia_raw else None

        # --- Comprobante (misma validación que PortalComprobantePagoView:
        #     tamaño máx. 10MB, extensión, content-type, magic bytes) ---
        if metodo_pago in _METODOS_RECARGA_CON_COMPROBANTE_OBLIGATORIO and not archivo:
            return Response(
                {'error': 'Debe adjuntar un archivo de comprobante.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if archivo:
            error_comprobante = validar_comprobante(archivo)
            if error_comprobante:
                return Response({'error': error_comprobante}, status=status.HTTP_400_BAD_REQUEST)

        # --- Antifraude: referencia duplicada CRUZADA entre cobranza/portal/cantina ---
        if referencia:
            duplicado = buscar_referencia_duplicada(
                referencia, metodo_pago=metodo_pago,
                banco_receptor_id=(banco_receptor.id if banco_receptor else None),
            )
            if duplicado:
                return Response(
                    {
                        'error': (
                            f"La referencia '{referencia}' ya está en uso en "
                            f"{duplicado['origen']} (#{duplicado['id']}, {duplicado['detalle']}). "
                            "Si cree que es un error, contacte a la administración."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

        recarga = RecargaTarjeta.objects.create(
            tarjeta=tarjeta,
            metodo_pago=metodo_pago,
            monto_usd=monto_usd,
            tasa_aplicada=tasa.valor_bs,
            monto_ves=monto_ves,
            banco_receptor=banco_receptor,
            banco_procedencia=banco_procedencia,
            referencia=referencia,
            comprobante=archivo,
            estatus='pendiente',
            registrado_por_portal=True,
        )

        logger.info(
            "Recarga de cantina #%s creada desde portal por representante %s "
            "para alumno %s (metodo=%s, usd=%s, ves=%s).",
            recarga.id, representante.cedula, alumno.id, metodo_pago, monto_usd, monto_ves,
        )

        return Response(
            RecargaTarjetaPortalSerializer(recarga).data,
            status=status.HTTP_201_CREATED
        )


# ──────────────────────────────────────────────────────────────────────────────
# PROBLEMA 3 — ACTIVAR/DESACTIVAR PORTAL DE UN REPRESENTANTE
# ──────────────────────────────────────────────────────────────────────────────

class ActivarPortalRepresentanteView(APIView):
    """
    Permite activar o desactivar el acceso al portal de un Representante existente.
    Solo roles: director, sistemas, administrador, cobranza.
    POST body: { representante_id, password (opcional, default=aleatoria) }
    DELETE /activar-representante/<id>/ — desactiva el acceso.
    """
    permission_classes = [permissions.IsAuthenticated]
    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza')

    def post(self, request):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=403)

        rep_id = request.data.get('representante_id')
        password = request.data.get('password')

        try:
            from secretaria.models import Representante
            rep = Representante.objects.get(id=rep_id)
        except Representante.DoesNotExist:
            return Response({'error': 'Representante no encontrado.'}, status=404)

        # Verificar si ya tiene acceso
        if RepresentanteUser.objects.filter(representante=rep).exists():
            ru = RepresentanteUser.objects.get(representante=rep)
            ru.esta_activo = True
            ru.save()
            # Si se envió password explícita, actualizarla (caso "restablecer contraseña")
            if password:
                ru.user.set_password(password)
                ru.user.save(update_fields=['password'])
                ru.debe_cambiar_password = True
                ru.save(update_fields=['debe_cambiar_password'])
                return Response({'mensaje': 'Contraseña restablecida y acceso reactivado.', 'cedula': rep.cedula})
            return Response({'mensaje': 'Acceso al portal reactivado.', 'cedula': rep.cedula})

        # Crear user Django + RepresentanteUser
        from django.contrib.auth import get_user_model
        User = get_user_model()

        # Username = cédula. SEGURIDAD: la cédula es información cuasi-pública
        # (aparece en facturas/recibos), así que NO se usa como contraseña por
        # defecto — se genera una contraseña aleatoria de un solo uso si no se
        # especifica una explícita.
        username = rep.cedula
        pwd = password or secrets.token_urlsafe(9)

        if User.objects.filter(username=username).exists():
            user = User.objects.get(username=username)
        else:
            user = User.objects.create_user(
                username=username,
                password=pwd,
                email=rep.correo,
                first_name=rep.nombre,
                last_name=rep.apellido,
            )

        RepresentanteUser.objects.create(
            representante=rep, user=user, debe_cambiar_password=True
        )

        # SEGURIDAD: el signal create_perfil_usuario asigna rol 'cajero' por
        # defecto; el usuario del portal no debe tener acceso al panel admin.
        from .models import asignar_rol_portal
        asignar_rol_portal(user)

        return Response({
            'mensaje': 'Acceso al portal activado correctamente.',
            'cedula': rep.cedula,
            'contrasena_inicial': pwd,
            'nota': 'Comunique al representante que debe cambiar su contraseña al primer ingreso.'
        }, status=201)

    def delete(self, request, representante_id):
        """Desactiva el acceso al portal de un representante."""
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=403)
        try:
            from secretaria.models import Representante
            rep = Representante.objects.get(id=representante_id)
            ru = RepresentanteUser.objects.get(representante=rep)
            ru.esta_activo = False
            ru.save()
            return Response({'mensaje': 'Acceso al portal desactivado.'})
        except (Representante.DoesNotExist, RepresentanteUser.DoesNotExist):
            return Response({'error': 'No encontrado.'}, status=404)


# ──────────────────────────────────────────────────────────────────────────────
# PROBLEMA 4 — DATOS BANCARIOS DEL COLEGIO PARA EL PORTAL
# ──────────────────────────────────────────────────────────────────────────────

class PortalBancosView(APIView):
    """
    Lista los bancos activos del colegio para que el representante
    sepa a dónde transferir su pago.
    Autenticado con PortalJWTAuthentication (JWT del portal).
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from django.core.cache import cache
        from cobranza.models import BancoInstitucional
        from cobranza.signals import CACHE_KEY_BANCOS_ACTIVOS

        cache_key = f'{CACHE_KEY_BANCOS_ACTIVOS}_portal'
        data = cache.get(cache_key)
        if data is None:
            bancos = BancoInstitucional.objects.filter(activo=True).values(
                'id', 'nombre', 'numero_cuenta', 'tipo'
            )
            data = list(bancos)
            cache.set(cache_key, data, timeout=300)
        return Response(data)


class PortalMetodosPagoView(APIView):
    """Métodos de pago que el colegio decidió publicar a representantes.

    Cada registro contiene únicamente los datos pertinentes al método; así un
    teléfono de Pago Móvil nunca se presenta como si fuera una cuenta bancaria.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    _NOMBRES = {
        'transferencia': 'Transferencia bancaria',
        'pago_movil': 'Pago Móvil',
        'zelle': 'Zelle',
        'punto_de_venta': 'Punto de venta',
    }
    _CAMPOS = {
        'transferencia': ('titular', 'identificacion', 'numero_cuenta'),
        'pago_movil': ('titular', 'identificacion', 'telefono'),
        'zelle': ('titular', 'correo'),
        'punto_de_venta': ('instrucciones',),
    }

    def get(self, request):
        from cobranza.models import BancoInstitucional

        metodos = []
        for banco in BancoInstitucional.objects.filter(activo=True).order_by('nombre'):
            configuracion = banco.portal_metodos or {}
            for metodo in banco.tipos or []:
                datos = configuracion.get(metodo) or {}
                if not datos.get('visible'):
                    continue
                publicos = {campo: datos.get(campo, '') for campo in self._CAMPOS.get(metodo, ())}
                # Facilita migrar los bancos existentes: al activar una
                # transferencia, su cuenta ya cargada se propone en el portal.
                if metodo == 'transferencia' and not publicos['numero_cuenta']:
                    publicos['numero_cuenta'] = banco.numero_cuenta or ''
                metodos.append({
                    'id': f'{banco.id}-{metodo}',
                    'banco_id': banco.id,
                    'banco': banco.nombre,
                    'metodo': metodo,
                    'nombre': self._NOMBRES.get(metodo, metodo),
                    'datos': publicos,
                })
        return Response(metodos)


# ──────────────────────────────────────────────────────────────────────────────
# ADMIN — GESTIÓN DE COMPROBANTES PENDIENTES
# ──────────────────────────────────────────────────────────────────────────────

_ROLES_REVISION_COMPROBANTES = ('director', 'sistemas', 'administrador', 'cobranza')


def _puede_revisar_comprobantes(request):
    rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
    return rol in _ROLES_REVISION_COMPROBANTES


_EXTENSIONES_IMAGEN = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.heic', '.heif', '.bmp'}


def _tipo_archivo_comprobante(archivo):
    """'imagen' | 'pdf' | None según la extensión del archivo guardado."""
    if not archivo:
        return None
    extension = os.path.splitext(archivo.name or '')[1].lower()
    if extension == '.pdf':
        return 'pdf'
    if extension in _EXTENSIONES_IMAGEN:
        return 'imagen'
    return None


def _dinero(valor):
    return None if valor is None else str(Decimal(valor).quantize(Decimal('0.01')))


def _datos_basicos_comprobante(request, c):
    """Campos comunes de la lista y el detalle del panel de revisión."""
    mensualidades = c.mensualidades_incluidas()
    mensualidad = mensualidades[0]
    alumnos = {m.alumno_id: m.alumno for m in mensualidades}
    alumno = mensualidad.alumno
    rep = alumno.representante
    monto_total = sum((m.monto_usd for m in mensualidades), Decimal('0.00'))
    etiqueta_origen = (
        'Procesado en Cobranza'
        if c.origen_resolucion == 'vinculacion_previa'
        else (
            'Registrado en Caja'
            if c.origen_resolucion == 'caja'
            else ('Rechazado' if c.origen_resolucion == 'rechazo' else None)
        )
    )
    return {
        'id': c.id,
        'fecha_subida': c.fecha_subida,
        'estatus': c.estatus,
        'observaciones': c.observaciones,
        'origen_resolucion': c.origen_resolucion,
        'canal_evidencia': c.canal_evidencia,
        'etiqueta_origen': etiqueta_origen,
        'archivo_url': url_archivo_comprobante(request, c),
        'alumno': (
            f'{alumno.nombre} {alumno.apellido}'
            if len(alumnos) == 1 else f'{len(alumnos)} estudiantes'
        ),
        'alumno_ids': sorted(alumnos),
        'alumnos': [
            {
                'id': alu.id,
                'nombre': f'{alu.nombre} {alu.apellido}',
                'grado': alu.grado_seccion or None,
            }
            for alu in sorted(alumnos.values(), key=lambda x: (x.apellido, x.nombre, x.id))
        ],
        'grado': alumno.grado_seccion if len(alumnos) == 1 else None,
        'representante': f'{rep.nombre} {rep.apellido}',
        'representante_cedula': rep.cedula,
        'mensualidad': (
            f'{mensualidad.get_mes_display()} {mensualidad.anio}'
            if len(mensualidades) == 1 else f'{len(mensualidades)} períodos'
        ),
        'mensualidad_ids': [m.id for m in mensualidades],
        'mensualidades': [
            {
                'id': m.id,
                'mes': m.mes,
                'mes_nombre': m.get_mes_display(),
                'anio': m.anio,
                'alumno_id': m.alumno_id,
                'alumno': f'{m.alumno.nombre} {m.alumno.apellido}',
                'grado': m.alumno.grado_seccion or None,
                'monto_usd': str(m.monto_usd),
                'monto_pagado': str(m.monto_pagado),
                'pagado': m.pagado,
            }
            for m in mensualidades
        ],
        'monto_usd': str(monto_total),
        # Pueden venir null: el representante ya no los escribe; solo los
        # traen los comprobantes viejos o los ya aprobados.
        'referencia_bancaria': c.referencia_bancaria,
        'metodo_pago': c.metodo_pago,
        'banco_receptor_id': c.banco_receptor_id,
        'banco_receptor_nombre': c.banco_receptor.nombre if c.banco_receptor_id else None,
    }


def _aplicar_filtros_comprobantes(qs, params):
    """Aplica búsqueda, rango de fechas, período y cédula al queryset."""
    q = (params.get('q') or '').strip()
    if q:
        qs = qs.filter(
            Q(mensualidad__alumno__nombre__icontains=q)
            | Q(mensualidad__alumno__apellido__icontains=q)
            | Q(mensualidades__alumno__nombre__icontains=q)
            | Q(mensualidades__alumno__apellido__icontains=q)
            | Q(mensualidad__alumno__representante__nombre__icontains=q)
            | Q(mensualidad__alumno__representante__apellido__icontains=q)
            | Q(mensualidad__alumno__representante__cedula__icontains=q)
            | Q(referencia_bancaria__icontains=q)
        ).distinct()

    rep_cedula = (params.get('representante_cedula') or '').strip()
    if rep_cedula:
        qs = qs.filter(
            Q(mensualidad__alumno__representante__cedula__iexact=rep_cedula)
            | Q(mensualidades__alumno__representante__cedula__iexact=rep_cedula)
        ).distinct()

    fecha_desde = (params.get('fecha_desde') or '').strip()
    if fecha_desde:
        try:
            qs = qs.filter(fecha_subida__date__gte=date.fromisoformat(fecha_desde))
        except ValueError:
            pass

    fecha_hasta = (params.get('fecha_hasta') or '').strip()
    if fecha_hasta:
        try:
            qs = qs.filter(fecha_subida__date__lte=date.fromisoformat(fecha_hasta))
        except ValueError:
            pass

    periodo = (params.get('periodo') or '').strip()
    if periodo and '-' in periodo:
        partes = periodo.split('-', 1)
        try:
            anio = int(partes[0])
            mes = int(partes[1])
            if 1 <= mes <= 12:
                qs = qs.filter(
                    Q(mensualidad__anio=anio, mensualidad__mes=mes)
                    | Q(mensualidades__anio=anio, mensualidades__mes=mes)
                ).distinct()
        except ValueError:
            pass

    return qs


class AdminComprobantesView(APIView):
    """
    Vista para el panel administrativo: lista, detalle y revisión de los
    comprobantes que suben los representantes.
    Solo roles: director, sistemas, administrador, cobranza.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, comprobante_id=None):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        if comprobante_id is not None:
            return self._detalle(request, comprobante_id)

        from .services import filtrar_comprobantes_por_sede

        estatus = request.query_params.get('estatus', 'pendiente')
        base_qs = filtrar_comprobantes_por_sede(
            request.user,
            ComprobantePago.objects.select_related(
                'mensualidad__alumno__representante', 'banco_receptor', 'pago',
            ).prefetch_related('mensualidades__alumno__representante'),
        )
        filtrado_qs = _aplicar_filtros_comprobantes(base_qs, request.query_params)
        orden = ('fecha_subida', 'id') if estatus == 'pendiente' else ('-fecha_subida', '-id')
        comprobantes = filtrado_qs.filter(estatus=estatus).order_by(*orden)
        items = [_datos_basicos_comprobante(request, c) for c in comprobantes]

        if request.query_params.get('incluir_meta') in ('1', 'true'):
            conteos = {
                'pendiente': filtrado_qs.filter(estatus='pendiente').distinct().count(),
                'aprobado': filtrado_qs.filter(estatus='aprobado').distinct().count(),
                'rechazado': filtrado_qs.filter(estatus='rechazado').distinct().count(),
            }
            filtros_activos = any(
                (request.query_params.get(k) or '').strip()
                for k in ('q', 'fecha_desde', 'fecha_hasta', 'periodo', 'representante_cedula')
            )
            return Response({
                'results': items,
                'conteos': conteos,
                'filtros_activos': filtros_activos,
            })

        return Response(items)

    def _detalle(self, request, comprobante_id):
        from cobranza.deudas import (
            monto_cobrado_mensualidades_en_operacion,
            recargo_cobrado_mensualidad,
            resumen_operacion_pago,
        )
        from .services import (
            advertencia_mensualidad_saldada, advertencias_hash,
            filtrar_comprobantes_por_sede,
        )

        c = filtrar_comprobantes_por_sede(
            request.user,
            ComprobantePago.objects.select_related(
                'mensualidad__alumno__representante', 'banco_receptor',
                'revisado_por', 'pago__banco_receptor',
            ).prefetch_related(
                'mensualidades__alumno__representante',
                'mensualidades__lineas_recargo',
                'mensualidad__lineas_recargo',
            ),
        ).filter(id=comprobante_id).first()
        if not c:
            return Response({'error': 'Comprobante no encontrado.'}, status=404)

        mensualidades = c.mensualidades_incluidas()
        mensualidad = mensualidades[0]
        data = _datos_basicos_comprobante(request, c)
        resumen_pago = resumen_operacion_pago(c.pago) if c.pago_id else None
        monto_pagado_real = (
            monto_cobrado_mensualidades_en_operacion(c.pago, [m.id for m in mensualidades])
            if c.estatus == 'aprobado' and c.pago_id
            else sum((m.monto_pagado + recargo_cobrado_mensualidad(m) for m in mensualidades), Decimal('0.00'))
        )
        cotizador = MensualidadSerializer()
        pago_anulado = bool(c.pago_id and (c.pago.estatus == 'anulado' or c.pago.anulado_en is not None))
        data.update({
            'archivo_tipo': _tipo_archivo_comprobante(c.archivo),
            'mensualidad_id': mensualidad.id,
            'monto_pagado_usd': _dinero(monto_pagado_real),
            'saldo_pendiente_usd': _dinero(sum(
                (Decimal(cotizador.get_monto_total(m)) for m in mensualidades if not m.pagado),
                Decimal('0.00'),
            )),
            # Chequeo previo de solo lectura (mismo que se recalcula al aprobar).
            'advertencias': (
                advertencias_hash(c) + advertencia_mensualidad_saldada(c)
                if c.estatus == 'pendiente' else (
                    ['La operación de pago vinculada fue anulada. Revisa el caso en Cobranza antes de reemitir o registrar un nuevo pago.']
                    if pago_anulado else []
                )
            ),
            'motivo_rechazo_id': c.motivo_rechazo_id,
            'alumno_id': mensualidad.alumno_id,
            'revisado_por': c.revisado_por.username if c.revisado_por_id else None,
            'fecha_revision': c.fecha_revision,
            # Pago registrado en caja que aprobó/vinculó el comprobante (null si no hay).
            'pago': {
                'id': c.pago.id,
                'operacion_uuid': str(c.pago.operacion_uuid),
                'factura_id': c.pago.factura_id,
                'fecha_pago': c.pago.fecha_pago,
                'monto_usd': _dinero(resumen_pago['monto_neto_usd'] if resumen_pago else c.pago.monto_usd),
                'monto_recargo_usd': _dinero(resumen_pago['monto_recargo_usd'] if resumen_pago else Decimal('0.00')),
                'monto_ves': _dinero(c.pago.monto_ves),
                'metodo_pago': c.pago.metodo_pago,
                'metodos_pago': resumen_pago['metodos_pago'] if resumen_pago else [c.pago.metodo_pago],
                'banco_receptor_nombre': c.pago.banco_receptor.nombre if c.pago.banco_receptor_id else None,
                'referencia': c.pago.referencia,
                'estatus': c.pago.estatus,
                'anulado': pago_anulado,
            } if c.pago_id else None,
        })
        return Response(data)

    def patch(self, request, comprobante_id):
        """
        Rechazar un comprobante: motivo_rechazo_id y/o observaciones (al menos
        uno). Aprobar NO se hace aquí: se registra el pago en caja (POST
        cobranza/registrar-pago/ con comprobante_portal_id) o se vincula a una
        operación previa (POST .../vincular-pago/).
        """
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)

        nuevo_estatus = request.data.get('estatus')
        observaciones = (request.data.get('observaciones') or '').strip()

        if nuevo_estatus == 'aprobado':
            return Response({'error': 'Los comprobantes se aprueban registrando el pago en caja.'}, status=400)
        if nuevo_estatus != 'rechazado':
            return Response({'error': "estatus debe ser 'rechazado'."}, status=400)

        from .models import MotivoRechazo
        from .services import (
            ComprobanteNoEncontrado, ComprobanteYaProcesado,
            comprobante_en_sede_permitida,
            notificar_comprobante_resuelto, resolver_comprobante,
        )

        # Chequeo de sede antes de modificar.
        comp_prev = ComprobantePago.objects.select_related(
            'mensualidad__alumno',
        ).prefetch_related('mensualidades__alumno').filter(pk=comprobante_id).first()
        if not comp_prev or not comprobante_en_sede_permitida(request.user, comp_prev):
            return Response({'error': 'Comprobante no encontrado.'}, status=404)

        def _error_campos(campos):
            return Response({'error': 'Revise los datos del rechazo.', 'campos': campos}, status=400)

        motivo = None
        motivo_id = request.data.get('motivo_rechazo_id')
        if motivo_id not in (None, ''):
            try:
                motivo = MotivoRechazo.objects.get(pk=int(motivo_id))
            except (MotivoRechazo.DoesNotExist, TypeError, ValueError):
                return _error_campos({'motivo_rechazo_id': 'Motivo de rechazo no encontrado.'})
        if motivo is None and not observaciones:
            return _error_campos({
                'motivo_rechazo_id': 'Elija un motivo o escriba el detalle del rechazo.',
                'observaciones': 'Elija un motivo o escriba el detalle del rechazo.',
            })

        try:
            comprobante = resolver_comprobante(
                comprobante_id, request.user, observaciones, motivo_rechazo=motivo,
            )
        except ComprobanteNoEncontrado:
            return Response({'error': 'Comprobante no encontrado.'}, status=404)
        except ComprobanteYaProcesado as exc:
            return Response(
                {'error': f'Este comprobante ya fue procesado (estatus actual: {exc.estatus}).'},
                status=409
            )

        # Fuera del atomic: aviso de bandeja + push/email (best-effort).
        notificar_comprobante_resuelto(comprobante)

        logger.info('Comprobante %s rechazado por %s.', comprobante_id, request.user.username)
        return Response({'mensaje': 'Comprobante rechazado correctamente.'})


class AdminComprobantePagosCompatiblesView(APIView):
    """
    GET /api/portal/admin/comprobantes/<id>/pagos-compatibles/?q=...
    Lista operaciones de cobranza.Pago (agrupadas por operacion_uuid) dentro
    del alcance de sede del usuario para vincular un reporte pendiente sin
    duplicar pagos.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, comprobante_id):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)

        from .services import buscar_operaciones_compatibles, filtrar_comprobantes_por_sede

        comprobante = filtrar_comprobantes_por_sede(
            request.user,
            ComprobantePago.objects.select_related(
                'mensualidad__alumno__representante', 'banco_receptor',
            ).prefetch_related('mensualidades__alumno__representante'),
        ).filter(pk=comprobante_id).first()
        if not comprobante:
            return Response({'error': 'Comprobante no encontrado.'}, status=404)

        q = request.query_params.get('q', '')
        resultado = buscar_operaciones_compatibles(comprobante, request.user, query=q)
        return Response(resultado)


class AdminComprobanteVincularPagoView(APIView):
    """
    POST /api/portal/admin/comprobantes/<id>/vincular-pago/
    Body: { pago_id, observaciones?, canal_evidencia? }
    Vincula un comprobante pendiente a una operación de pago ya existente.
    Idempotente si ya estaba vinculado a la misma operación.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, comprobante_id):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)

        pago_id_raw = request.data.get('pago_id')
        try:
            pago_id = int(pago_id_raw)
            if pago_id < 1:
                raise ValueError
        except (TypeError, ValueError):
            return Response(
                {'error': 'Indica un pago existente válido (pago_id).'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        observaciones = (request.data.get('observaciones') or '').strip()
        canal_evidencia = (request.data.get('canal_evidencia') or 'portal').strip().lower()
        confirmar_referencia_parcial = bool(request.data.get('confirmar_referencia_parcial'))
        if canal_evidencia not in ('portal', 'correo'):
            return Response(
                {'error': "canal_evidencia debe ser 'portal' o 'correo'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from .services import (
            ComprobanteNoEncontrado,
            ComprobanteYaProcesado,
            OperacionPagoIncompatible,
            OperacionPagoNoEncontrada,
            notificar_comprobante_resuelto,
            vincular_comprobante_a_pago_existente,
        )

        try:
            comprobante, principal, idempotente = vincular_comprobante_a_pago_existente(
                comprobante_id=comprobante_id,
                pago_id=pago_id,
                usuario=request.user,
                observaciones=observaciones,
                canal_evidencia=canal_evidencia,
                confirmar_referencia_parcial=confirmar_referencia_parcial,
            )
        except ComprobanteNoEncontrado:
            return Response({'error': 'Comprobante no encontrado.'}, status=404)
        except OperacionPagoNoEncontrada:
            return Response({'error': 'Operación de pago no encontrada.'}, status=404)
        except ComprobanteYaProcesado as exc:
            return Response(
                {
                    'error': (
                        f'Este comprobante ya fue procesado (estatus actual: {exc.estatus}).'
                    ),
                    'estatus': exc.estatus,
                    'pago_id': exc.pago_id,
                    'operacion_uuid': exc.operacion_uuid,
                },
                status=status.HTTP_409_CONFLICT,
            )
        except OperacionPagoIncompatible as exc:
            return Response(
                {
                    'error': exc.mensaje,
                    'codigo': exc.codigo,
                    **exc.detalles,
                },
                status=status.HTTP_409_CONFLICT,
            )

        if not idempotente:
            # Aviso en bandeja del portal + push (sin reenviar recibo por correo).
            notificar_comprobante_resuelto(comprobante)

        return Response(
            {
                'mensaje': (
                    'Este comprobante ya estaba vinculado a esa operación.'
                    if idempotente
                    else 'Comprobante vinculado al pago existente. No se creó ningún pago ni recibo nuevo.'
                ),
                'idempotente': idempotente,
                'comprobante_portal_id': comprobante.id,
                'origen_resolucion': comprobante.origen_resolucion,
                'canal_evidencia': comprobante.canal_evidencia,
                'pago': {
                    'id': principal.id,
                    'operacion_uuid': str(principal.operacion_uuid),
                    'factura_id': principal.factura_id,
                },
            },
            status=status.HTTP_200_OK,
        )


def _serializar_motivo(m):
    return {'id': m.id, 'nombre': m.nombre, 'texto': m.texto, 'activo': m.activo, 'orden': m.orden}


def _aplicar_campos_motivo(motivo, data, parcial):
    """Valida y asigna nombre/texto/activo/orden. Devuelve dict de errores."""
    errores = {}
    for campo in ('nombre', 'texto'):
        if campo in data or not parcial:
            valor = (data.get(campo) or '').strip()
            if not valor:
                errores[campo] = 'Este campo es obligatorio.'
            else:
                setattr(motivo, campo, valor[:100] if campo == 'nombre' else valor)
    if 'activo' in data:
        valor = data.get('activo')
        motivo.activo = valor if isinstance(valor, bool) else str(valor).lower() in ('1', 'true', 'si', 'sí')
    if 'orden' in data:
        try:
            motivo.orden = max(0, int(data.get('orden')))
        except (TypeError, ValueError):
            errores['orden'] = 'Debe ser un número entero.'
    return errores


class AdminMotivosRechazoView(APIView):
    """GET (?activos=1) / POST /api/portal/admin/motivos-rechazo/"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        from .models import MotivoRechazo
        motivos = MotivoRechazo.objects.all()
        if request.query_params.get('activos') in ('1', 'true'):
            motivos = motivos.filter(activo=True)
        return Response([_serializar_motivo(m) for m in motivos])

    def post(self, request):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        from .models import MotivoRechazo
        motivo = MotivoRechazo()
        errores = _aplicar_campos_motivo(motivo, request.data, parcial=False)
        if errores:
            return Response({'error': 'Revise los datos del motivo.', 'campos': errores}, status=400)
        if 'orden' not in request.data:
            ultimo = MotivoRechazo.objects.order_by('-orden').first()
            motivo.orden = (ultimo.orden + 1) if ultimo else 1
        motivo.save()
        return Response(_serializar_motivo(motivo), status=status.HTTP_201_CREATED)


class AdminMotivoRechazoDetalleView(APIView):
    """PATCH / DELETE /api/portal/admin/motivos-rechazo/<id>/
    Un motivo ya usado en algún comprobante no se borra: se desactiva."""
    permission_classes = [permissions.IsAuthenticated]

    def _get(self, motivo_id):
        from .models import MotivoRechazo
        return MotivoRechazo.objects.filter(pk=motivo_id).first()

    def patch(self, request, motivo_id):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        motivo = self._get(motivo_id)
        if not motivo:
            return Response({'error': 'Motivo no encontrado.'}, status=404)
        errores = _aplicar_campos_motivo(motivo, request.data, parcial=True)
        if errores:
            return Response({'error': 'Revise los datos del motivo.', 'campos': errores}, status=400)
        motivo.save()
        return Response(_serializar_motivo(motivo))

    def delete(self, request, motivo_id):
        if not _puede_revisar_comprobantes(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        motivo = self._get(motivo_id)
        if not motivo:
            return Response({'error': 'Motivo no encontrado.'}, status=404)
        if motivo.comprobantes.exists():
            motivo.activo = False
            motivo.save(update_fields=['activo'])
            return Response({
                'ok': True, 'desactivado': True,
                'mensaje': 'El motivo ya se usó en comprobantes: se desactivó en vez de borrarse.',
                'motivo': _serializar_motivo(motivo),
            })
        motivo.delete()
        return Response({'ok': True, 'desactivado': False, 'mensaje': 'Motivo eliminado.'})


# ──────────────────────────────────────────────────────────────────────────────
# AVISOS DEL PORTAL (bandeja del representante)
# ──────────────────────────────────────────────────────────────────────────────

class PortalAvisosView(APIView):
    """GET /api/portal/avisos/ — últimos 50 avisos del representante autenticado."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .models import AvisoPortal
        usuario_portal = request.user.representante_portal
        avisos = AvisoPortal.objects.filter(usuario_portal=usuario_portal)
        resultados = [
            {
                'id': a.id, 'tipo': a.tipo, 'titulo': a.titulo, 'cuerpo': a.cuerpo,
                'url': a.url, 'leido': a.leido_en is not None, 'creado_en': a.creado_en,
            }
            for a in avisos.order_by('-creado_en', '-id')[:50]
        ]
        return Response({
            'no_leidos': avisos.filter(leido_en__isnull=True).count(),
            'resultados': resultados,
        })


class PortalAvisoLeerView(APIView):
    """POST /api/portal/avisos/<id>/leer/ — 404 si el aviso no es suyo."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, aviso_id):
        from django.utils import timezone
        from .models import AvisoPortal
        aviso = AvisoPortal.objects.filter(
            pk=aviso_id, usuario_portal=request.user.representante_portal,
        ).first()
        if not aviso:
            return Response({'error': 'Aviso no encontrado.'}, status=404)
        if aviso.leido_en is None:
            aviso.leido_en = timezone.now()
            aviso.save(update_fields=['leido_en'])
        return Response({'ok': True})


class PortalAvisosLeerTodosView(APIView):
    """POST /api/portal/avisos/leer-todos/"""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from django.utils import timezone
        from .models import AvisoPortal
        marcados = AvisoPortal.objects.filter(
            usuario_portal=request.user.representante_portal, leido_en__isnull=True,
        ).update(leido_en=timezone.now())
        return Response({'ok': True, 'marcados': marcados})


# ──────────────────────────────────────────────────────────────────────────────
# VERIFICACIÓN DE REFERENCIA BANCARIA (uso admin y cajero)
# ──────────────────────────────────────────────────────────────────────────────

class VerificarReferenciaView(APIView):
    """
    GET /api/portal/verificar-referencia/?ref=XXXXXX
    Comprueba si una referencia bancaria ya existe en el sistema
    (en Pago completado/en_revision o en ComprobantePago pendiente/aprobado).
    Util para que el cajero o el administrador valide una referencia
    antes de registrar o aprobar un pago.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        ref_raw = (request.query_params.get('ref') or '').strip()
        if not ref_raw:
            return Response(
                {'error': 'El parámetro ref es requerido.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        ref = ' '.join(ref_raw.upper().split())
        metodo_raw = (request.query_params.get('metodo') or '').strip().lower()
        banco_id_raw = (request.query_params.get('banco_id') or '').strip()

        resultado = {
            'referencia': ref,
            'existe': False,
            'coincidencias': [],
        }

        pagos = Pago.objects.filter(
            referencia=ref,
            estatus__in=['completado', 'en_revision'],
        ).select_related('alumno')
        if metodo_raw:
            pagos = pagos.filter(metodo_pago=metodo_raw)
        if banco_id_raw:
            pagos = pagos.filter(banco_receptor_id=banco_id_raw)
        for p in pagos:
            resultado['coincidencias'].append({
                'fuente': 'pago_registrado',
                'id': p.pk,
                'factura_id': p.factura_id,
                'estatus': p.estatus,
                'alumno': f'{p.alumno.nombre} {p.alumno.apellido}',
                'monto_usd': str(p.monto_usd),
                'fecha': p.fecha_pago,
            })

        comprobantes = ComprobantePago.objects.filter(
            referencia_bancaria=ref,
            estatus__in=['pendiente', 'aprobado'],
        ).select_related('mensualidad__alumno')
        if metodo_raw:
            comprobantes = comprobantes.filter(metodo_pago=metodo_raw)
        if banco_id_raw:
            comprobantes = comprobantes.filter(banco_receptor_id=banco_id_raw)
        for c in comprobantes:
            alumno = c.mensualidad.alumno
            resultado['coincidencias'].append({
                'fuente': 'comprobante_portal',
                'id': c.pk,
                'estatus': c.estatus,
                'alumno': f'{alumno.nombre} {alumno.apellido}',
                'mensualidad': f'{c.mensualidad.get_mes_display()} {c.mensualidad.anio}',
                'fecha': c.fecha_subida,
            })

        resultado['existe'] = len(resultado['coincidencias']) > 0
        return Response(resultado)


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURACIÓN VISUAL PÚBLICA DEL COLEGIO
# ──────────────────────────────────────────────────────────────────────────────

class ConfiguracionColegioPublicaView(APIView):
    """
    Retorna la configuración visual pública del colegio:
    nombre, colores, logo. No requiere autenticación (se usa al cargar el portal).
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        from django.conf import settings
        from django.core.cache import cache
        from secretaria.signals import CACHE_KEY_CONFIG_COLEGIO_PUBLICA
        from .app_instalable import nombre_corto, url_icono_app

        data = cache.get(CACHE_KEY_CONFIG_COLEGIO_PUBLICA)
        if data is None:
            from secretaria.services.configuracion_institucional import obtener_configuracion_sistema
            config = obtener_configuracion_sistema(permitir_fallback_global=True)
            if not config:
                data = {
                    'nombre_colegio': 'Mi Colegio',
                    'color_primario': '#0fa3b1',
                    'color_secundario': '#1f3864',
                    'logo_url': '',
                    'titulo_web': '',
                    'descripcion_web': '',
                    'favicon_url': '',
                    'nombre_app': 'Mi Colegio',
                    'icono_app_url': '',
                }
            else:
                # logo_url (URL externa) tiene prioridad si está configurada;
                # si no, cae a logo_colegio (imagen subida — hoy usada para
                # recibos de pago, pero es el logo real del colegio en la
                # práctica: la mayoría de los colegios lo cargan ahí y dejan
                # logo_url vacío, así que sin este fallback esta vista nunca
                # devolvía el logo real de esos colegios).
                logo = config.logo_url or (config.logo_colegio.url if config.logo_colegio else '')
                # El favicon/ícono ya no tiene upload propio: sale del mismo logo_colegio,
                # salvo que el colegio configure favicon_url para un ícono externo distinto.
                favicon = config.favicon_url or logo
                data = {
                    'nombre_colegio': config.nombre_colegio or 'Mi Colegio',
                    'color_primario': config.color_primario or '#0fa3b1',
                    'color_secundario': config.color_secundario or '#1f3864',
                    'logo_url': logo,
                    'titulo_web': config.titulo_web or '',
                    'descripcion_web': config.descripcion_web or '',
                    'favicon_url': favicon,
                    # Nombre bajo el ícono y apple-touch-icon del portal
                    # instalado (ver portal/app_instalable.py).
                    'nombre_app': nombre_corto(config.nombre_colegio or 'Mi Colegio'),
                    'icono_app_url': url_icono_app(config, 180),
                }
            # TTL de 5 min como red de seguridad además de la invalidación por
            # señal (secretaria/signals.py), por si corre con varios workers.
            cache.set(CACHE_KEY_CONFIG_COLEGIO_PUBLICA, data, timeout=300)

        # No se cachea junto al resto: es una constante de settings (no de BD),
        # así que se agrega en cada respuesta sin depender de la invalidación
        # del cache de configuración visual.
        return Response({**data, 'vapid_public_key': settings.VAPID_PUBLIC_KEY})


# ──────────────────────────────────────────────────────────────────────────────
# CAMBIO DE CONTRASEÑA DEL REPRESENTANTE
# ──────────────────────────────────────────────────────────────────────────────

class CambiarContrasenaPortalView(APIView):
    """
    Permite al representante autenticado cambiar su propia contraseña.
    Requiere la contraseña actual para verificar identidad.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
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

        rep_user = request.user.representante_portal
        if rep_user.debe_cambiar_password:
            rep_user.debe_cambiar_password = False
            rep_user.save(update_fields=['debe_cambiar_password'])

        representante = _get_representante(request)
        logger.info(f'Representante {representante.cedula} cambió su contraseña del portal.')

        return Response({'mensaje': 'Contraseña actualizada exitosamente.'})


# ──────────────────────────────────────────────────────────────────────────────
# MI PERFIL (representante autenticado)
# ──────────────────────────────────────────────────────────────────────────────

class PortalMiPerfilView(APIView):
    """
    GET   /api/portal/mi-perfil/ — perfil del representante autenticado.
    PATCH /api/portal/mi-perfil/ — edita first_name/last_name/email (User) y
    telefono (Representante). username, cedula y foto no se editan aquí
    (la foto tiene endpoint propio: PortalFotoPerfilView).
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    CAMPOS_USER = ('first_name', 'last_name', 'email')

    def get(self, request):
        return Response(PortalPerfilSerializer(request.user).data)

    def patch(self, request):
        for campo in self.CAMPOS_USER:
            if campo in request.data:
                setattr(request.user, campo, request.data[campo])
        request.user.save(update_fields=list(self.CAMPOS_USER))

        if 'telefono' in request.data:
            representante = _get_representante(request)
            representante.telefono = request.data['telefono']
            representante.save(update_fields=['telefono'])

        return Response(PortalPerfilSerializer(request.user).data)


class PortalFotoPerfilView(APIView):
    """
    POST /api/portal/mi-perfil/foto/ (multipart, campo 'foto')
    Reemplaza la foto de perfil del representante autenticado.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if not request.data.get('foto'):
            return Response({'error': "Debes adjuntar un archivo en el campo 'foto'."}, status=status.HTTP_400_BAD_REQUEST)

        perfil = request.user.perfil
        serializer = PerfilFotoSerializer(perfil, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(PortalPerfilSerializer(request.user).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ──────────────────────────────────────────────────────────────────────────────
# CANTINA / LIBRERÍA — CUENTA POR COBRAR DEL REPRESENTANTE (solo lectura)
# ──────────────────────────────────────────────────────────────────────────────

class PortalCuentaCantinaView(APIView):
    """
    GET /api/portal/cantina/cuenta/
    Deuda de cantina/librería del representante autenticado (D12: solo lectura,
    sin pago online). Solo cargos/abonos no anulados y sin datos del cajero.

    El saldo se calcula con una consulta propia mínima sobre CargoCantina
    (Σ monto_usd − monto_pagado, mismo criterio que
    cantina.services_cxc.saldo_representante) para no depender de ese servicio.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    MAX_CARGOS = 50
    MAX_ABONOS = 10

    def get(self, request):
        from django.db.models import DecimalField, ExpressionWrapper, F, Sum
        from cantina.models import AREAS, AbonoCantina, CargoCantina

        representante = _get_representante(request)
        areas = dict(AREAS)

        cargos_qs = CargoCantina.objects.filter(representante=representante).exclude(estado='anulado')
        saldo_expr = ExpressionWrapper(
            F('monto_usd') - F('monto_pagado'),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
        por_area = {codigo: Decimal('0.00') for codigo in areas}
        for fila in cargos_qs.values('area').annotate(saldo=Sum(saldo_expr)):
            por_area[fila['area']] = fila['saldo'] or Decimal('0.00')
        saldo_total = sum(por_area.values(), Decimal('0.00'))

        pendientes = (
            cargos_qs.filter(estado='pendiente')
            .select_related('alumno', 'venta__alumno')
            .prefetch_related('venta__detalles__producto')
            .order_by('creado_en')[:self.MAX_CARGOS]
        )
        cargos = [{
            'id': c.id,
            'fecha': c.creado_en,
            'area': c.area,
            'area_display': areas.get(c.area, c.area),
            'alumno_nombre': f'{c.alumno.nombre} {c.alumno.apellido}' if c.alumno else None,
            'monto_usd': str(c.monto_usd),
            'monto_pagado': str(c.monto_pagado),
            'saldo_usd': str(c.saldo_usd),
            'consumo': ConsumoCantinaPortalSerializer(c.venta).data,
        } for c in pendientes]

        # Abonos agrupados por operación (las líneas de un pago mixto comparten uuid).
        lineas = (
            AbonoCantina.objects.filter(representante=representante, estatus='completado')
            .order_by('-fecha_pago', '-id')[:self.MAX_ABONOS * 10]
        )
        operaciones = {}
        for linea in lineas:
            op = operaciones.get(linea.operacion_uuid)
            if op is None:
                if len(operaciones) >= self.MAX_ABONOS:
                    continue
                op = operaciones[linea.operacion_uuid] = {
                    'operacion_uuid': str(linea.operacion_uuid),
                    'fecha_pago': linea.fecha_pago,
                    'total_usd': Decimal('0.00'),
                    'metodos': [],
                }
            op['total_usd'] += linea.monto_usd
            metodo = linea.get_metodo_pago_display()
            if metodo not in op['metodos']:
                op['metodos'].append(metodo)
        abonos = [{**op, 'total_usd': str(op['total_usd'])} for op in operaciones.values()]

        return Response({
            'saldo_usd': str(saldo_total),
            'por_area': [
                {'area': codigo, 'area_display': nombre, 'saldo_usd': str(por_area[codigo])}
                for codigo, nombre in AREAS
            ],
            'cargos': cargos,
            'abonos': abonos,
        })


class PortalPagoDeudaTarjetaView(APIView):
    """Lista tarjetas propias activas y paga la CxC con saldo USD de una de ellas.

    El representante se deriva exclusivamente del JWT del portal. El payload no
    acepta representante ni alumno, evitando que un id externo cambie el titular
    de la deuda o permita usar una tarjeta ajena.
    """
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from cantina.models import TarjetaPrepago

        representante = _get_representante(request)
        tarjetas = (
            TarjetaPrepago.objects.filter(
                alumno__representante=representante,
                alumno__activo=True,
                estado='activa',
            )
            .select_related('alumno')
            .order_by('alumno__apellido', 'alumno__nombre', 'id')
        )
        return Response([{
            'id': tarjeta.id,
            'serial': tarjeta.serial,
            'saldo': str(tarjeta.saldo),
            'alumno_id': tarjeta.alumno_id,
            'alumno_nombre': f'{tarjeta.alumno.nombre} {tarjeta.alumno.apellido}',
        } for tarjeta in tarjetas])

    def post(self, request):
        from cantina import services_cxc

        serializer = PagoDeudaTarjetaPortalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        representante = _get_representante(request)
        abono = services_cxc.registrar_abono_desde_tarjeta(
            representante=representante,
            tarjeta_id=serializer.validated_data['tarjeta_id'],
            monto_usd=serializer.validated_data['monto_usd'],
            cajero=request.user,
        )
        abono.tarjeta_origen.refresh_from_db(fields=['saldo'])
        return Response({
            'operacion_uuid': str(abono.operacion_uuid),
            'monto_usd': str(abono.monto_usd),
            'saldo_deuda_usd': str(services_cxc.saldo_titular(representante)),
            'tarjeta': {
                'id': abono.tarjeta_origen_id,
                'saldo': str(abono.tarjeta_origen.saldo),
            },
        }, status=status.HTTP_201_CREATED)
