"""
Pruebas de integridad financiera y aislamiento multi-sede para:
  - GET /api/cobranza/stats/ (DashboardStatsView)
  - cobranza.dashboard.calcular_dashboard (Cobranza Inteligente)
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from multisede.models import PermisoSede, Sede
from secretaria.models import Alumno, Representante

from .dashboard import calcular_dashboard
from .models import Mensualidad, Pago, ParametroGlobal, TasaCambio

User = get_user_model()


def _auth_client(user):
    client = APIClient()
    token = str(RefreshToken.for_user(user).access_token)
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
    return client


class DashboardStatsIntegridadTest(TestCase):
    def setUp(self):
        self.sede_a = Sede.objects.create(nombre='Sede Norte')
        self.sede_b = Sede.objects.create(nombre='Sede Sur')

        self.rep = Representante.objects.create(
            cedula='V11223344', nombre='Ana', apellido='Lopez', correo='ana@example.com',
        )

        # Usuario restringido solo a Sede Norte
        self.user_a = User.objects.create_user(username='admin_norte', password='clave123456')
        self.user_a.perfil.rol = 'director'
        self.user_a.perfil.save(update_fields=['rol'])
        PermisoSede.objects.create(user=self.user_a, sede=self.sede_a, rol='director', activo=True)

        # Directivo de red (ve todas las sedes)
        self.directivo = User.objects.create_user(username='directivo_red', password='clave123456')
        self.directivo.perfil.rol = 'directivo_red'
        self.directivo.perfil.save(update_fields=['rol'])

        # Sede A: 1 solvente, 1 moroso, 1 becado (3 activos), 2 retirados (inactivos)
        self.a_solvente = Alumno.objects.create(
            nombre='Solvente', apellido='A', cedula_escolar='EA001',
            fecha_nacimiento=date(2015, 1, 1), representante=self.rep,
            sede=self.sede_a, estatus_financiero='solvente', genero='masculino',
        )
        self.a_moroso = Alumno.objects.create(
            nombre='Moroso', apellido='A', cedula_escolar='EA002',
            fecha_nacimiento=date(2015, 1, 1), representante=self.rep,
            sede=self.sede_a, estatus_financiero='mora', genero='femenino',
        )
        with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
            Mensualidad.objects.create(
                alumno=self.a_moroso, mes=1, anio=2020, monto_usd=Decimal('50.00'),
            )
        self.a_becado = Alumno.objects.create(
            nombre='Becado', apellido='A', cedula_escolar='EA003',
            fecha_nacimiento=date(2015, 1, 1), representante=self.rep,
            sede=self.sede_a, estatus_financiero='becado', genero='femenino',
        )
        # Retirados en Sede A
        for i in range(2):
            Alumno.todos.create(
                nombre=f'RetiradoA{i}', apellido='A', cedula_escolar=f'EAR0{i}',
                fecha_nacimiento=date(2015, 1, 1), representante=self.rep,
                sede=self.sede_a, activo=False,
            )

        # Sede B: 1 solvente, 3 retirados (inactivos) — NO deben contaminar Sede A
        self.b_solvente = Alumno.objects.create(
            nombre='Solvente', apellido='B', cedula_escolar='EB001',
            fecha_nacimiento=date(2015, 1, 1), representante=self.rep,
            sede=self.sede_b, estatus_financiero='solvente', genero='masculino',
        )
        for i in range(3):
            Alumno.todos.create(
                nombre=f'RetiradoB{i}', apellido='B', cedula_escolar=f'EBR0{i}',
                fecha_nacimiento=date(2015, 1, 1), representante=self.rep,
                sede=self.sede_b, activo=False,
            )

    def test_inactivos_filtrados_por_sede_y_sumatorias_consistentes(self):
        client_a = _auth_client(self.user_a)
        resp = client_a.get('/api/cobranza/stats/')
        self.assertEqual(resp.status_code, 200)
        data = resp.data

        # Aislamiento estricto por sede (incluyendo inactivos/retirados)
        self.assertEqual(data['total_activos'], 3)
        self.assertEqual(data['total_cobrables'], 2)
        self.assertEqual(data['total_becados'], 1)
        self.assertEqual(data['becados'], 1)
        self.assertEqual(data['solventes'], 1)
        self.assertEqual(data['morosos'], 1)
        self.assertEqual(data['inactivos'], 2)  # Solo los 2 de Sede A, no los 5 totales

        # Consistencia de sumatorias
        self.assertEqual(data['total_activos'], data['total_cobrables'] + data['total_becados'])
        self.assertEqual(data['total_cobrables'], data['solventes'] + data['morosos'])

        # Contrato meta y calculado_en
        self.assertIn('calculado_en', data)
        self.assertIn('meta', data)
        meta = data['meta']
        self.assertEqual(meta['calculado_en'], data['calculado_en'])
        self.assertEqual(meta['timezone'], settings.TIME_ZONE)
        self.assertEqual(meta['periodo']['tipo'], 'dia')
        self.assertEqual(meta['sede']['alcance'], 'filtrada')
        self.assertEqual(meta['sede']['id'], self.sede_a.id)
        self.assertEqual(meta['sede']['nombre'], 'Sede Norte')
        self.assertEqual(meta['sede']['sedes_incluidas'], 1)
        self.assertEqual(meta['calidad']['estado'], 'ok')

    def test_directivo_red_ve_totales_globales_de_activos_e_inactivos(self):
        client_red = _auth_client(self.directivo)
        resp = client_red.get('/api/cobranza/stats/')
        self.assertEqual(resp.status_code, 200)
        data = resp.data

        self.assertEqual(data['total_activos'], 4)
        self.assertEqual(data['total_cobrables'], 3)
        self.assertEqual(data['total_becados'], 1)
        self.assertEqual(data['inactivos'], 5)  # 2 de Sede A + 3 de Sede B
        self.assertEqual(data['total_activos'], data['total_cobrables'] + data['total_becados'])
        self.assertEqual(data['total_cobrables'], data['solventes'] + data['morosos'])
        self.assertEqual(data['meta']['sede']['alcance'], 'red')
        self.assertEqual(data['meta']['sede']['sedes_incluidas'], 2)

    def test_tasa_bcv_fecha_y_pagos_del_dia_local(self):
        client_a = _auth_client(self.user_a)

        # Sin TasaCambio en BD -> tasa_bcv_fecha es None
        resp_sin_tasa = client_a.get('/api/cobranza/stats/')
        self.assertEqual(resp_sin_tasa.status_code, 200)
        self.assertIsNone(resp_sin_tasa.data['tasa_bcv_fecha'])

        # Con TasaCambio en BD -> tasa_bcv_fecha es ISO string
        tasa = TasaCambio.objects.create(valor_bs=Decimal('45.5000'), fuente='BCV')
        ParametroGlobal.objects.update_or_create(
            clave='TASA_BCV_ACTUAL', defaults={'valor': '45.50'}
        )

        # Pago de hoy en Sede A y pago de ayer en Sede A y pago de hoy en Sede B
        ahora_local = timezone.localtime()
        ayer_local = ahora_local - timedelta(days=1)

        p_hoy_a = Pago.objects.create(
            alumno=self.a_solvente, usuario_receptor=self.user_a,
            metodo_pago='efectivo', monto_usd=Decimal('25.00'),
            tasa_aplicada=Decimal('45.50'), monto_ves=Decimal('1137.50'),
            estatus='completado', sede=self.sede_a,
        )
        p_ayer_a = Pago.objects.create(
            alumno=self.a_solvente, usuario_receptor=self.user_a,
            metodo_pago='efectivo', monto_usd=Decimal('100.00'),
            tasa_aplicada=Decimal('45.50'), monto_ves=Decimal('4550.00'),
            estatus='completado', sede=self.sede_a,
        )
        Pago.objects.filter(pk=p_ayer_a.pk).update(fecha_pago=ayer_local)

        Pago.objects.create(
            alumno=self.b_solvente, usuario_receptor=self.directivo,
            metodo_pago='efectivo', monto_usd=Decimal('75.00'),
            tasa_aplicada=Decimal('45.50'), monto_ves=Decimal('3412.50'),
            estatus='completado', sede=self.sede_b,
        )

        resp = client_a.get('/api/cobranza/stats/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['tasa_bcv_fecha'], timezone.localtime(tasa.fecha).isoformat())
        self.assertEqual(Decimal(str(resp.data['cobrado_hoy_usd'])), Decimal('25.00'))
        self.assertEqual(resp.data['pagos_hoy_count'], 1)
        self.assertEqual(p_hoy_a.sede_id, self.sede_a.id)


class CobranzaInteligenteDashboardMetaTest(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede Unica')
        self.rep = Representante.objects.create(
            cedula='V22334455', nombre='Luis', apellido='Gomez', correo='luis@example.com',
        )
        self.alumno = Alumno.objects.create(
            nombre='Carlos', apellido='Gomez', cedula_escolar='EC001',
            fecha_nacimiento=date(2015, 5, 5), representante=self.rep,
            sede=self.sede, dia_limite_pago=5,
        )

    def test_distingue_datos_insuficientes_de_cero_pagos_y_expone_meta(self):
        hoy = date(2026, 4, 20)
        ahora = timezone.make_aware(datetime(2026, 4, 20, 10, 30, 0))

        # 1) Sin mensualidades elegibles -> datos insuficientes
        d_vacio = calcular_dashboard({self.sede.id}, hoy=hoy, ahora=ahora)
        self.assertIn('calculado_en', d_vacio)
        self.assertIn('meta', d_vacio)
        self.assertEqual(d_vacio['meta']['calculado_en'], d_vacio['calculado_en'])
        self.assertEqual(d_vacio['meta']['timezone'], settings.TIME_ZONE)
        self.assertEqual(d_vacio['meta']['periodo']['efectividad_ventana_meses'], 3)
        self.assertEqual(d_vacio['meta']['sede']['sedes_incluidas'], 1)

        ef_vacio = d_vacio['efectividad']
        self.assertIsNone(ef_vacio['cobrado_al_vencimiento_pct'])
        self.assertFalse(ef_vacio['denominador_disponible'])
        self.assertEqual(ef_vacio['facturado_elegible_vencimiento_usd'], '0.00')
        self.assertEqual(d_vacio['recuperado']['casos_totales'], 0)

        # 2) Con mensualidad vencida y 0 pagos -> 0.0% real, denominador_disponible=True
        with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
            Mensualidad.objects.create(
                alumno=self.alumno, mes=4, anio=2026,
                monto_usd=Decimal('60.00'), fecha_vencimiento=date(2026, 4, 5),
                pagado=False,
            )
        d_cero = calcular_dashboard({self.sede.id}, hoy=hoy, ahora=ahora)
        ef_cero = d_cero['efectividad']
        self.assertEqual(ef_cero['cobrado_al_vencimiento_pct'], 0.0)
        self.assertTrue(ef_cero['denominador_disponible'])
        self.assertEqual(ef_cero['facturado_elegible_vencimiento_usd'], '60.00')
        self.assertEqual(d_cero['recuperado']['casos_totales'], 0)
