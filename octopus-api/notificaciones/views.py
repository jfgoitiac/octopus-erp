from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions, status
import logging

from portal.authentication import PortalJWTAuthentication
from authentication.views import EsPersonalCobranza
from cantina.permissions import EsAdminCantina, EsCajeroOAdmin

logger = logging.getLogger(__name__)

CAMPOS_EMAIL = [
    # La config SMTP en sí vive por área en PerfilEmailRemitente (ver
    # PerfilEmailRemitenteView) — este singleton solo guarda el destinatario
    # de las alertas de mora día 15.
    'director_email',
]
CAMPOS_WA = [
    'whatsapp_activo', 'whatsapp_proveedor', 'director_whatsapp',
    'twilio_account_sid', 'twilio_auth_token', 'twilio_whatsapp_from',
    'meta_whatsapp_token', 'meta_whatsapp_phone_id',
    'meta_webhook_verify_token', 'meta_app_secret',
]
CAMPOS_MORA = [
    'dias_recordatorio_1', 'dias_recordatorio_2', 'dias_alerta_director',
]
CAMPOS_SECRETOS = {'email_host_password', 'twilio_auth_token', 'meta_whatsapp_token', 'meta_app_secret'}
CAMPOS_PERFIL_EMAIL = [
    'email_activo', 'email_host', 'email_port', 'email_use_tls',
    'email_host_user', 'email_host_password', 'email_from',
]


def _check_rol(request):
    return getattr(getattr(request.user, 'perfil', None), 'rol', '') in ('director', 'sistemas', 'administrador')


def _ocultar_secretos(data, campos):
    """Reemplaza en `data` los campos secretos por '••••' + últimos 4 chars.
    El frontend detecta el prefijo '••••' para saber que es un placeholder."""
    for campo in campos:
        val = data.get(campo)
        if val:
            suffix = val[-4:] if len(val) >= 4 else val
            data[campo] = f'••••{suffix}'
        else:
            data[campo] = ''
    return data


def _cfg_to_dict(cfg):
    data = {}
    for campo in CAMPOS_EMAIL + CAMPOS_WA + CAMPOS_MORA:
        data[campo] = getattr(cfg, campo)
    return _ocultar_secretos(data, CAMPOS_SECRETOS)


class ProbarNotificacionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if not _check_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        canal   = request.data.get('canal', 'email')
        destino = request.data.get('destino', '')
        mensaje = request.data.get('mensaje', 'Mensaje de prueba del sistema Octopus.')
        area    = request.data.get('area', 'cobranza')
        if not destino:
            return Response({'error': 'destino es requerido.'}, status=400)
        resultados = {}
        if canal in ('email', 'ambos'):
            from notificaciones.services import enviar_email
            html = (
                '<div style="font-family:Arial;padding:24px">'
                '<h2>Prueba de notificacion</h2>'
                f'<p>{mensaje}</p>'
                '</div>'
            )
            ok = enviar_email(destino, 'Prueba de notificacion -- Octopus', html, tipo='prueba', area=area)
            resultados['email'] = 'enviado' if ok else 'fallido'
        if canal in ('whatsapp', 'ambos'):
            from notificaciones.services import enviar_whatsapp, _proveedor_whatsapp
            from .models import NotificacionLog
            # Con Meta la prueba va como la plantilla 'hello_world' (viene
            # aprobada en toda cuenta nueva): el texto libre solo se entrega
            # dentro de la ventana de 24h y Meta lo descarta en silencio fuera
            # de ella, así que una prueba "enviada" podía no llegar nunca.
            plantilla = None
            if _proveedor_whatsapp() == 'meta':
                plantilla = {'nombre': 'hello_world', 'idioma': 'en_US'}
            ok = enviar_whatsapp(destino, mensaje, tipo='prueba', template_data=plantilla)
            if ok:
                resultados['whatsapp'] = 'enviado'
            else:
                ultimo = NotificacionLog.objects.filter(canal='whatsapp', tipo='prueba').order_by('-id').first()
                motivo = ultimo.error_detalle if ultimo and ultimo.error_detalle else 'revisar configuracion'
                resultados['whatsapp'] = f'fallido: {motivo}'
        return Response({'resultados': resultados, 'destino': destino})


class ConfiguracionNotificacionesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _get_cfg(self):
        import secrets
        from .models import ConfiguracionNotificaciones
        cfg, _ = ConfiguracionNotificaciones.objects.get_or_create(pk=1)
        if not cfg.meta_webhook_verify_token:
            # Se genera solo: el colegio únicamente lo copia en el panel de Meta.
            cfg.meta_webhook_verify_token = secrets.token_urlsafe(24)
            cfg.save(update_fields=['meta_webhook_verify_token'])
        return cfg

    def _respuesta(self, request, cfg):
        data = _cfg_to_dict(cfg)
        data['webhooks_whatsapp'] = {
            'meta': request.build_absolute_uri('/api/notificaciones/whatsapp/webhook/meta/'),
            'twilio': request.build_absolute_uri('/api/notificaciones/whatsapp/webhook/twilio/'),
        }
        return Response(data)

    def get(self, request):
        if not _check_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        return self._respuesta(request, self._get_cfg())

    def patch(self, request):
        if not _check_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        cfg = self._get_cfg()
        campos_permitidos = set(CAMPOS_EMAIL + CAMPOS_WA + CAMPOS_MORA)

        datos = dict(request.data)
        if any(c in datos for c in CAMPOS_MORA):
            d1 = int(datos.get('dias_recordatorio_1', cfg.dias_recordatorio_1))
            d2 = int(datos.get('dias_recordatorio_2', cfg.dias_recordatorio_2))
            d3 = int(datos.get('dias_alerta_director', cfg.dias_alerta_director))
            if not (0 < d1 < d2 < d3):
                return Response(
                    {'error': 'Los días de recordatorio deben ser positivos y crecientes '
                              '(primer recordatorio < segundo aviso < alerta al director).'},
                    status=400,
                )

        for campo, valor in datos.items():
            if campo not in campos_permitidos:
                continue
            # Ignorar placeholders: '***' (formato viejo) y '••••xxxx' (formato nuevo)
            if campo in CAMPOS_SECRETOS and (valor == '***' or str(valor).startswith('••••')):
                continue
            setattr(cfg, campo, valor)
        cfg.save()
        return self._respuesta(request, cfg)


class PerfilEmailRemitenteView(APIView):
    """Config SMTP por área (cobranza / control_estudios)."""
    permission_classes = [permissions.IsAuthenticated]

    def _get_perfil(self, area):
        from .models import PerfilEmailRemitente
        areas_validas = dict(PerfilEmailRemitente.AREAS)
        if area not in areas_validas:
            return None
        perfil, _ = PerfilEmailRemitente.objects.get_or_create(area=area)
        return perfil

    def get(self, request, area):
        if not _check_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        perfil = self._get_perfil(area)
        if perfil is None:
            return Response({'error': 'Área inválida.'}, status=404)
        data = {campo: getattr(perfil, campo) for campo in CAMPOS_PERFIL_EMAIL}
        return Response(_ocultar_secretos(data, CAMPOS_SECRETOS))

    def patch(self, request, area):
        if not _check_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        perfil = self._get_perfil(area)
        if perfil is None:
            return Response({'error': 'Área inválida.'}, status=404)
        for campo, valor in request.data.items():
            if campo not in CAMPOS_PERFIL_EMAIL:
                continue
            if campo in CAMPOS_SECRETOS and (valor == '***' or str(valor).startswith('••••')):
                continue
            setattr(perfil, campo, valor)
        perfil.save()
        data = {campo: getattr(perfil, campo) for campo in CAMPOS_PERFIL_EMAIL}
        return Response(_ocultar_secretos(data, CAMPOS_SECRETOS))


class LogNotificacionesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not _check_rol(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        from .models import NotificacionLog
        qs = NotificacionLog.objects.all()
        for k in ('canal', 'estado', 'tipo'):
            v = request.query_params.get(k)
            if v:
                qs = qs.filter(**{k: v})
        page = max(1, int(request.query_params.get('page', 1)))
        size = min(50, int(request.query_params.get('page_size', 20)))
        total = qs.count()
        logs  = qs[(page - 1) * size: page * size]
        return Response({
            'total': total,
            'page': page,
            'page_size': size,
            'results': [
                {
                    'id': l.id,
                    'canal': l.canal,
                    'tipo': l.tipo,
                    'destinatario': l.destinatario,
                    'asunto': l.asunto,
                    'estado': l.estado,
                    'error_detalle': l.error_detalle,
                    'fecha_envio': l.fecha_envio,
                    'proveedor': l.proveedor,
                    'representante_cedula': l.representante_cedula,
                    'alumno_nombre': l.alumno_nombre,
                }
                for l in logs
            ],
        })


# ──────────────────────────────────────────────────────────────────────────────
# WEB PUSH — PORTAL DE REPRESENTANTES
# ──────────────────────────────────────────────────────────────────────────────

class SuscripcionPushView(APIView):
    """POST: crea o reactiva la suscripcion push del representante autenticado
    para el `endpoint` recibido (el mismo `endpoint` puede volver a suscribirse
    tras desactivarse, o quedar reasignado si el navegador se reutiliza con
    otra cuenta -- `endpoint` es unico en el modelo).
    DELETE: desactiva (soft) la suscripcion de ese endpoint.
    GET: estado agregado de la cuenta -- si tiene alguna suscripcion activa y
    los tipos activos (es una preferencia de cuenta, igual que en PATCH tipos/)."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from django.conf import settings
        from .models import SuscripcionPush
        rep_user = request.user.representante_portal
        suscripcion = SuscripcionPush.objects.filter(
            usuario_portal=rep_user, activa=True,
        ).order_by('-fecha_registro').first()
        # La clave pública va también aquí (además de config-colegio/): esa
        # respuesta pública la cachea el Service Worker (StaleWhileRevalidate)
        # y tras rotar el par VAPID puede llegar vieja; esta es autenticada y
        # nunca se cachea.
        return Response({
            'activa': bool(suscripcion),
            'tipos_activos': suscripcion.tipos_activos if suscripcion else [],
            'vapid_public_key': settings.VAPID_PUBLIC_KEY,
        })

    def post(self, request):
        from .models import SuscripcionPush, _tipos_push_default
        rep_user = request.user.representante_portal
        endpoint = (request.data.get('endpoint') or '').strip()
        keys = request.data.get('keys') or {}
        p256dh = keys.get('p256dh') or request.data.get('p256dh')
        auth = keys.get('auth') or request.data.get('auth')
        if not endpoint or not p256dh or not auth:
            return Response(
                {'error': 'Suscripción inválida: faltan endpoint o keys.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tipos = request.data.get('tipos') or _tipos_push_default()
        if not isinstance(tipos, list) or not set(tipos).issubset(TiposPushView.TIPOS_VALIDOS):
            return Response(
                {'error': f'`tipos` debe ser una lista dentro de {sorted(TiposPushView.TIPOS_VALIDOS)}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        suscripcion, _creada = SuscripcionPush.objects.update_or_create(
            endpoint=endpoint,
            defaults={
                'usuario_portal': rep_user,
                'p256dh': p256dh,
                'auth': auth,
                'activa': True,
                'tipos_activos': tipos,
            },
        )
        return Response({
            'id': suscripcion.id,
            'activa': suscripcion.activa,
            'tipos_activos': suscripcion.tipos_activos,
        }, status=status.HTTP_201_CREATED)

    def delete(self, request):
        from .models import SuscripcionPush
        rep_user = request.user.representante_portal
        endpoint = (request.data.get('endpoint') or '').strip()
        if not endpoint:
            return Response({'error': 'Falta endpoint.'}, status=status.HTTP_400_BAD_REQUEST)
        actualizadas = SuscripcionPush.objects.filter(
            endpoint=endpoint, usuario_portal=rep_user,
        ).update(activa=False)
        if not actualizadas:
            return Response({'error': 'Suscripción no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TiposPushView(APIView):
    """PATCH: actualiza los tipos de notificacion push activos (circular, nota,
    factura, mensaje) en todas las suscripciones activas del representante
    autenticado -- es una preferencia de cuenta, no por dispositivo."""
    authentication_classes = [PortalJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]

    TIPOS_VALIDOS = {'circular', 'nota', 'factura', 'mensaje'}

    def patch(self, request):
        from .models import SuscripcionPush
        rep_user = request.user.representante_portal
        tipos = request.data.get('tipos')
        if not isinstance(tipos, list) or not set(tipos).issubset(self.TIPOS_VALIDOS):
            return Response(
                {'error': f'`tipos` debe ser una lista dentro de {sorted(self.TIPOS_VALIDOS)}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        SuscripcionPush.objects.filter(usuario_portal=rep_user, activa=True).update(tipos_activos=tipos)
        return Response({'tipos_activos': tipos})


# ──────────────────────────────────────────────────────────────────────────────
# COBROS POR WHATSAPP
# ──────────────────────────────────────────────────────────────────────────────

def _sede_del_representante(cedula):
    """Devuelve la sede (id) de cualquier alumno activo de ese representante,
    o None si no se encuentra -- usada para aplicar filtrar_por_sede sobre un
    representante puntual (los endpoints de cobro trabajan por representante,
    no por alumno)."""
    from secretaria.models import Alumno
    alumno = Alumno.objects.filter(
        representante__cedula=cedula, activo=True,
    ).values_list('sede', flat=True).first()
    return alumno


def _grupo_moroso_de(request, representante_cedula):
    """Busca al representante entre los morosos agrupados, respetando
    filtrar_por_sede. Devuelve el dict del grupo o None si no está en mora
    o no es accesible para el usuario (otra sede)."""
    from django.utils import timezone
    from cobranza.views import ListaMorososView
    from .cobro_whatsapp import agrupar_morosos_por_representante

    hoy = timezone.localdate()
    qs = ListaMorososView._build_qs(hoy, buscar=representante_cedula, user=request.user)
    grupos = agrupar_morosos_por_representante(qs, hoy)
    for g in grupos:
        # Un grupo sin saldo (cuota marcada impaga pero ya cubierta) no se
        # cobra: evita mensajes con "REF. 0,00".
        if g['representante_cedula'] == representante_cedula and g['monto_total'] > 0:
            return g
    return None


class PlantillasWhatsAppView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    @staticmethod
    def _serializar(p):
        return {
            'id': p.id, 'nombre': p.nombre, 'tipo': p.tipo, 'cuerpo': p.cuerpo,
            'predeterminada': p.predeterminada, 'activa': p.activa,
            'ambito': p.ambito, 'area_cxc': p.area_cxc,
            'nombre_plantilla_meta': p.nombre_plantilla_meta,
            'idioma_meta': p.idioma_meta, 'orden_parametros_meta': p.orden_parametros_meta,
            'creada_en': p.creada_en, 'actualizada_en': p.actualizada_en,
        }

    def get(self, request):
        from .models import PlantillaWhatsApp
        plantillas = PlantillaWhatsApp.objects.filter(ambito='cobranza_escolar')
        return Response([self._serializar(p) for p in plantillas])

    def post(self, request):
        from .models import PlantillaWhatsApp
        nombre = (request.data.get('nombre') or '').strip()
        cuerpo = (request.data.get('cuerpo') or '').strip()
        if not nombre or not cuerpo:
            return Response({'error': 'nombre y cuerpo son requeridos.'}, status=400)
        plantilla = PlantillaWhatsApp.objects.create(
            nombre=nombre,
            tipo=request.data.get('tipo', 'personalizada'),
            cuerpo=cuerpo,
            predeterminada=bool(request.data.get('predeterminada', False)),
            activa=bool(request.data.get('activa', True)),
            ambito='cobranza_escolar',
            nombre_plantilla_meta=request.data.get('nombre_plantilla_meta', ''),
            idioma_meta=request.data.get('idioma_meta', 'es'),
            orden_parametros_meta=request.data.get('orden_parametros_meta', []),
        )
        return Response(self._serializar(plantilla), status=status.HTTP_201_CREATED)


class PlantillaWhatsAppDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def _get(self, pk):
        from .models import PlantillaWhatsApp
        return PlantillaWhatsApp.objects.filter(pk=pk, ambito='cobranza_escolar').first()

    def get(self, request, pk):
        plantilla = self._get(pk)
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        return Response(PlantillasWhatsAppView._serializar(plantilla))

    def patch(self, request, pk):
        plantilla = self._get(pk)
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        campos = ['nombre', 'tipo', 'cuerpo', 'predeterminada', 'activa',
                  'nombre_plantilla_meta', 'idioma_meta', 'orden_parametros_meta']
        for campo in campos:
            if campo in request.data:
                setattr(plantilla, campo, request.data[campo])
        if not (plantilla.nombre or '').strip() or not (plantilla.cuerpo or '').strip():
            return Response({'error': 'nombre y cuerpo no pueden quedar vacíos.'}, status=400)
        plantilla.save()
        return Response(PlantillasWhatsAppView._serializar(plantilla))

    def delete(self, request, pk):
        plantilla = self._get(pk)
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        plantilla.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class VariablesPlantillaWhatsAppView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request):
        from .cobro_whatsapp import TOKENS_DISPONIBLES
        return Response(TOKENS_DISPONIBLES)


class PlantillasWhatsAppCxcView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsCajeroOAdmin]

    def get(self, request):
        from .models import PlantillaWhatsApp
        area = (request.query_params.get('area') or '').strip()
        qs = PlantillaWhatsApp.objects.filter(ambito='cantina_libreria')
        if area in ('cantina', 'libreria'):
            qs = qs.filter(area_cxc__in=('todas', area))
        return Response([PlantillasWhatsAppView._serializar(p) for p in qs])

    def post(self, request):
        if not EsAdminCantina().has_permission(request, self):
            return Response({'error': 'Solo un administrador puede crear plantillas.'}, status=403)
        from .models import PlantillaWhatsApp
        nombre = (request.data.get('nombre') or '').strip()
        cuerpo = (request.data.get('cuerpo') or '').strip()
        area = request.data.get('area_cxc', 'todas')
        if not nombre or not cuerpo:
            return Response({'error': 'nombre y cuerpo son requeridos.'}, status=400)
        if area not in dict(PlantillaWhatsApp.AREAS_CXC):
            return Response({'error': 'Área inválida.'}, status=400)
        plantilla = PlantillaWhatsApp.objects.create(
            nombre=nombre, tipo=request.data.get('tipo', 'personalizada'), cuerpo=cuerpo,
            predeterminada=bool(request.data.get('predeterminada', False)),
            activa=bool(request.data.get('activa', True)), ambito='cantina_libreria', area_cxc=area,
        )
        return Response(PlantillasWhatsAppView._serializar(plantilla), status=status.HTTP_201_CREATED)


class PlantillaWhatsAppCxcDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsAdminCantina]

    def _get(self, pk):
        from .models import PlantillaWhatsApp
        return PlantillaWhatsApp.objects.filter(pk=pk, ambito='cantina_libreria').first()

    def patch(self, request, pk):
        plantilla = self._get(pk)
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        for campo in ('nombre', 'tipo', 'cuerpo', 'predeterminada', 'activa', 'area_cxc'):
            if campo in request.data:
                setattr(plantilla, campo, request.data[campo])
        if not (plantilla.nombre or '').strip() or not (plantilla.cuerpo or '').strip():
            return Response({'error': 'nombre y cuerpo no pueden quedar vacíos.'}, status=400)
        if plantilla.area_cxc not in dict(plantilla.AREAS_CXC):
            return Response({'error': 'Área inválida.'}, status=400)
        plantilla.save()
        return Response(PlantillasWhatsAppView._serializar(plantilla))

    def delete(self, request, pk):
        plantilla = self._get(pk)
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        plantilla.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class VariablesPlantillaWhatsAppCxcView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsCajeroOAdmin]

    def get(self, request):
        from .recordatorios_cxc import TOKENS_CXC
        return Response(TOKENS_CXC)


class PrevisualizarCobroWhatsAppCxcView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsCajeroOAdmin]

    def post(self, request):
        from .models import PlantillaWhatsApp
        from .recordatorios_cxc import obtener_contexto_cxc, renderizar_recordatorio, hubo_envio_reciente
        tipo = request.data.get('titular_tipo', 'representante')
        titular_id = request.data.get('titular_id')
        plantilla = PlantillaWhatsApp.objects.filter(
            pk=request.data.get('plantilla_id'), ambito='cantina_libreria', activa=True,
        ).first()
        if tipo not in ('representante', 'personal', 'otro') or not titular_id:
            return Response({'error': 'titular_tipo y titular_id son requeridos.'}, status=400)
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada o inactiva.'}, status=404)
        contexto = obtener_contexto_cxc(tipo, titular_id)
        if not contexto:
            return Response({'error': 'La cuenta no tiene deuda pendiente.'}, status=404)
        if not contexto['monto_historico_disponible']:
            return Response({
                'error': contexto['error_historico'],
                'codigo': 'MONTO_HISTORICO_NO_DISPONIBLE',
                'cargos_sin_tasa': contexto['cargos_sin_tasa_historica'],
            }, status=422)
        return Response({
            'mensaje': renderizar_recordatorio(contexto, plantilla),
            'telefono': contexto['telefono'], 'telefono_valido': bool(contexto['telefono']),
            'monto_total': str(contexto['saldo_total']),
            'saldo_cantina': str(contexto['saldo_cantina']),
            'saldo_libreria': str(contexto['saldo_libreria']),
            'monto_total_bs': str(contexto['saldo_total_bs']),
            'saldo_cantina_bs': str(contexto['saldo_cantina_bs']),
            'saldo_libreria_bs': str(contexto['saldo_libreria_bs']),
            'monto_historico_disponible': True,
            'dias_atraso': contexto['dias_atraso'],
            'envio_reciente': hubo_envio_reciente(tipo, titular_id),
        })


class RegistrarEnvioManualCobroWhatsAppCxcView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsCajeroOAdmin]

    def post(self, request):
        from .models import NotificacionLog, PlantillaWhatsApp
        from .recordatorios_cxc import obtener_contexto_cxc, hubo_envio_reciente
        tipo = request.data.get('titular_tipo', 'representante')
        titular_id = request.data.get('titular_id')
        mensaje = (request.data.get('mensaje') or '').strip()
        confirmar = bool(request.data.get('confirmar', False))
        plantilla = PlantillaWhatsApp.objects.filter(
            pk=request.data.get('plantilla_id'), ambito='cantina_libreria', activa=True,
        ).first()
        if tipo not in ('representante', 'personal', 'otro') or not titular_id or not mensaje or not plantilla:
            return Response({'error': 'Datos de envío incompletos.'}, status=400)
        contexto = obtener_contexto_cxc(tipo, titular_id)
        if not contexto:
            return Response({'error': 'La cuenta no tiene deuda pendiente.'}, status=404)
        if not contexto['monto_historico_disponible']:
            return Response({
                'error': contexto['error_historico'],
                'codigo': 'MONTO_HISTORICO_NO_DISPONIBLE',
                'cargos_sin_tasa': contexto['cargos_sin_tasa_historica'],
            }, status=422)
        if not contexto['telefono']:
            return Response({'error': 'El titular no tiene un teléfono válido registrado.'}, status=400)
        if hubo_envio_reciente(tipo, titular_id) and not confirmar:
            return Response({
                'error': 'Ya se envió un recordatorio a esta cuenta en las últimas 24 horas.',
                'requiere_confirmacion': True,
            }, status=409)
        log = NotificacionLog.objects.create(
            canal='whatsapp', tipo='cobro_cxc_whatsapp', modo='manual', estado='enviado',
            destinatario=contexto['telefono'], asunto=f'{tipo}:{titular_id}', mensaje=mensaje[:4000],
            representante_cedula=contexto['cedula'], alumno_nombre=', '.join(contexto['alumnos']),
            proveedor='wa.me',
        )
        return Response({'id': log.id, 'fecha_envio': log.fecha_envio}, status=status.HTTP_201_CREATED)


def _puede_editar_plantillas_aviso(request):
    # Mismos roles que revisan comprobantes del portal (portal/views.py).
    return getattr(getattr(request.user, 'perfil', None), 'rol', '') in (
        'director', 'sistemas', 'administrador', 'cobranza')


def _serializar_plantilla_aviso(p):
    return {'id': p.id, 'clave': p.clave, 'nombre': p.nombre, 'asunto': p.asunto,
            'cuerpo': p.cuerpo, 'activa': p.activa, 'actualizada_en': p.actualizada_en}


class PlantillasAvisoView(APIView):
    """GET /api/notificaciones/plantillas-aviso/ — plantillas sembradas +
    tokens disponibles. No se crean ni se borran desde la UI."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not _puede_editar_plantillas_aviso(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        from .models import PlantillaAviso
        from .plantillas_aviso import TOKENS_AVISO
        return Response({
            'plantillas': [_serializar_plantilla_aviso(p) for p in PlantillaAviso.objects.all()],
            'tokens': TOKENS_AVISO,
        })


class PlantillaAvisoDetailView(APIView):
    """PATCH /api/notificaciones/plantillas-aviso/<id>/ — asunto, cuerpo, activa."""
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        if not _puede_editar_plantillas_aviso(request):
            return Response({'error': 'Sin permiso.'}, status=403)
        from .models import PlantillaAviso
        plantilla = PlantillaAviso.objects.filter(pk=pk).first()
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        campos = {}
        for campo in ('asunto', 'cuerpo'):
            if campo in request.data:
                valor = (request.data.get(campo) or '').strip()
                if not valor:
                    campos[campo] = 'No puede quedar vacío.'
                elif campo == 'asunto' and len(valor) > 255:
                    campos[campo] = 'Máximo 255 caracteres.'
                else:
                    setattr(plantilla, campo, valor)
        if 'activa' in request.data:
            valor = request.data.get('activa')
            plantilla.activa = valor if isinstance(valor, bool) else str(valor).lower() in ('1', 'true')
        if campos:
            return Response({'error': 'Revise la plantilla.', 'campos': campos}, status=400)
        plantilla.save()
        return Response(_serializar_plantilla_aviso(plantilla))


def _registrar_en_cobranza(request, cedula, mensaje, log_id):
    """El cobro enviado queda como gestión en las deudas abiertas de Cobranza Inteligente."""
    from cobranza.gestion import registrar_cobro_whatsapp
    from secretaria.models import Representante
    rep = Representante.objects.filter(cedula=cedula).first()
    if rep:
        registrar_cobro_whatsapp(rep.id, request.user, mensaje, log_id)


class PrevisualizarCobroWhatsAppView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request):
        from .models import PlantillaWhatsApp
        from .services import _normalizar_telefono
        from .cobro_whatsapp import renderizar_mensaje_cobro, hubo_envio_reciente, ultimo_envio

        cedula = (request.data.get('representante_cedula') or '').strip()
        plantilla_id = request.data.get('plantilla_id')
        if not cedula or not plantilla_id:
            return Response({'error': 'representante_cedula y plantilla_id son requeridos.'}, status=400)

        plantilla = PlantillaWhatsApp.objects.filter(pk=plantilla_id, ambito='cobranza_escolar').first()
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)

        grupo = _grupo_moroso_de(request, cedula)
        if not grupo:
            return Response(
                {'error': 'El representante no tiene deuda vencida o no es accesible para su sede.'},
                status=404,
            )

        mensaje = renderizar_mensaje_cobro(grupo, plantilla)
        telefono = _normalizar_telefono(grupo['representante_telefono'])
        log = ultimo_envio(cedula)

        return Response({
            'mensaje': mensaje,
            'telefono': telefono,
            'telefono_valido': bool(telefono),
            'monto_total': str(grupo['monto_total']),
            'meses_total': grupo['meses_total'],
            'dias_atraso_max': grupo['dias_atraso_max'],
            'subtotal_principal': str(grupo.get('subtotal_principal', 0)),
            'subtotal_recargos': str(grupo.get('subtotal_recargos', 0)),
            'mensualidades': [
                {'alumno': m['alumno'], 'mes': m['mes'], 'anio': m['anio'],
                 'principal_usd': str(m['principal_usd']), 'recargo_usd': str(m['recargo_usd'])}
                for m in grupo.get('mensualidades', [])
            ],
            'alumnos': [
                {
                    'nombre': a['nombre'],
                    'monto_adeudado': str(a['monto_adeudado']),
                    'meses_adeudados': a['meses_adeudados'],
                    'dias_atraso': a['dias_atraso'],
                }
                for a in grupo['alumnos']
            ],
            'envio_reciente': hubo_envio_reciente(cedula),
            'ultimo_envio_fecha': log.fecha_envio if log else None,
        })


class RegistrarEnvioManualCobroWhatsAppView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request):
        from .models import NotificacionLog
        from .services import _normalizar_telefono
        from .cobro_whatsapp import hubo_envio_reciente

        cedula = (request.data.get('representante_cedula') or '').strip()
        mensaje = (request.data.get('mensaje') or '').strip()
        confirmar = bool(request.data.get('confirmar', False))
        if not cedula or not mensaje:
            return Response({'error': 'representante_cedula y mensaje son requeridos.'}, status=400)

        grupo = _grupo_moroso_de(request, cedula)
        if not grupo:
            return Response(
                {'error': 'El representante no tiene deuda vencida o no es accesible para su sede.'},
                status=404,
            )
        telefono = _normalizar_telefono(grupo['representante_telefono'])
        if not telefono:
            return Response({'error': 'El representante no tiene un teléfono válido registrado.'}, status=400)

        if hubo_envio_reciente(cedula) and not confirmar:
            return Response(
                {'error': 'Ya se envió un cobro a este representante en las últimas 24 horas.',
                 'requiere_confirmacion': True},
                status=409,
            )

        log = NotificacionLog.objects.create(
            canal='whatsapp', tipo='cobro_whatsapp', modo='manual', estado='enviado',
            destinatario=telefono, mensaje=mensaje[:4000],
            representante_cedula=cedula,
            alumno_nombre=', '.join(a['nombre'] for a in grupo['alumnos']),
            proveedor='wa.me',
        )
        _registrar_en_cobranza(request, cedula, mensaje, log.id)
        return Response({'id': log.id, 'fecha_envio': log.fecha_envio}, status=status.HTTP_201_CREATED)


class EnviarCobroWhatsAppView(APIView):
    """Modo B: envío automático vía API con plantilla aprobada por Meta.
    Solo funciona si WhatsApp está activo en la configuración Y la plantilla
    elegida tiene `nombre_plantilla_meta` cargado -- si no, el frontend debe
    usar el envío manual (RegistrarEnvioManualCobroWhatsAppView)."""
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request):
        from .models import PlantillaWhatsApp, ConfiguracionNotificaciones, NotificacionLog
        from .services import enviar_whatsapp
        from .cobro_whatsapp import _monto_cobro, renderizar_mensaje_cobro, hubo_envio_reciente

        cedula = (request.data.get('representante_cedula') or '').strip()
        plantilla_id = request.data.get('plantilla_id')
        confirmar = bool(request.data.get('confirmar', False))
        if not cedula or not plantilla_id:
            return Response({'error': 'representante_cedula y plantilla_id son requeridos.'}, status=400)

        cfg = ConfiguracionNotificaciones.objects.filter(pk=1).first()
        if not (cfg and cfg.whatsapp_activo):
            return Response(
                {'error': 'WhatsApp automático no está activo. Use el envío manual (enlace wa.me).'},
                status=400,
            )
        plantilla = PlantillaWhatsApp.objects.filter(pk=plantilla_id, ambito='cobranza_escolar').first()
        if not plantilla:
            return Response({'error': 'Plantilla no encontrada.'}, status=404)
        if not plantilla.nombre_plantilla_meta:
            return Response(
                {'error': 'Esta plantilla no tiene una plantilla de Meta aprobada asociada. '
                          'Use el envío manual (enlace wa.me).'},
                status=400,
            )

        grupo = _grupo_moroso_de(request, cedula)
        if not grupo:
            return Response(
                {'error': 'El representante no tiene deuda vencida o no es accesible para su sede.'},
                status=404,
            )
        if hubo_envio_reciente(cedula) and not confirmar:
            return Response(
                {'error': 'Ya se envió un cobro a este representante en las últimas 24 horas.',
                 'requiere_confirmacion': True},
                status=409,
            )

        mensaje = renderizar_mensaje_cobro(grupo, plantilla)
        ok = enviar_whatsapp(
            grupo['representante_telefono'], mensaje, tipo='cobro_whatsapp',
            representante_cedula=cedula,
            alumno_nombre=', '.join(a['nombre'] for a in grupo['alumnos']),
            template_data={
                'nombre': plantilla.nombre_plantilla_meta,
                'idioma': plantilla.idioma_meta,
                # Mismo formato que el cuerpo manual: 'REF. 60,00 (Bs. …)'.
                'parametros': [grupo['representante_nombre'], _monto_cobro(grupo['monto_total'])],
            },
        )
        if not ok:
            return Response({'error': 'No se pudo enviar el mensaje. Revise la configuración de WhatsApp.'},
                             status=502)

        log = NotificacionLog.objects.filter(
            canal='whatsapp', tipo='cobro_whatsapp', representante_cedula=cedula,
        ).order_by('-fecha_envio').first()
        if log:
            log.modo = 'automatico'
            log.save(update_fields=['modo'])
        _registrar_en_cobranza(request, cedula, mensaje, log.id if log else None)
        return Response({'id': log.id if log else None, 'estado': 'enviado'})


class SuscripcionPushUsuarioView(APIView):
    """Web Push de usuarios del panel (administrativos y docentes), con el JWT
    del panel. GET: estado de la cuenta + clave pública VAPID. POST: crea o
    reactiva la suscripción del `endpoint` (unico: si el navegador cambia de
    cuenta queda reasignado). DELETE: desactiva (soft) ese endpoint."""
    permission_classes = [permissions.IsAuthenticated]

    TIPOS_VALIDOS = {'mensaje', 'comprobante'}

    def get(self, request):
        from django.conf import settings
        from .models import SuscripcionPushUsuario
        s = SuscripcionPushUsuario.objects.filter(
            usuario=request.user, activa=True).order_by('-fecha_registro').first()
        return Response({
            'activa': bool(s),
            'tipos_activos': s.tipos_activos if s else [],
            'vapid_public_key': settings.VAPID_PUBLIC_KEY,
        })

    def post(self, request):
        from .models import SuscripcionPushUsuario, _tipos_push_usuario_default
        endpoint = (request.data.get('endpoint') or '').strip()
        keys = request.data.get('keys') or {}
        p256dh, auth = keys.get('p256dh'), keys.get('auth')
        if not endpoint or not p256dh or not auth:
            return Response({'error': 'Suscripción inválida: faltan endpoint o keys.'},
                            status=status.HTTP_400_BAD_REQUEST)
        tipos = request.data.get('tipos') or _tipos_push_usuario_default()
        if not isinstance(tipos, list) or not set(tipos).issubset(self.TIPOS_VALIDOS):
            return Response({'error': f'`tipos` debe estar dentro de {sorted(self.TIPOS_VALIDOS)}.'},
                            status=status.HTTP_400_BAD_REQUEST)
        s, _ = SuscripcionPushUsuario.objects.update_or_create(
            endpoint=endpoint,
            defaults={'usuario': request.user, 'p256dh': p256dh, 'auth': auth,
                      'activa': True, 'tipos_activos': tipos},
        )
        return Response({'id': s.id, 'activa': s.activa, 'tipos_activos': s.tipos_activos},
                        status=status.HTTP_201_CREATED)

    def delete(self, request):
        from .models import SuscripcionPushUsuario
        endpoint = (request.data.get('endpoint') or '').strip()
        if not endpoint:
            return Response({'error': 'Falta endpoint.'}, status=status.HTTP_400_BAD_REQUEST)
        if not SuscripcionPushUsuario.objects.filter(
                endpoint=endpoint, usuario=request.user).update(activa=False):
            return Response({'error': 'Suscripción no encontrada.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WebhookMetaWhatsAppView(APIView):
    """
    Webhook de Meta Cloud API para mensajes ENTRANTES.
    GET: verificación de la suscripción (hub.verify_token == el token de Configuración).
    POST: exige X-Hub-Signature-256 firmada con el App Secret de Configuración. Siempre 200 si la
    firma es válida, para que Meta no reintente por un mensaje que no se pudo asociar.
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from django.http import HttpResponse
        from .whatsapp_entrante import token_verificacion_meta
        token = token_verificacion_meta()
        p = request.query_params
        if p.get('hub.mode') == 'subscribe' and token and p.get('hub.verify_token') == token:
            return HttpResponse(p.get('hub.challenge', ''), content_type='text/plain')
        return Response(status=status.HTTP_403_FORBIDDEN)

    def post(self, request):
        import json
        from .whatsapp_entrante import firma_meta_valida, procesar_meta
        cuerpo = request.body
        if not firma_meta_valida(cuerpo, request.headers.get('X-Hub-Signature-256', '')):
            return Response(status=status.HTTP_403_FORBIDDEN)
        try:
            payload = json.loads(cuerpo or b'{}')
        except ValueError:
            return Response(status=status.HTTP_400_BAD_REQUEST)
        return Response({'recibidos': procesar_meta(payload)})


class WebhookTwilioWhatsAppView(APIView):
    """Webhook de Twilio para mensajes ENTRANTES (exige X-Twilio-Signature)."""
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        from django.http import HttpResponse
        from .whatsapp_entrante import firma_twilio_valida, procesar_twilio
        parametros = request.POST.dict()
        if not firma_twilio_valida(request.build_absolute_uri(), parametros,
                                   request.headers.get('X-Twilio-Signature', '')):
            return Response(status=status.HTTP_403_FORBIDDEN)
        procesar_twilio(parametros)
        # TwiML vacío: no se responde automáticamente al representante.
        return HttpResponse('<Response></Response>', content_type='text/xml')


def _representante_accesible(user, cedula):
    """El representante tiene algún alumno en una sede que el usuario puede ver."""
    from cobranza.permissions import sedes_permitidas_ids
    from secretaria.models import Alumno
    permitidas = sedes_permitidas_ids(user)
    if permitidas is None:
        return True
    return Alumno.objects.filter(representante__cedula=cedula, sede_id__in=permitidas).exists()


class AdjuntoWhatsAppView(APIView):
    """GET /api/notificaciones/whatsapp/adjuntos/<id>/ — archivo que mandó un representante (solo personal de cobranza)."""
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request, pk):
        from django.http import FileResponse
        from .models import NotificacionLog
        from .whatsapp_entrante import TIPO_ENTRANTE
        log = NotificacionLog.objects.filter(pk=pk, tipo=TIPO_ENTRANTE).exclude(adjunto='').first()
        if log is None or not _representante_accesible(request.user, log.representante_cedula):
            return Response(status=status.HTTP_404_NOT_FOUND)
        return FileResponse(log.adjunto.open('rb'), content_type=log.adjunto_tipo or 'application/octet-stream')
