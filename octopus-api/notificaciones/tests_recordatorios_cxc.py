from datetime import timedelta
from decimal import Decimal
import importlib
from io import StringIO

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from authentication.models import PerfilUsuario
from cantina.models import (
    CargoCantina,
    CategoriaProducto,
    ClienteCantina,
    DetalleVentaCantina,
    ProductoCantina,
    TasaCantina,
    VentaCantina,
)
from cobranza.models import TasaCambio
from notificaciones.cobro_whatsapp import renderizar_mensaje_cobro
from notificaciones.models import NotificacionLog, PlantillaWhatsApp
from secretaria.models import Alumno, Representante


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

        self.cat_libreria = CategoriaProducto.objects.create(nombre='Útiles', area='libreria')
        self.cat_cantina = CategoriaProducto.objects.create(nombre='Desayunos', area='cantina')
        self.cuaderno = ProductoCantina.objects.create(
            nombre='Cuaderno', categoria=self.cat_libreria, precio=Decimal('4.00'), area='libreria',
        )
        self.lapiz = ProductoCantina.objects.create(
            nombre='Lápiz', categoria=self.cat_libreria, precio=Decimal('1.00'), area='libreria',
        )
        self.empanada = ProductoCantina.objects.create(
            nombre='Empanada', categoria=self.cat_cantina, precio=Decimal('2.00'), area='cantina',
        )

        self.cliente = ClienteCantina.objects.create(
            nombre='José', apellido='García', documento='V123', telefono='04141234567', tipo='personal',
        )
        self.venta_libreria = VentaCantina.objects.create(
            cajero=self.user, cliente=self.cliente, area='libreria',
            total_usd=Decimal('9.00'), tasa_aplicada=Decimal('40.00'), total_ves=Decimal('360.00'),
            metodo_pago='credito_representante',
        )
        DetalleVentaCantina.objects.create(
            venta=self.venta_libreria, producto=self.cuaderno,
            cantidad=2, precio_unitario=Decimal('4.00'), subtotal=Decimal('8.00'),
        )
        DetalleVentaCantina.objects.create(
            venta=self.venta_libreria, producto=self.lapiz,
            cantidad=1, precio_unitario=Decimal('1.00'), subtotal=Decimal('1.00'),
        )
        self.cargo_libreria = CargoCantina.objects.create(
            cliente=self.cliente, venta=self.venta_libreria, area='libreria', monto_usd=Decimal('9.00'),
        )

        self.plantilla_default = PlantillaWhatsApp.objects.get(
            ambito='cantina_libreria', nombre='Recordatorio amable de consumo',
        )
        self.plantilla_legacy = PlantillaWhatsApp.objects.create(
            nombre='CxC legacy', ambito='cantina_libreria', area_cxc='todas', activa=True,
            cuerpo='Hola {{titular.nombre}}: {{deuda.total}} / {{deuda.libreria}}\n{{deuda.detalle}}',
        )

    def _previsualizar(self, titular_tipo, titular_id, plantilla_id=None):
        return self.client.post('/api/notificaciones/cobro-cxc-whatsapp/previsualizar/', {
            'titular_tipo': titular_tipo,
            'titular_id': titular_id,
            'plantilla_id': plantilla_id or self.plantilla_default.id,
        }, format='json')

    def _assert_solo_bolivares(self, mensaje):
        self.assertIn('Bs.', mensaje)
        for prohibido in ('USD', '$', 'REF', 'tasa', 'Tasa', 'BCV'):
            self.assertNotIn(prohibido, mensaje)

    def test_previsualiza_formato_esperado_con_productos_y_solo_bolivares(self):
        respuesta = self._previsualizar('personal', self.cliente.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        esperado = (
            'Hola José García.\n\n'
            'Tienes los siguientes consumos pendientes:\n\n'
            '*Librería*\n'
            '• 2 × Cuaderno — Bs. 320,00\n'
            '• 1 × Lápiz — Bs. 40,00\n\n'
            '*Total pendiente: Bs. 360,00*'
        )
        self.assertEqual(respuesta.data['mensaje'], esperado)
        self._assert_solo_bolivares(respuesta.data['mensaje'])
        self.assertEqual(Decimal(respuesta.data['monto_total_bs']), Decimal('360.00'))
        self.assertEqual(Decimal(respuesta.data['saldo_libreria_bs']), Decimal('360.00'))
        self.assertEqual(Decimal(respuesta.data['saldo_cantina_bs']), Decimal('0.00'))
        self.assertTrue(respuesta.data['telefono_valido'])

    def test_cambiar_tasa_vigente_no_altera_mensaje_historico(self):
        TasaCambio.objects.create(valor_bs=Decimal('99.50'))
        TasaCantina.objects.create(valor_bs=Decimal('120.00'), fuente='manual')
        antes = self._previsualizar('personal', self.cliente.id).data['mensaje']

        TasaCambio.objects.create(valor_bs=Decimal('250.00'))
        TasaCantina.objects.create(valor_bs=Decimal('300.00'), fuente='manual')
        despues = self._previsualizar('personal', self.cliente.id).data['mensaje']

        self.assertEqual(antes, despues)
        self.assertIn('Bs. 320,00', despues)
        self.assertIn('Bs. 40,00', despues)
        self.assertIn('Bs. 360,00', despues)
        self._assert_solo_bolivares(despues)

    def test_cambiar_precio_actual_del_producto_no_altera_venta_historica(self):
        antes = self._previsualizar('personal', self.cliente.id).data['mensaje']
        self.cuaderno.precio = Decimal('15.00')
        self.cuaderno.save(update_fields=['precio'])
        self.lapiz.precio = Decimal('5.00')
        self.lapiz.save(update_fields=['precio'])
        despues = self._previsualizar('personal', self.cliente.id).data['mensaje']

        self.assertEqual(antes, despues)
        self.assertIn('• 2 × Cuaderno — Bs. 320,00', despues)
        self.assertIn('• 1 × Lápiz — Bs. 40,00', despues)

    def test_agrupa_correctamente_cantina_y_libreria_con_tasas_distintas(self):
        venta_cantina = VentaCantina.objects.create(
            cajero=self.user, cliente=self.cliente, area='cantina',
            total_usd=Decimal('4.00'), tasa_aplicada=Decimal('50.00'), total_ves=Decimal('200.00'),
            metodo_pago='credito_representante',
        )
        DetalleVentaCantina.objects.create(
            venta=venta_cantina, producto=self.empanada,
            cantidad=2, precio_unitario=Decimal('2.00'), subtotal=Decimal('4.00'),
        )
        CargoCantina.objects.create(
            cliente=self.cliente, venta=venta_cantina, area='cantina', monto_usd=Decimal('4.00'),
        )

        respuesta = self._previsualizar('personal', self.cliente.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        mensaje = respuesta.data['mensaje']
        self.assertIn('*Cantina*\n• 2 × Empanada — Bs. 200,00', mensaje)
        self.assertIn('*Librería*\n• 2 × Cuaderno — Bs. 320,00\n• 1 × Lápiz — Bs. 40,00', mensaje)
        self.assertIn('*Total pendiente: Bs. 560,00*', mensaje)
        self.assertEqual(Decimal(respuesta.data['saldo_cantina_bs']), Decimal('200.00'))
        self.assertEqual(Decimal(respuesta.data['saldo_libreria_bs']), Decimal('360.00'))
        self.assertEqual(Decimal(respuesta.data['monto_total_bs']), Decimal('560.00'))
        self._assert_solo_bolivares(mensaje)

    def test_maneja_representante_con_varios_alumnos(self):
        rep = Representante.objects.create(
            cedula='V12345678', nombre='María', apellido='López',
            telefono='04129876543', correo='maria@ejemplo.com', direccion='Av. Principal',
        )
        a1 = Alumno.objects.create(
            cedula_escolar='CE001', nombre='Ana', apellido='López',
            representante=rep, grado_seccion='3ro A',
        )
        a2 = Alumno.objects.create(
            cedula_escolar='CE002', nombre='Luis', apellido='López',
            representante=rep, grado_seccion='5to B',
        )
        v1 = VentaCantina.objects.create(
            cajero=self.user, representante=rep, alumno=a1, area='cantina',
            total_usd=Decimal('2.00'), tasa_aplicada=Decimal('45.00'), total_ves=Decimal('90.00'),
            metodo_pago='credito_representante',
        )
        DetalleVentaCantina.objects.create(
            venta=v1, producto=self.empanada, cantidad=1, precio_unitario=Decimal('2.00'), subtotal=Decimal('2.00'),
        )
        CargoCantina.objects.create(representante=rep, alumno=a1, venta=v1, area='cantina', monto_usd=Decimal('2.00'))

        v2 = VentaCantina.objects.create(
            cajero=self.user, representante=rep, alumno=a2, area='libreria',
            total_usd=Decimal('4.00'), tasa_aplicada=Decimal('50.00'), total_ves=Decimal('200.00'),
            metodo_pago='credito_representante',
        )
        DetalleVentaCantina.objects.create(
            venta=v2, producto=self.cuaderno, cantidad=1, precio_unitario=Decimal('4.00'), subtotal=Decimal('4.00'),
        )
        CargoCantina.objects.create(representante=rep, alumno=a2, venta=v2, area='libreria', monto_usd=Decimal('4.00'))

        plantilla_detalle = PlantillaWhatsApp.objects.get(ambito='cantina_libreria', nombre='Detalle por área')
        respuesta = self._previsualizar('representante', rep.id, plantilla_detalle.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        mensaje = respuesta.data['mensaje']
        self.assertIn('María López', mensaje)
        self.assertIn('Ana López', mensaje)
        self.assertIn('Luis López', mensaje)
        self.assertIn('• 1 × Empanada — Bs. 90,00', mensaje)
        self.assertIn('• 1 × Cuaderno — Bs. 200,00', mensaje)
        self.assertIn('*Total pendiente: Bs. 290,00*', mensaje)
        self._assert_solo_bolivares(mensaje)

    def test_maneja_clientes_personal_y_otro(self):
        otro = ClienteCantina.objects.create(
            nombre='Carlos', apellido='Méndez', documento='V999', telefono='04161112233', tipo='otro',
        )
        venta = VentaCantina.objects.create(
            cajero=self.user, cliente=otro, area='cantina',
            total_usd=Decimal('2.00'), tasa_aplicada=Decimal('42.50'), total_ves=Decimal('85.00'),
            metodo_pago='credito_representante',
        )
        DetalleVentaCantina.objects.create(
            venta=venta, producto=self.empanada, cantidad=1, precio_unitario=Decimal('2.00'), subtotal=Decimal('2.00'),
        )
        CargoCantina.objects.create(cliente=otro, venta=venta, area='cantina', monto_usd=Decimal('2.00'))

        resp_personal = self._previsualizar('personal', self.cliente.id)
        resp_otro = self._previsualizar('otro', otro.id)
        self.assertEqual(resp_personal.status_code, 200)
        self.assertEqual(resp_otro.status_code, 200)
        self.assertIn('• 1 × Empanada — Bs. 85,00', resp_otro.data['mensaje'])
        self.assertIn('*Total pendiente: Bs. 85,00*', resp_otro.data['mensaje'])
        self._assert_solo_bolivares(resp_otro.data['mensaje'])

    def test_maneja_abonos_parciales_sin_inflar_total(self):
        self.cargo_libreria.monto_pagado = Decimal('3.00')
        self.cargo_libreria.save()

        respuesta = self._previsualizar('personal', self.cliente.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        mensaje = respuesta.data['mensaje']
        self.assertIn('• 2 × Cuaderno — Bs. 320,00', mensaje)
        self.assertIn('• 1 × Lápiz — Bs. 40,00', mensaje)
        self.assertIn('• Abono aplicado — -Bs. 120,00', mensaje)
        self.assertIn('*Total pendiente: Bs. 240,00*', mensaje)
        self.assertEqual(Decimal(respuesta.data['monto_total_bs']), Decimal('240.00'))
        self._assert_solo_bolivares(mensaje)

    def test_mantiene_compatibles_tokens_anteriores_solo_en_bolivares(self):
        TasaCambio.objects.create(valor_bs=Decimal('180.00'))
        respuesta = self._previsualizar('personal', self.cliente.id, self.plantilla_legacy.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        mensaje = respuesta.data['mensaje']
        self.assertIn('Hola José García: Bs. 360,00 / Bs. 360,00', mensaje)
        self.assertIn('• Librería: Bs. 360,00', mensaje)
        self._assert_solo_bolivares(mensaje)

    def test_no_afecta_plantillas_de_cobranza_escolar(self):
        TasaCambio.objects.create(valor_bs=Decimal('50.00'))
        plantilla_escolar = PlantillaWhatsApp.objects.create(
            nombre='Escolar prueba', ambito='cobranza_escolar', activa=True,
            cuerpo='Hola {{representante.nombre}}, adeuda {{monto}}.',
        )
        grupo = {
            'representante_nombre': 'Pedro Pérez',
            'alumnos': [{'nombre': 'Sofía Pérez'}],
            'monto_total': Decimal('100.00'),
            'meses_total': 1,
            'dias_atraso_max': 10,
            'mensualidades': [],
            'otros': [],
        }
        mensaje = renderizar_mensaje_cobro(grupo, plantilla_escolar)
        self.assertIn('REF. 100,00 (Bs. 5.000,00)', mensaje)

    def test_sin_tasa_aplicada_usa_total_ves_historico_si_existe(self):
        otro = ClienteCantina.objects.create(
            nombre='Rosa', apellido='Díaz', documento='V555', telefono='04145556677', tipo='otro',
        )
        venta = VentaCantina.objects.create(
            cajero=self.user, cliente=otro, area='libreria',
            total_usd=Decimal('5.00'), tasa_aplicada=Decimal('0.0000'), total_ves=Decimal('250.00'),
            metodo_pago='credito_representante',
        )
        DetalleVentaCantina.objects.create(
            venta=venta, producto=self.lapiz, cantidad=5, precio_unitario=Decimal('1.00'), subtotal=Decimal('5.00'),
        )
        CargoCantina.objects.create(cliente=otro, venta=venta, area='libreria', monto_usd=Decimal('5.00'))
        TasaCambio.objects.create(valor_bs=Decimal('999.00'))

        respuesta = self._previsualizar('otro', otro.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertIn('• 5 × Lápiz — Bs. 250,00', respuesta.data['mensaje'])
        self.assertIn('*Total pendiente: Bs. 250,00*', respuesta.data['mensaje'])

    def test_sin_tasa_ni_total_ves_devuelve_estado_controlado_422(self):
        otro = ClienteCantina.objects.create(
            nombre='Elena', apellido='Ruiz', documento='V777', telefono='04147778899', tipo='otro',
        )
        venta = VentaCantina.objects.create(
            cajero=self.user, cliente=otro, area='libreria',
            total_usd=Decimal('5.00'), tasa_aplicada=Decimal('0.0000'), total_ves=Decimal('0.00'),
            metodo_pago='credito_representante',
        )
        CargoCantina.objects.create(cliente=otro, venta=venta, area='libreria', monto_usd=Decimal('5.00'))
        TasaCambio.objects.create(valor_bs=Decimal('999.00'))

        respuesta = self._previsualizar('otro', otro.id)
        self.assertEqual(respuesta.status_code, 422, respuesta.content)
        self.assertEqual(respuesta.data['codigo'], 'MONTO_HISTORICO_NO_DISPONIBLE')
        self.assertEqual(len(respuesta.data['cargos_sin_tasa']), 1)

    def test_no_introduce_consultas_n_mas_1(self):
        for i in range(6):
            venta = VentaCantina.objects.create(
                cajero=self.user, cliente=self.cliente, area='libreria' if i % 2 == 0 else 'cantina',
                total_usd=Decimal('4.00'), tasa_aplicada=Decimal('40.00'), total_ves=Decimal('160.00'),
                metodo_pago='credito_representante',
            )
            DetalleVentaCantina.objects.create(
                venta=venta, producto=self.cuaderno if i % 2 == 0 else self.empanada,
                cantidad=1, precio_unitario=Decimal('4.00'), subtotal=Decimal('4.00'),
            )
            CargoCantina.objects.create(
                cliente=self.cliente, venta=venta,
                area='libreria' if i % 2 == 0 else 'cantina', monto_usd=Decimal('4.00'),
            )

        with self.assertNumQueries(7):
            respuesta = self._previsualizar('personal', self.cliente.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)

    def test_migracion_no_sobrescribe_plantilla_personalizada(self):
        mig = importlib.import_module('notificaciones.migrations.0016_plantillas_cxc_bolivares_historicos')
        personalizada = PlantillaWhatsApp.objects.create(
            nombre='Recordatorio amable de consumo', ambito='cantina_libreria',
            cuerpo='Mensaje personalizado con {{deuda.total}}', activa=True,
        )
        mig.actualizar_plantillas_cxc_bolivares(apps, None)
        personalizada.refresh_from_db()
        self.assertEqual(personalizada.cuerpo, 'Mensaje personalizado con {{deuda.total}}')

    def test_variables_cxc_exponen_tokens_explicitos_en_bolivares(self):
        respuesta = self.client.get('/api/notificaciones/plantillas-whatsapp-cxc/variables/')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        tokens = {item['token']: item for item in respuesta.data}
        for requerido in (
            '{{deuda.productos}}',
            '{{deuda.total_bs}}',
            '{{deuda.cantina_bs}}',
            '{{deuda.libreria_bs}}',
            '{{deuda.detalle_bs}}',
        ):
            self.assertIn(requerido, tokens)
            self.assertIn('Bs.', tokens[requerido]['etiqueta'])

    def test_registra_envio_y_bloquea_duplicado(self):
        payload = {
            'titular_tipo': 'personal', 'titular_id': self.cliente.id,
            'plantilla_id': self.plantilla_default.id, 'mensaje': 'Recordatorio de prueba',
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

    def test_comando_sanear_tasas_dry_run_y_backfill_historico(self):
        otro = ClienteCantina.objects.create(
            nombre='Pedro', apellido='Salas', documento='V888', telefono='04148889900', tipo='otro',
        )
        fecha_venta = timezone.now() - timedelta(days=10)
        tasa_antigua = TasaCambio.objects.create(valor_bs=Decimal('36.00'))
        TasaCambio.objects.filter(pk=tasa_antigua.pk).update(fecha=fecha_venta - timedelta(days=1))
        # Tasa posterior (actual): nunca debe usarse para la venta antigua
        TasaCambio.objects.create(valor_bs=Decimal('120.00'))

        venta = VentaCantina.objects.create(
            cajero=self.user, cliente=otro, area='libreria',
            total_usd=Decimal('5.00'), tasa_aplicada=Decimal('0.0000'), total_ves=Decimal('0.00'),
            metodo_pago='credito_representante',
        )
        VentaCantina.objects.filter(pk=venta.pk).update(creado_en=fecha_venta)
        DetalleVentaCantina.objects.create(
            venta=venta, producto=self.lapiz, cantidad=5, precio_unitario=Decimal('1.00'), subtotal=Decimal('5.00'),
        )
        CargoCantina.objects.create(cliente=otro, venta=venta, area='libreria', monto_usd=Decimal('5.00'))

        # Antes del saneamiento, previsualizar devuelve 422 controlado
        self.assertEqual(self._previsualizar('otro', otro.id).status_code, 422)

        # Dry-run no modifica BD
        out_dry = StringIO()
        call_command('sanear_tasas_cxc_historicas', stdout=out_dry)
        venta.refresh_from_db()
        self.assertEqual(venta.tasa_aplicada, Decimal('0.0000'))
        self.assertIn('PROPUESTO', out_dry.getvalue())

        # Aplicar usa la tasa histórica (36.00) y nunca la tasa posterior (120.00)
        out_apply = StringIO()
        call_command('sanear_tasas_cxc_historicas', aplicar=True, stdout=out_apply)
        venta.refresh_from_db()
        self.assertEqual(venta.tasa_aplicada, Decimal('36.0000'))
        self.assertEqual(venta.total_ves, Decimal('180.00'))

        # Tras sanear, previsualizar funciona en Bs. históricos
        resp = self._previsualizar('otro', otro.id)
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertIn('• 5 × Lápiz — Bs. 180,00', resp.data['mensaje'])
        self.assertIn('*Total pendiente: Bs. 180,00*', resp.data['mensaje'])

    def test_comando_sanear_tasas_omite_sin_tasa_historica_y_permite_tasa_manual_puntual(self):
        otro = ClienteCantina.objects.create(
            nombre='Lucía', apellido='Mora', documento='V889', telefono='04148889911', tipo='otro',
        )
        fecha_venta = timezone.now() - timedelta(days=30)
        # Solo existe una tasa posterior a la venta -> NO debe usarse
        TasaCambio.objects.create(valor_bs=Decimal('200.00'))

        venta = VentaCantina.objects.create(
            cajero=self.user, cliente=otro, area='cantina',
            total_usd=Decimal('2.00'), tasa_aplicada=Decimal('0.0000'), total_ves=Decimal('0.00'),
            metodo_pago='credito_representante',
        )
        VentaCantina.objects.filter(pk=venta.pk).update(creado_en=fecha_venta)
        CargoCantina.objects.create(cliente=otro, venta=venta, area='cantina', monto_usd=Decimal('2.00'))

        out = StringIO()
        call_command('sanear_tasas_cxc_historicas', aplicar=True, stdout=out)
        venta.refresh_from_db()
        self.assertEqual(venta.tasa_aplicada, Decimal('0.0000'))
        self.assertIn('SIN_TASA_HISTORICA', out.getvalue())

        # --tasa-manual sin --venta-id falla por seguridad
        with self.assertRaises(CommandError):
            call_command('sanear_tasas_cxc_historicas', tasa_manual='45.00', aplicar=True)

        # Con --venta-id y --tasa-manual sí sanea explícitamente
        out_manual = StringIO()
        call_command(
            'sanear_tasas_cxc_historicas',
            venta_id=venta.id,
            tasa_manual='45.00',
            aplicar=True,
            stdout=out_manual,
        )
        venta.refresh_from_db()
        self.assertEqual(venta.tasa_aplicada, Decimal('45.0000'))
        self.assertEqual(venta.total_ves, Decimal('90.00'))
