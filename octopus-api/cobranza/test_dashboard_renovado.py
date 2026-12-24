"""
Tests para la renovación de dashboards financieros y operativos de Cobranza:
  - GET /api/cobranza/stats/ (claves legacy + nuevos KPIs + ?sede=)
  - GET /api/cobranza/dashboard/tendencia-recaudacion/
  - GET /api/cobranza/dashboard/aging/
  - Permisos de directivo_red y aislamiento por sede (403 en sede no autorizada)
  - Casos cero (sin alumnos, sin pagos, sin cuotas)
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from academico.models import PeriodoEscolar
from authentication.models import PerfilUsuario
from authentication.views import EsPersonalCobranza, IsSystemAdminOrDirector
from multisede.models import PermisoSede, Sede
from portal.models import ComprobantePago
from secretaria.models import Alumno, ConfiguracionGrado, Representante

from .models import Mensualidad, Pago, ParametroGlobal, TasaCambio

User = get_user_model()


def _crear_usuario(username, rol='director'):
    user = User.objects.create_user(username=username, password='secret')
    PerfilUsuario.objects.update_or_create(user=user, defaults={'rol': rol, 'esta_activo': True})
    user.refresh_from_db()
    return user


def _crear_alumno(cedula, representante, sede=None, **kwargs):
    defaults = dict(
        nombre='Estudiante',
        apellido=cedula,
        fecha_nacimiento=date(2015, 1, 1),
        dia_limite_pago=5,
        representante=representante,
        sede=sede,
        grado_seccion='1er Grado A',
        genero='masculino',
    )
    defaults.update(kwargs)
    return Alumno.objects.create(cedula_escolar=cedula, **defaults)


def _crear_mensualidad(**kwargs):
    with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
        return Mensualidad.objects.create(**kwargs)


class DashboardRenovadoStatsTests(TestCase):
    def setUp(self):
        self.hoy = timezone.localdate()
        self.tz = timezone.get_current_timezone()

        self.sede_a = Sede.objects.create(nombre='Sede A', activa=True)
        self.sede_b = Sede.objects.create(nombre='Sede B', activa=True)

        self.directivo = _crear_usuario('dir_red', rol='directivo_red')
        self.director_a = _crear_usuario('dir_a', rol='director')
        PermisoSede.objects.create(user=self.director_a, sede=self.sede_a, rol='director', activo=True)

        self.secretaria = _crear_usuario('sec_1', rol='secretaria')

        self.rep = Representante.objects.create(
            cedula='V30000001',
            nombre='Maria',
            apellido='Perez',
            telefono='04141234567',
            correo='maria@test.com',
            direccion='Av Principal',
        )

        ConfiguracionGrado.objects.create(grado_seccion='1er Grado A', cupos_maximos=30)
        ConfiguracionGrado.objects.create(grado_seccion='2do Grado A', cupos_maximos=30)

        self.periodo_a = PeriodoEscolar.objects.create(
            sede=self.sede_a,
            nombre='2025-2026',
            fecha_inicio=date(2025, 9, 1),
            fecha_fin=date(2026, 7, 31),
            estado='activo',
        )

        self.tasa = TasaCambio.objects.create(valor_bs=Decimal('50.0000'), fuente='BCV')
        ParametroGlobal.objects.update_or_create(
            clave='TASA_BCV_ACTUAL', defaults={'valor': '50.0000'}
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.directivo)

    def test_claves_legacy_y_nuevos_kpis_en_stats(self):
        # Sede A: 1 solvente, 1 moroso (2 cuotas vencidas, una parcial), 1 becado, 1 inactivo
        solvente = _crear_alumno('EA01', self.rep, sede=self.sede_a, grado_seccion='1er Grado A', genero='femenino')
        moroso = _crear_alumno('EA02', self.rep, sede=self.sede_a, grado_seccion='2do Grado A', genero='masculino')
        _crear_alumno('EA03', self.rep, sede=self.sede_a, estatus_financiero='becado', grado_seccion='1er Grado A')
        _crear_alumno('EA04', self.rep, sede=self.sede_a, activo=False, grado_seccion='1er Grado A')
        # Sede B: 1 inactivo (no debe contarse al filtrar Sede A)
        _crear_alumno('EB01', self.rep, sede=self.sede_b, activo=False, grado_seccion='1er Grado A')

        # Mensualidades mes actual (para devengo)
        _crear_mensualidad(
            alumno=solvente,
            mes=self.hoy.month,
            anio=self.hoy.year,
            monto_usd=Decimal('100.00'),
            monto_pagado=Decimal('100.00'),
            pagado=True,
            fecha_vencimiento=self.hoy + timedelta(days=3),
        )
        # Cuota vencida hace 40 días (>30d) con abono parcial de $20 sobre $80 -> saldo $60
        m_venc_40 = _crear_mensualidad(
            alumno=moroso,
            mes=1,
            anio=2024,
            monto_usd=Decimal('80.00'),
            monto_pagado=Decimal('20.00'),
            fecha_vencimiento=self.hoy - timedelta(days=40),
        )
        # Cuota del mes actual por vencer en 3 días (entra en por_vencer_5d y por_vencer_30d)
        m_por_vencer = _crear_mensualidad(
            alumno=moroso,
            mes=self.hoy.month,
            anio=self.hoy.year,
            monto_usd=Decimal('100.00'),
            monto_pagado=Decimal('0.00'),
            fecha_vencimiento=self.hoy + timedelta(days=3),
        )

        # Pagos de hoy en Sede A: $100 efectivo (divisa) + $50 pago_movil (Bs) + 1 pago en_revision
        ahora_local = timezone.make_aware(datetime(self.hoy.year, self.hoy.month, self.hoy.day, 10, 0), self.tz)
        Pago.objects.create(
            alumno=solvente,
            usuario_receptor=self.directivo,
            metodo_pago='efectivo',
            monto_usd=Decimal('100.00'),
            tasa_aplicada=Decimal('50.00'),
            estatus='completado',
            sede=self.sede_a,
            fecha_pago=ahora_local,
        )
        Pago.objects.create(
            alumno=moroso,
            usuario_receptor=self.directivo,
            metodo_pago='pago_movil',
            monto_usd=Decimal('50.00'),
            tasa_aplicada=Decimal('50.00'),
            estatus='completado',
            sede=self.sede_a,
            fecha_pago=ahora_local,
        )
        Pago.objects.create(
            alumno=moroso,
            usuario_receptor=self.directivo,
            metodo_pago='transferencia',
            monto_usd=Decimal('30.00'),
            tasa_aplicada=Decimal('50.00'),
            estatus='en_revision',
            sede=self.sede_a,
            fecha_pago=ahora_local,
        )

        # Pago del mes anterior en el mismo rango de días (para variacion_caja_pct)
        prev_anio = self.hoy.year - 1 if self.hoy.month == 1 else self.hoy.year
        prev_mes = 12 if self.hoy.month == 1 else self.hoy.month - 1
        fecha_prev = timezone.make_aware(datetime(prev_anio, prev_mes, 1, 10, 0), self.tz)
        Pago.objects.create(
            alumno=solvente,
            usuario_receptor=self.directivo,
            metodo_pago='efectivo',
            monto_usd=Decimal('100.00'),
            tasa_aplicada=Decimal('50.00'),
            estatus='completado',
            sede=self.sede_a,
            fecha_pago=fecha_prev,
        )

        # Comprobante grupal pendiente en Sede A (cubre m_venc_40 saldo $60 + m_por_vencer saldo $100 = $160)
        comp = ComprobantePago.objects.create(
            mensualidad=m_venc_40,
            archivo=SimpleUploadedFile('comp.jpg', b'abc'),
            estatus='pendiente',
        )
        comp.mensualidades.set([m_venc_40, m_por_vencer])

        resp = self.client.get(f'/api/cobranza/stats/?sede={self.sede_a.id}')
        self.assertEqual(resp.status_code, 200)
        data = resp.data

        # Claves legacy intactas
        for key in (
            'total_activos', 'inactivos', 'becados', 'solventes', 'morosos',
            'masculino', 'femenino', 'tasa_bcv', 'cobrado_hoy_usd',
            'cobrado_hoy_ves', 'pagos_hoy_count', 'grados',
        ):
            self.assertIn(key, data)

        self.assertEqual(data['total_activos'], 3)
        self.assertEqual(data['inactivos'], 1)  # filtrado por Sede A, no cuenta el de Sede B
        self.assertEqual(data['becados'], 1)
        self.assertEqual(data['solventes'], 1)
        self.assertEqual(data['morosos'], 1)
        self.assertEqual(data['base_cobrable'], 2)
        self.assertEqual(data['porcentaje_solvencia'], 50.0)
        self.assertEqual(data['periodo_escolar'], '2025-2026')
        self.assertEqual(data['tasa_bcv_fuente'], 'BCV')
        self.assertIsNotNone(data['tasa_bcv_fecha'])

        # Cobranza de hoy
        self.assertEqual(Decimal(str(data['cobrado_hoy_usd'])), Decimal('100.00'))
        self.assertEqual(data['cobrado_hoy_total_usd'], 150.0)
        self.assertEqual(data['cobrado_hoy_ves_puro'], 2500.0)  # solo pago_movil ($50 * 50)
        self.assertEqual(data['pagos_hoy_count'], 2)

        # Recaudación del mes
        rec = data['recaudacion_mes']
        self.assertEqual(rec['mes'], self.hoy.month)
        self.assertEqual(rec['anio'], self.hoy.year)
        self.assertEqual(rec['exigible_usd'], 200.0)
        self.assertEqual(rec['cobrado_devengo_usd'], 100.0)
        self.assertEqual(rec['cumplimiento_pct'], 50.0)
        self.assertEqual(rec['caja_usd'], 150.0)
        self.assertEqual(rec['caja_mes_anterior_usd'], 100.0)
        self.assertEqual(rec['variacion_caja_pct'], 50.0)

        # Cartera
        cart = data['cartera']
        self.assertEqual(cart['vencida_usd'], 60.0)
        self.assertEqual(cart['vencida_cuotas'], 1)
        self.assertEqual(cart['vencida_alumnos'], 1)
        self.assertEqual(cart['por_vencer_30d_usd'], 100.0)
        self.assertEqual(cart['por_vencer_5d_usd'], 100.0)
        self.assertEqual(cart['por_vencer_5d_alumnos'], 1)
        self.assertEqual(cart['mora_mayor_30d_usd'], 60.0)
        self.assertEqual(cart['mora_mayor_30d_alumnos'], 1)

        # Pendientes operativos
        pend = data['pendientes_operativos']
        self.assertEqual(pend['comprobantes_por_revisar'], 1)
        self.assertEqual(pend['comprobantes_monto_usd'], 160.0)
        self.assertEqual(pend['comprobantes_mas_antiguo_dias'], 0)
        self.assertEqual(pend['pagos_en_revision'], 1)

        # Top grados mora
        self.assertEqual(len(data['top_grados_mora']), 1)
        top0 = data['top_grados_mora'][0]
        self.assertEqual(top0['grado'], '2do Grado A')
        self.assertEqual(top0['morosos'], 1)
        self.assertEqual(top0['monto_vencido_usd'], 60.0)

    def test_casos_cero_sin_alumnos_ni_pagos(self):
        resp = self.client.get(f'/api/cobranza/stats/?sede={self.sede_b.id}')
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        self.assertEqual(data['total_activos'], 0)
        self.assertEqual(data['base_cobrable'], 0)
        self.assertIsNone(data['porcentaje_solvencia'])
        self.assertIsNone(data['periodo_escolar'])
        self.assertEqual(data['cobrado_hoy_total_usd'], 0.0)
        self.assertEqual(data['cobrado_hoy_ves_puro'], 0.0)
        self.assertIsNone(data['recaudacion_mes']['variacion_caja_pct'])
        self.assertEqual(data['cartera']['vencida_usd'], 0.0)
        self.assertEqual(data['pendientes_operativos']['comprobantes_por_revisar'], 0)
        self.assertIsNone(data['pendientes_operativos']['comprobantes_mas_antiguo_dias'])
        self.assertEqual(data['top_grados_mora'], [])

    def test_filtro_sede_autorizado_y_403_en_no_autorizado(self):
        self.client.force_authenticate(user=self.director_a)

        ok = self.client.get(f'/api/cobranza/stats/?sede={self.sede_a.id}')
        self.assertEqual(ok.status_code, 200)

        denied_stats = self.client.get(f'/api/cobranza/stats/?sede={self.sede_b.id}')
        self.assertEqual(denied_stats.status_code, 403)

        denied_tend = self.client.get(f'/api/cobranza/dashboard/tendencia-recaudacion/?sede={self.sede_b.id}')
        self.assertEqual(denied_tend.status_code, 403)

        denied_aging = self.client.get(f'/api/cobranza/dashboard/aging/?sede={self.sede_b.id}')
        self.assertEqual(denied_aging.status_code, 403)

    def test_permisos_directivo_red(self):
        from rest_framework.test import APIRequestFactory
        req = APIRequestFactory().get('/')
        req.user = self.directivo
        self.assertTrue(EsPersonalCobranza().has_permission(req, None))
        self.assertTrue(IsSystemAdminOrDirector().has_permission(req, None))

        for url in (
            '/api/cobranza/dashboard/tendencia-recaudacion/',
            '/api/cobranza/dashboard/aging/',
            '/api/cobranza/dashboard/recargos/',
            '/api/cobranza/dashboard/morosidad/',
        ):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200, f'Falló {url} para directivo_red')

        # Secretaria no tiene permiso en endpoints financieros
        self.client.force_authenticate(user=self.secretaria)
        for url in (
            '/api/cobranza/dashboard/tendencia-recaudacion/',
            '/api/cobranza/dashboard/aging/',
        ):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 403, f'Secretaria no debía acceder a {url}')

    def test_tendencia_recaudacion_endpoint(self):
        alumno = _crear_alumno('ET01', self.rep, sede=self.sede_a)
        _crear_mensualidad(
            alumno=alumno,
            mes=self.hoy.month,
            anio=self.hoy.year,
            monto_usd=Decimal('100.00'),
            monto_pagado=Decimal('75.00'),
        )
        ahora_local = timezone.make_aware(datetime(self.hoy.year, self.hoy.month, self.hoy.day, 9, 0), self.tz)
        Pago.objects.create(
            alumno=alumno,
            usuario_receptor=self.directivo,
            metodo_pago='efectivo',
            monto_usd=Decimal('75.00'),
            tasa_aplicada=Decimal('50.00'),
            estatus='completado',
            sede=self.sede_a,
            fecha_pago=ahora_local,
        )

        resp = self.client.get(f'/api/cobranza/dashboard/tendencia-recaudacion/?meses=4&sede={self.sede_a.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['meses'], 4)
        self.assertEqual(len(resp.data['serie']), 4)

        ultimo = resp.data['serie'][-1]
        self.assertEqual(ultimo['mes'], self.hoy.month)
        self.assertEqual(ultimo['anio'], self.hoy.year)
        self.assertEqual(ultimo['exigible_usd'], 100.0)
        self.assertEqual(ultimo['cobrado_devengo_usd'], 75.0)
        self.assertEqual(ultimo['caja_usd'], 75.0)
        self.assertEqual(ultimo['cumplimiento_pct'], 75.0)
        self.assertEqual(ultimo['pagos_count'], 1)

    def test_aging_buckets_y_filtro_grado(self):
        a1 = _crear_alumno('EAG1', self.rep, sede=self.sede_a, grado_seccion='1er Grado A')
        a2 = _crear_alumno('EAG2', self.rep, sede=self.sede_a, grado_seccion='2do Grado A')

        # 5 buckets distintos
        _crear_mensualidad(alumno=a1, mes=1, anio=2026, monto_usd=Decimal('10.00'), fecha_vencimiento=self.hoy + timedelta(days=3))   # por_vencer_5d
        _crear_mensualidad(alumno=a1, mes=2, anio=2026, monto_usd=Decimal('20.00'), fecha_vencimiento=self.hoy - timedelta(days=5))   # 1_15_dias
        _crear_mensualidad(alumno=a1, mes=3, anio=2026, monto_usd=Decimal('30.00'), fecha_vencimiento=self.hoy - timedelta(days=20))  # 16_30_dias
        _crear_mensualidad(alumno=a2, mes=4, anio=2026, monto_usd=Decimal('40.00'), fecha_vencimiento=self.hoy - timedelta(days=45))  # 31_60_dias
        _crear_mensualidad(alumno=a2, mes=5, anio=2026, monto_usd=Decimal('50.00'), fecha_vencimiento=self.hoy - timedelta(days=90))  # mas_60_dias

        resp = self.client.get(f'/api/cobranza/dashboard/aging/?sede={self.sede_a.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['total_vencido_usd'], 140.0)  # 20+30+40+50
        self.assertEqual(resp.data['total_vencido_cuotas'], 4)
        self.assertEqual(resp.data['total_vencido_alumnos'], 2)
        self.assertEqual(resp.data['por_vencer_30d_usd'], 10.0)

        by_key = {b['clave']: b for b in resp.data['buckets']}
        self.assertEqual(list(by_key.keys()), ['por_vencer_5d', '1_15_dias', '16_30_dias', '31_60_dias', 'mas_60_dias'])
        self.assertEqual(by_key['por_vencer_5d']['saldo_usd'], 10.0)
        self.assertEqual(by_key['1_15_dias']['saldo_usd'], 20.0)
        self.assertEqual(by_key['16_30_dias']['saldo_usd'], 30.0)
        self.assertEqual(by_key['31_60_dias']['saldo_usd'], 40.0)
        self.assertEqual(by_key['mas_60_dias']['saldo_usd'], 50.0)

        # Filtro por grado
        resp_g = self.client.get(f'/api/cobranza/dashboard/aging/?sede={self.sede_a.id}&grado=2do%20Grado%20A')
        self.assertEqual(resp_g.status_code, 200)
        self.assertEqual(resp_g.data['total_vencido_usd'], 90.0)
        self.assertEqual(resp_g.data['total_vencido_alumnos'], 1)
