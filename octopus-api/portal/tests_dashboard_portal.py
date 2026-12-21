"""
Pruebas de contrato y precisión numérica del Dashboard del Portal de Representantes
(GET /api/portal/dashboard/).

Verifica:
  - Coincidencia exacta de deuda entre portal, caja (Mensualidad/cuotas) y morosos (cobranza/mora.py)
  - Comprobantes pendientes reportados explícitamente con afecta_saldo=False
  - Composición del saldo familiar (vencida, por vencer, cuotas especiales, total)
  - Tasa BCV, fecha de actualización y saldo_familiar_ves
  - Metadatos comunes (calculado_en, meta)
  - Casos vacíos, parciales y errores de acceso
"""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from cobranza.models import (
    CuotaInscripcion,
    CuotaProyectoInversion,
    CuotaSolvencia,
    Mensualidad,
    ReglaRecargoPago,
    TasaCambio,
    TipoCargoEspecial,
)
from cobranza.mora import annotate_mora_detalle, enriquecer_monto_adeudado_con_recargo
from multisede.models import Sede
from secretaria.models import Alumno

from .models import ComprobantePago
from .tests import (
    PNG_BYTES,
    asignar_rol,
    crear_alumno,
    crear_mensualidad,
    crear_representante_con_portal,
)

User = get_user_model()


class PortalDashboardContratoTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.password = 'clave-portal-2026'
        self.sede = Sede.objects.create(nombre='Sede Principal Test', activa=True)
        self.rep, self.user, self.rep_user = crear_representante_con_portal(
            'V55111222', 'familia.contrato@example.com', self.password,
        )
        self.alumno = crear_alumno(
            self.rep, 'E88000001', nombre='Sofia', apellido='Mendez', sede=self.sede,
        )

    def _auth_portal(self, cedula=None, password=None):
        resp = self.client.post('/api/portal/token/', {
            'cedula_o_email': cedula or self.rep.cedula,
            'contrasena': password or self.password,
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")

    def test_coincidencia_exacta_deuda_portal_caja_y_morosos(self):
        """La deuda del dashboard del portal debe coincidir exactamente con
        cobranza/mora.py (annotate_mora_detalle + recargos) y con las cuotas
        pendientes que cobra caja."""
        hoy = date(2026, 11, 25)
        # 1) Mensualidad vencida con abono parcial ($40 - $10 = $30) + recargo ($5) = $35
        crear_mensualidad(
            self.alumno, 11, 2026, monto='40.00', monto_pagado=Decimal('10.00'),
            fecha_vencimiento=date(2026, 11, 5),
        )
        # 2) Mensualidad futura (por vencer, $40) -> NO entra en deuda vencida ni mora
        crear_mensualidad(
            self.alumno, 12, 2026, monto='40.00',
            fecha_vencimiento=date(2026, 12, 5),
        )
        ReglaRecargoPago.objects.create(
            nombre='Mora tardía', tipo='recargo',
            modo_calculo='monto_fijo_usd', valor=Decimal('5.00'),
            dia_aplicacion=21, vigente_desde=date(2026, 11, 21), activa=True,
        )
        # 3) Cuota inscripción con abono parcial ($100 - $30 = $70)
        CuotaInscripcion.objects.create(
            alumno=self.alumno, periodo_escolar='2026-2027',
            monto_usd=Decimal('100.00'), monto_pagado=Decimal('30.00'),
        )
        # 4) Cuota solvencia ($20 - $5 = $15)
        CuotaSolvencia.objects.create(
            alumno=self.alumno, periodo_escolar='2026-2027', concepto='Solvencia',
            monto_usd=Decimal('20.00'), monto_pagado=Decimal('5.00'),
        )
        # 5) Proyecto de inversión bloqueante ($50 - $10 = $40)
        tipo = TipoCargoEspecial.objects.create(
            nombre='Proyecto de Inversión', monto_defecto_usd=Decimal('50.00'),
            bloquea_inscripcion=True,
        )
        CuotaProyectoInversion.objects.create(
            representante=self.rep, periodo_escolar='2026-2027', tipo_concepto=tipo,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('10.00'),
        )

        # Cálculo canónico de morosos (cobranza/mora.py)
        anotado = enriquecer_monto_adeudado_con_recargo(
            annotate_mora_detalle(Alumno.objects.filter(pk=self.alumno.pk), hoy=hoy),
            hoy=hoy,
        )[0]
        total_morosos = (
            anotado.monto_adeudado
            + anotado.monto_solvencia_adeudado
            + anotado.monto_proyecto_inversion_adeudado
        )
        # 30 (saldo mens) + 5 (recargo) + 70 (inscripcion) + 15 (solvencia) + 40 (proyecto) = 160.00
        self.assertEqual(total_morosos, Decimal('160.00'))

        self._auth_portal()
        with mock.patch('django.utils.timezone.localdate', return_value=hoy):
            resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        resumen = resp.data['resumen_financiero']
        comp = resp.data['composicion_saldo_familiar']
        self.assertEqual(Decimal(str(resumen['total_deuda_usd'])), total_morosos)
        self.assertEqual(Decimal(str(comp['total_saldo_familiar_usd'])), total_morosos)
        self.assertEqual(Decimal(str(comp['deuda_vencida_usd'])), Decimal('35.00'))
        self.assertEqual(Decimal(str(comp['deuda_por_vencer_usd'])), Decimal('40.00'))
        self.assertEqual(Decimal(str(comp['cuotas_especiales_usd'])), Decimal('125.00'))
        self.assertEqual(Decimal(str(comp['cuotas_especiales_detalle']['inscripcion_usd'])), Decimal('70.00'))
        self.assertEqual(Decimal(str(comp['cuotas_especiales_detalle']['solvencia_usd'])), Decimal('15.00'))
        self.assertEqual(Decimal(str(comp['cuotas_especiales_detalle']['proyecto_inversion_usd'])), Decimal('40.00'))
        self.assertEqual(resp.data['alumnos'][0]['estatus_financiero'], 'mora')

    def test_comprobantes_pendientes_no_descuentan_saldo_y_se_reportan_explicitamente(self):
        hoy = date.today()
        m1 = crear_mensualidad(self.alumno, hoy.month, hoy.year, monto='35.00', fecha_vencimiento=hoy)
        comp_obj = ComprobantePago.objects.create(
            mensualidad=m1,
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
            estatus='pendiente',
        )
        comp_obj.mensualidades.set([m1])

        self._auth_portal()
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        # El comprobante pendiente NO se descuenta del saldo familiar
        self.assertEqual(resp.data['resumen_financiero']['total_deuda_usd'], 35.0)
        resumen_comp = resp.data['comprobantes_pendientes_resumen']
        self.assertEqual(resumen_comp['cantidad'], 1)
        self.assertEqual(resumen_comp['monto_total_usd'], 35.0)
        self.assertIs(resumen_comp['afecta_saldo'], False)
        self.assertIn('no se descuentan del saldo', resumen_comp['nota'])
        self.assertEqual(
            resp.data['resumen_financiero']['comprobantes_pendientes_resumen'],
            resumen_comp,
        )

    def test_tasa_bcv_fecha_saldo_ves_y_meta_comun(self):
        hoy = date.today()
        crear_mensualidad(self.alumno, hoy.month, hoy.year, monto='35.00', fecha_vencimiento=hoy)
        tasa = TasaCambio.objects.create(valor_bs=Decimal('42.5000'))

        self._auth_portal()
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        # Contrato nuevo top-level
        self.assertEqual(resp.data['tasa_bcv'], 42.5)
        self.assertEqual(resp.data['tasa_bcv_fecha'], tasa.fecha.isoformat())
        self.assertEqual(resp.data['saldo_familiar_ves'], 1487.5)

        # Retrocompatibilidad en resumen_financiero['tasa_bcv']
        self.assertEqual(Decimal(resp.data['resumen_financiero']['tasa_bcv']['valor']), Decimal('42.5'))
        self.assertEqual(resp.data['resumen_financiero']['saldo_familiar_ves'], 1487.5)

        # Metadatos comunes
        self.assertTrue(resp.data['calculado_en'])
        meta = resp.data['meta']
        self.assertEqual(meta['calculado_en'], resp.data['calculado_en'])
        self.assertEqual(meta['timezone'], settings.TIME_ZONE)
        self.assertEqual(meta['periodo']['tipo'], 'corte_actual')
        self.assertEqual(meta['periodo']['hasta'], hoy.isoformat())
        self.assertEqual(meta['sede']['alcance'], 'unica')
        self.assertEqual(meta['sede']['id'], self.sede.id)
        self.assertEqual(meta['sede']['nombre'], self.sede.nombre)
        self.assertEqual(meta['sede']['sedes_incluidas'], 1)
        self.assertEqual(meta['calidad']['estado'], 'ok')
        self.assertEqual(meta['calidad']['advertencias'], [])

    def test_respuesta_vacia_representante_sin_alumnos_y_sin_tasa(self):
        TasaCambio.objects.all().delete()
        rep_vacio, _, _ = crear_representante_con_portal(
            'V55999000', 'sin.hijos@example.com', self.password,
        )
        self._auth_portal(cedula=rep_vacio.cedula)
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        self.assertEqual(resp.data['alumnos'], [])
        self.assertEqual(resp.data['resumen_financiero']['total_deuda_usd'], 0.0)
        self.assertIsNone(resp.data['tasa_bcv'])
        self.assertIsNone(resp.data['tasa_bcv_fecha'])
        self.assertIsNone(resp.data['saldo_familiar_ves'])
        self.assertEqual(resp.data['comprobantes_pendientes_resumen']['cantidad'], 0)
        self.assertEqual(resp.data['comprobantes_pendientes_resumen']['monto_total_usd'], 0.0)
        self.assertIs(resp.data['comprobantes_pendientes_resumen']['afecta_saldo'], False)
        self.assertEqual(resp.data['composicion_saldo_familiar']['total_saldo_familiar_usd'], 0.0)
        self.assertEqual(resp.data['meta']['sede']['sedes_incluidas'], 0)
        self.assertEqual(resp.data['meta']['calidad']['estado'], 'con_advertencias')
        self.assertTrue(len(resp.data['meta']['calidad']['advertencias']) >= 1)

    def test_respuesta_parcial_alumno_solvente_solo_con_cuota_por_vencer(self):
        TasaCambio.objects.create(valor_bs=Decimal('40.0000'))
        manana = date.today() + timedelta(days=1)
        crear_mensualidad(
            self.alumno, manana.month, manana.year, monto='50.00', fecha_vencimiento=manana,
        )
        self._auth_portal()
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['alumnos'][0]['estatus_financiero'], 'solvente')
        self.assertEqual(resp.data['resumen_financiero']['total_deuda_usd'], 0.0)
        self.assertEqual(resp.data['saldo_familiar_ves'], 0.0)
        comp = resp.data['composicion_saldo_familiar']
        self.assertEqual(comp['deuda_vencida_usd'], 0.0)
        self.assertEqual(comp['deuda_por_vencer_usd'], 50.0)
        self.assertEqual(comp['total_saldo_familiar_usd'], 0.0)

    def test_errores_de_acceso_anonimo_y_token_admin(self):
        # Anónimo
        resp_anon = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp_anon.status_code, 401)

        # Usuario administrativo (sin RepresentanteUser)
        admin = User.objects.create_user(username='dir_test_portal', password='clave-admin-123')
        asignar_rol(admin, 'director')
        token_admin = str(RefreshToken.for_user(admin).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token_admin}')
        resp_admin = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp_admin.status_code, 401)
