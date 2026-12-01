"""
Tests para las métricas de Dashboard:
  - GET /api/cobranza/dashboard/recargos/
  - GET /api/cobranza/dashboard/morosidad/
"""
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from authentication.models import PerfilUsuario
from secretaria.models import Alumno, ConfiguracionSistema, Representante

from .metricas_dashboard import calcular_indice_morosidad, calcular_metricas_recargos
from .models import LineaRecargoPago, Mensualidad, Pago, ReglaRecargoPago

User = get_user_model()


def _crear_usuario(username, rol='director'):
    user = User.objects.create_user(username=username, password='secret')
    PerfilUsuario.objects.update_or_create(user=user, defaults={'rol': rol})
    user.refresh_from_db()
    return user


def _crear_alumno(cedula, representante, **kwargs):
    defaults = dict(
        nombre='Estudiante',
        apellido=cedula,
        fecha_nacimiento=date(2015, 1, 1),
        dia_limite_pago=5,
        representante=representante,
    )
    defaults.update(kwargs)
    return Alumno.objects.create(cedula_escolar=cedula, **defaults)


class DashboardMetricasTestBase(TestCase):
    def setUp(self):
        self.director = _crear_usuario('dir_dash', rol='director')
        self.secretaria = _crear_usuario('sec_dash', rol='secretaria')
        self.config = ConfiguracionSistema.objects.create(
            fecha_inicio_inscripciones=date(2025, 7, 1),
            fecha_fin_inscripciones=date(2025, 9, 30),
            fecha_inicio_ano_escolar=date(2025, 9, 1),
            fecha_fin_ano_escolar=date(2026, 7, 31),
            periodo_escolar_activo='2025-2026',
        )
        self.rep = Representante.objects.create(
            cedula='V20000001',
            nombre='Carlos',
            apellido='Gomez',
            telefono='0414',
            correo='carlos@test.com',
            direccion='Av 1',
        )
        self.a1 = _crear_alumno('E200001', self.rep)
        self.a2 = _crear_alumno('E200002', self.rep)
        self.a3 = _crear_alumno('E200003', self.rep)
        self.becado = _crear_alumno('E200004', self.rep, estatus_financiero='becado')

        self.client = APIClient()
        self.client.force_authenticate(user=self.director)


class DashboardRecargosTests(DashboardMetricasTestBase):
    def test_inactivo_cuando_no_hay_regla_activa(self):
        res = self.client.get('/api/cobranza/dashboard/recargos/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, {'activo': False})

        # Una regla inactiva tampoco debe activarlo
        ReglaRecargoPago.objects.create(
            nombre='Recargo apagado',
            tipo='recargo',
            modo_calculo='monto_fijo_usd',
            valor=Decimal('5.00'),
            dia_aplicacion=10,
            vigente_desde=date(2025, 9, 1),
            activa=False,
        )
        res2 = self.client.get('/api/cobranza/dashboard/recargos/')
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.data, {'activo': False})

    def test_calculo_recolectado_pendiente_y_esperado(self):
        hoy = date(2026, 3, 20)
        ReglaRecargoPago.objects.create(
            nombre='Mora estándar',
            tipo='recargo',
            modo_calculo='monto_fijo_usd',
            valor=Decimal('5.00'),
            dia_aplicacion=10,
            vigente_desde=date(2025, 9, 1),
            activa=True,
        )

        # Alumno 1: pagó mensualidad de marzo con recargo de $5 (hoy)
        m1 = Mensualidad.objects.create(
            alumno=self.a1, mes=3, anio=2026,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('50.00'),
            pagado=True, fecha_pago=timezone.make_aware(datetime(2026, 3, 20, 10, 0)),
        )
        pago1 = Pago.objects.create(
            alumno=self.a1, monto_usd=Decimal('55.00'), monto_ves=Decimal('2750.00'),
            tasa_aplicada=Decimal('50.00'), usuario_receptor=self.director,
            metodo_pago='efectivo', estatus='completado',
            fecha_pago=timezone.make_aware(datetime(2026, 3, 20, 10, 0)),
        )
        LineaRecargoPago.objects.create(
            pago=pago1, mensualidad=m1, nombre='Mora estándar', monto_usd=Decimal('5.00'),
        )

        # Alumno 2: mensualidad de marzo impaga -> debe $5 de recargo pendiente
        Mensualidad.objects.create(
            alumno=self.a2, mes=3, anio=2026,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('0.00'),
            pagado=False,
        )

        # Alumno 3: pago anulado no debe sumar a recolectado
        m3 = Mensualidad.objects.create(
            alumno=self.a3, mes=3, anio=2026,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('0.00'),
            pagado=False,
        )
        pago_anulado = Pago.objects.create(
            alumno=self.a3, monto_usd=Decimal('55.00'), monto_ves=Decimal('2750.00'),
            tasa_aplicada=Decimal('50.00'), usuario_receptor=self.director,
            metodo_pago='efectivo', estatus='anulado',
            fecha_pago=timezone.make_aware(datetime(2026, 3, 18, 10, 0)),
        )
        # Nota: aunque exista una línea huérfana de pago anulado, no suma a recolectado
        LineaRecargoPago.objects.create(
            pago=pago_anulado, mensualidad=m3, nombre='Mora estándar', monto_usd=Decimal('5.00'),
        )

        # Becado: no debe sumar a pendiente
        Mensualidad.objects.create(
            alumno=self.becado, mes=3, anio=2026,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('0.00'),
            pagado=False,
        )

        data = calcular_metricas_recargos(self.director, periodo='mes', hoy=hoy)
        self.assertTrue(data['activo'])
        self.assertEqual(data['regla']['nombre'], 'Mora estándar')
        resumen = data['resumen']
        # Recolectado = $5 (solo pago1 completado)
        # Pendiente = $5 (solo a2; a3 tiene línea_recargo por $5 en prefetch, así que resolver_recargo descuenta 5)
        self.assertEqual(resumen['recolectado_usd'], 5.0)
        self.assertEqual(resumen['pendiente_usd'], 5.0)
        self.assertEqual(resumen['total_esperado_usd'], 10.0)
        self.assertEqual(resumen['porcentaje_cobrado'], 50.0)
        self.assertEqual(resumen['cantidad_cobrados'], 1)
        self.assertEqual(resumen['cantidad_pendientes'], 1)
        self.assertEqual(resumen['cobrado_hoy_usd'], 5.0)

    def test_permisos_endpoint_recargos(self):
        self.client.force_authenticate(user=self.secretaria)
        res = self.client.get('/api/cobranza/dashboard/recargos/')
        self.assertEqual(res.status_code, 403)


class DashboardMorosidadTests(DashboardMetricasTestBase):
    def test_indice_morosidad_por_mes(self):
        hoy = date(2025, 11, 20)
        # Octubre 2025: 1 de 3 impago -> 33.3%
        Mensualidad.objects.create(
            alumno=self.a1, mes=10, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('40.00'), pagado=True,
            fecha_vencimiento=date(2025, 10, 5),
            fecha_pago=timezone.make_aware(datetime(2025, 10, 3, 10, 0)),
        )
        Mensualidad.objects.create(
            alumno=self.a2, mes=10, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('40.00'), pagado=True,
            fecha_vencimiento=date(2025, 10, 5),
            fecha_pago=timezone.make_aware(datetime(2025, 10, 4, 10, 0)),
        )
        Mensualidad.objects.create(
            alumno=self.a3, mes=10, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('0.00'), pagado=False,
            fecha_vencimiento=date(2025, 10, 5),
        )

        # Noviembre 2025: 2 de 3 impagos -> 66.7%
        Mensualidad.objects.create(
            alumno=self.a1, mes=11, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('40.00'), pagado=True,
            fecha_vencimiento=date(2025, 11, 5),
            fecha_pago=timezone.make_aware(datetime(2025, 11, 4, 10, 0)),
        )
        Mensualidad.objects.create(
            alumno=self.a2, mes=11, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('10.00'), pagado=False,
            fecha_vencimiento=date(2025, 11, 5),
        )
        Mensualidad.objects.create(
            alumno=self.a3, mes=11, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('0.00'), pagado=False,
            fecha_vencimiento=date(2025, 11, 5),
        )

        data = calcular_indice_morosidad(self.director, granularidad='mes', hoy=hoy)
        self.assertEqual(data['granularidad'], 'mes')
        por_clave = {p['clave']: p for p in data['serie']}
        self.assertEqual(por_clave['2025-10']['indice_morosidad_pct'], 33.3)
        self.assertEqual(por_clave['2025-10']['monto_vencido_usd'], 40.0)
        self.assertEqual(por_clave['2025-11']['indice_morosidad_pct'], 66.7)
        self.assertEqual(por_clave['2025-11']['monto_vencido_usd'], 70.0)
        self.assertEqual(data['indice_actual_pct'], 66.7)
        self.assertEqual(data['variacion_pp'], 33.4)

    def test_indice_morosidad_por_dia_reconstruye_historico(self):
        hoy = date(2025, 11, 15)
        # a1 pagó antes del vencimiento (Nov 4)
        Mensualidad.objects.create(
            alumno=self.a1, mes=11, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('40.00'), pagado=True,
            fecha_vencimiento=date(2025, 11, 5),
            fecha_pago=timezone.make_aware(datetime(2025, 11, 4, 12, 0)),
        )
        # a2 pagó tarde el Nov 12 -> estuvo en mora del Nov 5 al Nov 11
        Mensualidad.objects.create(
            alumno=self.a2, mes=11, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('40.00'), pagado=True,
            fecha_vencimiento=date(2025, 11, 5),
            fecha_pago=timezone.make_aware(datetime(2025, 11, 12, 12, 0)),
        )
        # a3 sigue impago
        Mensualidad.objects.create(
            alumno=self.a3, mes=11, anio=2025, monto_usd=Decimal('40.00'),
            monto_pagado=Decimal('0.00'), pagado=False,
            fecha_vencimiento=date(2025, 11, 5),
        )

        data = calcular_indice_morosidad(
            self.director, granularidad='dia', mes=11, anio=2025, hoy=hoy
        )
        por_fecha = {p['fecha']: p for p in data['serie']}
        # Antes del vencimiento (Nov 4): 0 morosos -> 0%
        self.assertEqual(por_fecha['2025-11-04']['en_mora'], 0)
        self.assertEqual(por_fecha['2025-11-04']['indice_morosidad_pct'], 0.0)
        # Nov 10: a2 y a3 en mora -> 2/3 = 66.7%
        self.assertEqual(por_fecha['2025-11-10']['en_mora'], 2)
        self.assertEqual(por_fecha['2025-11-10']['indice_morosidad_pct'], 66.7)
        # Nov 12 (a2 ya pagó): solo a3 en mora -> 1/3 = 33.3%
        self.assertEqual(por_fecha['2025-11-12']['en_mora'], 1)
        self.assertEqual(por_fecha['2025-11-12']['indice_morosidad_pct'], 33.3)

    def test_endpoint_morosidad_y_permisos(self):
        res = self.client.get('/api/cobranza/dashboard/morosidad/?granularidad=semana&semanas=4')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['granularidad'], 'semana')
        self.assertEqual(len(res.data['serie']), 4)

        self.client.force_authenticate(user=self.secretaria)
        res_forbidden = self.client.get('/api/cobranza/dashboard/morosidad/')
        self.assertEqual(res_forbidden.status_code, 403)
