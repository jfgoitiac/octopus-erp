from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from authentication.models import PerfilUsuario
from cantina.models import CargoCantina, ClienteCantina, VentaCantina
from notificaciones.models import NotificacionLog, PlantillaWhatsApp


User = get_user_model()


class RecordatoriosCxcTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='cajero_cxc', password='clave-segura-123')
        PerfilUsuario.objects.update_or_create(
            user=self.user, defaults={'rol': 'cajero', 'esta_activo': True},
        )
        self.user.refresh_from_db()
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.cliente = ClienteCantina.objects.create(
            nombre='Jose', apellido='García', documento='V123', telefono='04141234567', tipo='personal',
        )
        venta = VentaCantina.objects.create(
            cajero=self.user, cliente=self.cliente, area='libreria', total_usd=Decimal('12.00'),
            tasa_aplicada=Decimal('40.00'), total_ves=Decimal('480.00'),
            metodo_pago='credito_representante',
        )
        CargoCantina.objects.create(
            cliente=self.cliente, venta=venta, area='libreria', monto_usd=Decimal('12.00'),
        )
        self.plantilla = PlantillaWhatsApp.objects.create(
            nombre='CxC prueba', ambito='cantina_libreria', area_cxc='todas', activa=True,
            cuerpo='Hola {{titular.nombre}}: {{deuda.total}} / {{deuda.libreria}}',
        )

    def test_previsualiza_deuda_de_cliente(self):
        respuesta = self.client.post('/api/notificaciones/cobro-cxc-whatsapp/previsualizar/', {
            'titular_tipo': 'personal', 'titular_id': self.cliente.id,
            'plantilla_id': self.plantilla.id,
        }, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertIn('Jose García', respuesta.data['mensaje'])
        self.assertEqual(Decimal(respuesta.data['saldo_libreria']), Decimal('12.00'))
        self.assertTrue(respuesta.data['telefono_valido'])

    def test_registra_envio_y_bloquea_duplicado(self):
        payload = {
            'titular_tipo': 'personal', 'titular_id': self.cliente.id,
            'plantilla_id': self.plantilla.id, 'mensaje': 'Recordatorio de prueba',
        }
        primero = self.client.post('/api/notificaciones/cobro-cxc-whatsapp/registrar-envio-manual/', payload, format='json')
        segundo = self.client.post('/api/notificaciones/cobro-cxc-whatsapp/registrar-envio-manual/', payload, format='json')
        self.assertEqual(primero.status_code, 201, primero.content)
        self.assertEqual(segundo.status_code, 409, segundo.content)
        self.assertTrue(NotificacionLog.objects.filter(tipo='cobro_cxc_whatsapp').exists())

    def test_cajero_no_puede_crear_plantillas(self):
        respuesta = self.client.post('/api/notificaciones/plantillas-whatsapp-cxc/', {
            'nombre': 'No permitida', 'cuerpo': 'Texto',
        }, format='json')
        self.assertEqual(respuesta.status_code, 403, respuesta.content)
