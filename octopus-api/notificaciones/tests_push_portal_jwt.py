"""
Suscripción Web Push del portal con un JWT REAL (sin force_authenticate).

Los tests de tests.py usan force_authenticate, que se salta
PortalJWTAuthentication.authenticate() y por lo tanto el bloqueo de
`debe_cambiar_password`. Así nunca se vio que un representante recién
activado (contraseña temporal) recibía un 401 al pulsar "Activar
notificaciones": el portal le ofrecía el push en la pantalla de cambio de
contraseña, justo donde el backend todavía bloquea el resto de la API.
"""
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import SuscripcionPush
from .tests import crear_representante_con_portal

URL = '/api/portal/notificaciones/push/suscribir/'
PAYLOAD = {
    'endpoint': 'https://fcm.googleapis.com/fcm/send/jwt-real',
    'keys': {'p256dh': 'clave-p256dh', 'auth': 'clave-auth'},
}


class SuscripcionPushConJWTRealTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.rep, self.user, self.rep_user = crear_representante_con_portal('V7777', 'rep7@example.com')

    def _login(self):
        resp = self.client.post(
            '/api/portal/token/',
            {'cedula_o_email': 'V7777', 'contrasena': 'clave-segura-123'}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
        return resp.data

    def test_con_contrasena_temporal_el_push_queda_bloqueado_hasta_cambiarla(self):
        self.rep_user.debe_cambiar_password = True
        self.rep_user.save(update_fields=['debe_cambiar_password'])
        datos = self._login()
        self.assertTrue(datos['debe_cambiar_password'])

        resp = self.client.post(URL, PAYLOAD, format='json')
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.data['code'], 'debe_cambiar_password')
        self.assertFalse(SuscripcionPush.objects.exists())

        cambio = self.client.post('/api/portal/cambiar-contrasena/', {
            'contrasena_actual': 'clave-segura-123',
            'contrasena_nueva': 'otra-clave-456',
            'confirmar': 'otra-clave-456',
        }, format='json')
        self.assertEqual(cambio.status_code, 200, cambio.content)

        # El mismo access token sirve apenas se cambia la contraseña.
        resp = self.client.post(URL, PAYLOAD, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertTrue(SuscripcionPush.objects.get(endpoint=PAYLOAD['endpoint']).activa)

    @override_settings(VAPID_PUBLIC_KEY='clave-publica-actual')
    def test_estado_devuelve_la_clave_vapid_vigente(self):
        # La clave de config-colegio/ pasa por el cache del Service Worker
        # (StaleWhileRevalidate): tras rotar el par VAPID puede llegar vieja.
        self._login()
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['vapid_public_key'], 'clave-publica-actual')
