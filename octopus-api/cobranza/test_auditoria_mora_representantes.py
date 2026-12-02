"""Tests de regresión de la auditoría de cobranza, mora y deudas de representantes."""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

User = get_user_model()

from authentication.models import PerfilUsuario
from portal.serializers import MensualidadSerializer
from secretaria.models import Alumno, Representante

from .correcciones import anular_pago
from .models import (
    CuotaInscripcion,
    CuotaProyectoInversion,
    Mensualidad,
    Pago,
    TasaCambio,
    TipoCargoEspecial,
)
from .mora import annotate_mora_detalle, q_mensualidad_vencida


class AuditoriaMoraYDeudasTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('auditor', 'auditor@test.com', 'pass1234')
        PerfilUsuario.objects.get_or_create(user=self.user, defaults={'rol': 'director'})
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        TasaCambio.objects.create(valor_bs=Decimal('50.00'), fuente='TEST')

        self.rep = Representante.objects.create(
            cedula='V4400001', nombre='Carlos', apellido='Gomez',
            telefono='0414-1112233', correo='carlos@test.com', direccion='Av 1',
        )
        self.h1 = Alumno.objects.create(
            cedula_escolar='E4400001', nombre='Hijo1', apellido='Gomez',
            fecha_nacimiento=date(2015, 3, 10), dia_limite_pago=5, representante=self.rep,
        )
        self.h2 = Alumno.objects.create(
            cedula_escolar='E4400002', nombre='Hijo2', apellido='Gomez',
            fecha_nacimiento=date(2017, 6, 20), dia_limite_pago=5, representante=self.rep,
        )

    def test_portal_mensualidad_serializer_respeta_abono_parcial(self):
        m = Mensualidad.objects.create(
            alumno=self.h1, mes=10, anio=2026,
            monto_usd=Decimal('100.00'), monto_pagado=Decimal('40.00'),
            fecha_vencimiento=date(2026, 10, 5),
        )
        data = MensualidadSerializer(m).data
        self.assertEqual(Decimal(str(data['saldo'])), Decimal('60.00'))
        self.assertEqual(Decimal(str(data['monto_total'])), Decimal('60.00'))

    def test_estado_cuenta_respeta_abonos_parciales_y_separa_por_vencer(self):
        hoy = timezone.localdate()
        anio_pasado = hoy.year - 1
        anio_futuro = hoy.year + 1
        Mensualidad.objects.create(
            alumno=self.h1, mes=1, anio=anio_pasado,
            monto_usd=Decimal('100.00'), monto_pagado=Decimal('35.00'),
            fecha_vencimiento=date(anio_pasado, 1, 5),
        )
        Mensualidad.objects.create(
            alumno=self.h1, mes=12, anio=anio_futuro,
            monto_usd=Decimal('100.00'), monto_pagado=Decimal('0.00'),
            fecha_vencimiento=date(anio_futuro, 12, 5),
        )
        CuotaInscripcion.objects.create(
            alumno=self.h1, periodo_escolar='2026-2027',
            monto_usd=Decimal('80.00'), monto_pagado=Decimal('30.00'),
        )

        res = self.client.get(f'/api/cobranza/representantes/{self.rep.id}/estado-cuenta/')
        self.assertEqual(res.status_code, 200)
        totales = res.data['totales']
        # Vencida: 65.00 (mensualidad) + 50.00 (inscripción) = 115.00
        self.assertEqual(Decimal(totales['deuda_total_usd']), Decimal('115.00'))
        self.assertEqual(Decimal(totales['por_vencer_usd']), Decimal('100.00'))
        self.assertEqual(Decimal(totales['pagado_total_usd']), Decimal('65.00'))

        grupos = {g['concepto']: g for g in res.data['cargos']}
        self.assertEqual(grupos['mensualidad']['items'][0]['estado'], 'parcial')
        self.assertEqual(grupos['inscripcion']['items'][0]['estado'], 'parcial')

    def test_morosos_no_duplica_cargo_especial_con_hermanos_e_incluye_otros_tipos(self):
        seguro = TipoCargoEspecial.objects.create(
            nombre='Seguro Escolar', monto_defecto_usd=Decimal('75.00'),
            bloquea_inscripcion=True,
        )
        CuotaProyectoInversion.objects.create(
            representante=self.rep, periodo_escolar='2026-2027',
            tipo_concepto=seguro, monto_usd=Decimal('75.00'),
        )

        res = self.client.get('/api/cobranza/morosos/')
        self.assertEqual(res.status_code, 200)
        # Ambos hermanos aparecen en mora, pero el total familiar NO se duplica (75.00, no 150.00)
        self.assertEqual(res.data['count'], 2)
        self.assertEqual(Decimal(res.data['total_proyecto_inversion_usd']), Decimal('75.00'))
        for row in res.data['results']:
            self.assertEqual(Decimal(row['monto_proyecto_inversion_adeudado']), Decimal('75.00'))

    def test_q_mensualidad_vencida_febrero_y_dia_limite_nulo(self):
        # Cuota legacy sin fecha_vencimiento con dia_limite_pago=30 en febrero (28 días)
        self.h1.dia_limite_pago = 30
        self.h1.save(update_fields=['dia_limite_pago'])
        m_feb = Mensualidad.objects.create(
            alumno=self.h1, mes=2, anio=2025,
            monto_usd=Decimal('50.00'), fecha_vencimiento=None,
        )
        self.assertTrue(
            Mensualidad.objects.filter(pk=m_feb.pk).filter(
                q_mensualidad_vencida(date(2025, 2, 28))
            ).exists()
        )

    def test_anular_pago_sincroniza_estatus_alumno_a_mora(self):
        hoy = timezone.localdate()
        anio_pasado = hoy.year - 1
        m = Mensualidad.objects.create(
            alumno=self.h1, mes=1, anio=anio_pasado,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('50.00'),
            pagado=True, fecha_vencimiento=date(anio_pasado, 1, 5),
        )
        self.h1.estatus_financiero = 'solvente'
        self.h1.save(update_fields=['estatus_financiero'])

        pago = Pago.objects.create(
            alumno=self.h1, usuario_receptor=self.user,
            metodo_pago='efectivo', concepto='mensualidad',
            monto_usd=Decimal('50.00'), tasa_aplicada=Decimal('50.00'),
            monto_ves=Decimal('2500.00'),
        )
        pago.mensualidades_pagadas.add(m)

        anular_pago(pago, self.user, 'Error de caja en prueba de auditoría')
        self.h1.refresh_from_db()
        self.assertEqual(self.h1.estatus_financiero, 'mora')
