"""Tests del resolvedor de concepto/período y su integración en el conciliador bancario."""
from datetime import date, datetime, time
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from portal.models import ComprobantePago

from .conciliacion_detalle import (
    resolver_detalle_comprobante,
    resolver_detalle_operacion,
    resolver_detalle_operaciones,
)
from .deudas import registrar_aplicacion
from .models import (
    AplicacionPago,
    ClasificacionPagoManual,
    CuotaInscripcion,
    CuotaProyectoInversion,
    CuotaSolvencia,
    Mensualidad,
    Pago,
    TipoCargoEspecial,
)
from .tests_conciliacion_masiva import URL_CONF, URL_PROP, MasivaBase, aware
from .tests_conciliacion_semiauto import PNG_BYTES, URL_ABIERTO, URL_CAND, URL_CONC


class ResolverDetalleOperacionTest(MasivaBase):
    def setUp(self):
        super().setUp()
        self.tipo_cargo = TipoCargoEspecial.objects.create(
            nombre='Plan de Mejoras',
            monto_defecto_usd=Decimal('25.00'),
            periodicidad='mensual',
            numero_cuotas=3,
            fecha_primera_cuota=date(2026, 9, 1),
        )

    def test_prioridad_1_aplicacion_pago_todos_los_tipos_y_multiples_estudiantes(self):
        p1 = self.pago(referencia='00111001', usd='50.00', alumno=self.alumno, concepto='mixto')
        p2 = self.pago(
            referencia='00111002', usd='35.00', alumno=self.hermano,
            uuid_op=p1.operacion_uuid, concepto='mixto',
        )
        mens = Mensualidad.objects.create(
            alumno=self.alumno, mes=10, anio=2026, monto_usd=Decimal('20.00'), monto_pagado=Decimal('20.00'),
        )
        insc = CuotaInscripcion.objects.create(
            alumno=self.hermano, periodo_escolar='2026-2027',
            monto_usd=Decimal('30.00'), monto_pagado=Decimal('15.00'),
        )
        solv = CuotaSolvencia.objects.create(
            alumno=self.alumno, periodo_escolar='2026-2027',
            concepto='Solvencia Administrativa', monto_usd=Decimal('10.00'), monto_pagado=Decimal('10.00'),
        )
        proy = CuotaProyectoInversion.objects.create(
            representante=self.rep, periodo_escolar='2026-2027',
            tipo_concepto=self.tipo_cargo, numero_cuota=2,
            monto_usd=Decimal('25.00'), monto_pagado=Decimal('25.00'),
        )

        registrar_aplicacion(p1, mens, Decimal('20.00'))
        registrar_aplicacion(p1, insc, Decimal('15.00'))
        registrar_aplicacion(p2, solv, Decimal('10.00'))
        registrar_aplicacion(p2, proy, Decimal('25.00'))
        # Duplicado en pago hermano: debe deduplicarse por (content_type_id, object_id)
        registrar_aplicacion(p2, mens, Decimal('20.00'))

        det = resolver_detalle_operacion(p1.operacion_uuid, pagos=[p1, p2])
        self.assertEqual(det['fuente_concepto'], 'aplicacion_pago')
        self.assertEqual(det['confianza_concepto'], 'alta')
        self.assertFalse(det['periodo_no_identificado'])
        self.assertFalse(det['requiere_revision'])
        self.assertEqual(det['advertencias'], [])
        self.assertEqual(len(det['conceptos']), 4)

        por_tipo = {c['tipo']: c for c in det['conceptos']}
        self.assertEqual(por_tipo['mensualidad']['descripcion'], 'Mensualidad · Octubre 2026')
        self.assertEqual(por_tipo['mensualidad']['periodo'], 'Octubre 2026')
        self.assertEqual(por_tipo['mensualidad']['alumno'], 'Luis Mena')
        self.assertFalse(por_tipo['mensualidad']['es_parcial'])

        self.assertEqual(por_tipo['inscripcion']['descripcion'], 'Inscripción · 2026-2027')
        self.assertEqual(por_tipo['inscripcion']['alumno'], 'Ana Mena')
        self.assertTrue(por_tipo['inscripcion']['es_parcial'])

        self.assertEqual(por_tipo['solvencia']['descripcion'], 'Solvencia · Solvencia Administrativa')
        self.assertEqual(por_tipo['solvencia']['periodo'], '2026-2027')

        self.assertEqual(por_tipo['proyecto_inversion']['etiqueta'], 'Plan de Mejoras')
        self.assertEqual(por_tipo['proyecto_inversion']['cuota'], 2)
        self.assertEqual(
            por_tipo['proyecto_inversion']['descripcion'],
            'Plan de Mejoras · Cuota 2 · 2026-2027',
        )

        self.assertEqual(
            det['concepto_resumen'],
            'Mensualidad · Octubre 2026 + Inscripción · 2026-2027 + '
            'Solvencia · Solvencia Administrativa + Plan de Mejoras · Cuota 2 · 2026-2027',
        )
        self.assertEqual(det['periodos'], ['Octubre 2026', '2026-2027'])
        self.assertEqual(det['periodo_resumen'], 'Octubre 2026, 2026-2027')
        self.assertEqual(det['estudiantes'], ['Luis Mena', 'Ana Mena'])

    def test_prioridad_1_ignora_aplicacion_anulada(self):
        p = self.pago(referencia='00111003', usd='10.00', concepto='mensualidad')
        mens = Mensualidad.objects.create(alumno=self.alumno, mes=9, anio=2026, monto_usd=Decimal('10.00'))
        app = registrar_aplicacion(p, mens, Decimal('10.00'))
        app.anulada_en = timezone.now()
        app.save(update_fields=['anulada_en'])

        # Sin otra relación, debe caer a Prioridad 4 (pago_concepto), NO usar la aplicación anulada
        det = resolver_detalle_operacion(p.operacion_uuid, pagos=[p])
        self.assertEqual(det['fuente_concepto'], 'pago_concepto')
        self.assertEqual(det['confianza_concepto'], 'media')
        self.assertTrue(det['periodo_no_identificado'])
        self.assertEqual(det['concepto_resumen'], 'Mensualidad · período no identificado')

    def test_prioridad_2_m2m_explicita_y_deduplicacion_hermanos(self):
        p1 = self.pago(referencia='00112001', usd='10.00', alumno=self.alumno, concepto='mixto')
        p2 = self.pago(
            referencia='00112002', usd='10.00', alumno=self.hermano,
            uuid_op=p1.operacion_uuid, concepto='mixto',
        )
        mens = Mensualidad.objects.create(alumno=self.alumno, mes=11, anio=2026, monto_usd=Decimal('10.00'))
        insc = CuotaInscripcion.objects.create(
            alumno=self.hermano, periodo_escolar='2026-2027', monto_usd=Decimal('10.00'),
        )
        mens.pagos.add(p1, p2)  # enlazada a ambos pagos hermanos -> debe deduplicarse
        insc.pagos.add(p2)

        det = resolver_detalle_operacion(p1.operacion_uuid, pagos=[p1, p2])
        self.assertEqual(det['fuente_concepto'], 'relacion_explicita')
        self.assertEqual(det['confianza_concepto'], 'alta')
        self.assertFalse(det['periodo_no_identificado'])
        self.assertFalse(det['requiere_revision'])
        self.assertEqual(len(det['conceptos']), 2)
        self.assertEqual(
            det['concepto_resumen'],
            'Mensualidad · Noviembre 2026 + Inscripción · 2026-2027',
        )
        self.assertEqual(det['periodos'], ['Noviembre 2026', '2026-2027'])

    def test_prioridad_3_clasificacion_manual_con_y_sin_periodo(self):
        p1 = self.pago(referencia='00113001', usd='20.00', concepto='mixto')
        p2 = self.pago(
            referencia='00113002', usd='10.00', alumno=self.hermano,
            uuid_op=p1.operacion_uuid, concepto='mixto',
        )
        ClasificacionPagoManual.objects.create(
            pago=p1, tipo='mes_atrasado', mes=5, anio=2026, monto_usd=Decimal('10.00'),
        )
        ClasificacionPagoManual.objects.create(
            pago=p1, tipo='inscripcion', monto_usd=Decimal('10.00'),
        )
        ClasificacionPagoManual.objects.create(
            pago=p2, tipo='proyecto_inversion', monto_usd=Decimal('10.00'),
        )

        det = resolver_detalle_operacion(p1.operacion_uuid, pagos=[p1, p2])
        self.assertEqual(det['fuente_concepto'], 'clasificacion_manual')
        self.assertEqual(det['confianza_concepto'], 'media')
        self.assertFalse(det['periodo_no_identificado'])
        self.assertFalse(det['requiere_revision'])
        self.assertEqual(
            det['concepto_resumen'],
            'Mensualidad · Mayo 2026 + Inscripción + Proyecto de Inversión',
        )
        self.assertEqual(det['periodos'], ['Mayo 2026'])

        # Caso mes_atrasado sin mes/anio (creado directo en BD saltando clean())
        p_sin = self.pago(referencia='00113003', usd='10.00', concepto='mixto')
        ClasificacionPagoManual.objects.create(
            pago=p_sin, tipo='mes_atrasado', mes=None, anio=None, monto_usd=Decimal('10.00'),
        )
        det_sin = resolver_detalle_operacion(p_sin.operacion_uuid, pagos=[p_sin])
        self.assertEqual(det_sin['fuente_concepto'], 'clasificacion_manual')
        self.assertEqual(det_sin['confianza_concepto'], 'media')
        self.assertTrue(det_sin['periodo_no_identificado'])
        self.assertTrue(det_sin['requiere_revision'])
        self.assertEqual(det_sin['concepto_resumen'], 'Mensualidad · período no identificado')
        self.assertEqual(det_sin['periodos'], [])

    def test_prioridad_4_pago_concepto_mensualidad_nunca_infiere_desde_fecha_pago(self):
        p = self.pago_en(aware(2026, 10, 15), referencia='00114001', usd='10.00', concepto='mensualidad')
        det = resolver_detalle_operacion(p.operacion_uuid, pagos=[p])
        self.assertEqual(det['fuente_concepto'], 'pago_concepto')
        self.assertEqual(det['confianza_concepto'], 'media')
        self.assertEqual(det['concepto_resumen'], 'Mensualidad · período no identificado')
        self.assertIsNone(det['periodo_resumen'])
        self.assertEqual(det['periodos'], [])
        self.assertTrue(det['periodo_no_identificado'])
        self.assertTrue(det['requiere_revision'])
        self.assertIn('Mensualidad sin período enlazado; requiere revisión.', det['advertencias'])
        self.assertNotIn('Octubre', det['concepto_resumen'])

    def test_prioridad_4_pago_concepto_no_mensualidad(self):
        p = self.pago(referencia='00114002', usd='10.00', concepto='materiales')
        det = resolver_detalle_operacion(p.operacion_uuid, pagos=[p])
        self.assertEqual(det['fuente_concepto'], 'pago_concepto')
        self.assertEqual(det['confianza_concepto'], 'media')
        self.assertEqual(det['concepto_resumen'], 'Materiales')
        self.assertFalse(det['periodo_no_identificado'])
        self.assertFalse(det['requiere_revision'])

    def test_prioridad_5_mixto_otro_y_conflicto_entre_hermanos(self):
        p_mixto = self.pago(referencia='00115001', usd='10.00', concepto='mixto')
        det_m = resolver_detalle_operacion(p_mixto.operacion_uuid, pagos=[p_mixto])
        self.assertEqual(det_m['fuente_concepto'], 'indeterminado')
        self.assertEqual(det_m['confianza_concepto'], 'baja')
        self.assertTrue(det_m['requiere_revision'])
        self.assertTrue(det_m['advertencias'])

        p_otro = self.pago(referencia='00115002', usd='10.00', concepto='otro')
        det_o = resolver_detalle_operacion(p_otro.operacion_uuid, pagos=[p_otro])
        self.assertEqual(det_o['fuente_concepto'], 'indeterminado')
        self.assertEqual(det_o['confianza_concepto'], 'baja')
        self.assertTrue(det_o['requiere_revision'])

        p_conf1 = self.pago(referencia='00115003', usd='10.00', concepto='mensualidad')
        p_conf2 = self.pago(
            referencia='00115004', usd='10.00', alumno=self.hermano,
            uuid_op=p_conf1.operacion_uuid, concepto='inscripcion',
        )
        det_c = resolver_detalle_operacion(p_conf1.operacion_uuid, pagos=[p_conf1, p_conf2])
        self.assertEqual(det_c['fuente_concepto'], 'indeterminado')
        self.assertEqual(det_c['confianza_concepto'], 'baja')
        self.assertTrue(det_c['requiere_revision'])
        self.assertIn('conceptos distintos', det_c['advertencias'][0].lower())

    def test_batch_y_comprobante_pendiente(self):
        p1 = self.pago(referencia='00116001', usd='10.00', concepto='mensualidad')
        mens1 = Mensualidad.objects.create(alumno=self.alumno, mes=8, anio=2026, monto_usd=Decimal('10.00'))
        registrar_aplicacion(p1, mens1, Decimal('10.00'))

        p2 = self.pago(referencia='00116002', usd='10.00', concepto='mixto')
        batch = resolver_detalle_operaciones({p1.operacion_uuid: [p1], p2.operacion_uuid: [p2]})
        self.assertEqual(batch[p1.operacion_uuid]['confianza_concepto'], 'alta')
        self.assertEqual(batch[p2.operacion_uuid]['confianza_concepto'], 'baja')

        mens_comp = Mensualidad.objects.create(alumno=self.hermano, mes=9, anio=2026, monto_usd=Decimal('15.00'))
        comp = ComprobantePago.objects.create(
            mensualidad=mens_comp,
            archivo=SimpleUploadedFile('c.png', PNG_BYTES, content_type='image/png'),
            referencia_bancaria='88116003',
            banco_receptor=self.banco,
        )
        det_comp = resolver_detalle_comprobante(comp)
        self.assertEqual(det_comp['fuente_concepto'], 'relacion_explicita')
        self.assertEqual(det_comp['confianza_concepto'], 'alta')
        self.assertEqual(det_comp['concepto_resumen'], 'Mensualidad · Septiembre 2026')
        self.assertEqual(det_comp['periodo_resumen'], 'Septiembre 2026')
        self.assertEqual(det_comp['estudiantes'], ['Ana Mena'])


class EndpointsConciliacionDetalleTest(MasivaBase):
    def test_candidatos_incluye_detalle_en_pagos_y_comprobantes(self):
        p = self.pago(referencia='00223456', usd='10.00', concepto='mensualidad')
        mens = Mensualidad.objects.create(alumno=self.alumno, mes=10, anio=2026, monto_usd=Decimal('10.00'))
        registrar_aplicacion(p, mens, Decimal('10.00'))

        comp = self.comprobante(referencia='99223456', usd='10.00', mes=9)

        resp = self.client.get(URL_CAND, {'banco': self.banco.id, 'ref': '223456'})
        self.assertEqual(resp.status_code, 200, resp.data)
        por_tipo = {r['tipo']: r for r in resp.data['resultados']}

        pago_res = por_tipo['pago']
        self.assertEqual(pago_res['concepto_resumen'], 'Mensualidad · Octubre 2026')
        self.assertEqual(pago_res['periodos'], ['Octubre 2026'])
        self.assertEqual(pago_res['periodo_resumen'], 'Octubre 2026')
        self.assertFalse(pago_res['periodo_no_identificado'])
        self.assertEqual(pago_res['confianza_concepto'], 'alta')
        self.assertEqual(pago_res['fuente_concepto'], 'aplicacion_pago')
        self.assertFalse(pago_res['requiere_revision'])
        self.assertIn('detalle_concepto', pago_res)
        self.assertTrue(pago_res['evidencias_concepto'])

        comp_res = por_tipo['comprobante_por_procesar']
        self.assertEqual(comp_res['comprobante_id'], comp.id)
        self.assertEqual(comp_res['concepto_resumen'], 'Mensualidad · Septiembre 2026')
        self.assertEqual(comp_res['confianza_concepto'], 'alta')
        self.assertEqual(comp_res['fuente_concepto'], 'relacion_explicita')

    def test_propuestas_enriquecidas_orden_origen_y_separacion_confianza_match(self):
        # Pago 1: con AplicacionPago -> confianza alta, match exacto
        p_alta = self.pago_en(aware(2026, 10, 2), referencia='00300001', usd='10.00', concepto='mensualidad')
        mens = Mensualidad.objects.create(alumno=self.alumno, mes=10, anio=2026, monto_usd=Decimal('10.00'))
        registrar_aplicacion(p_alta, mens, Decimal('10.00'))

        # Pago 2: concepto mensualidad sin deuda -> confianza media, periodo_no_identificado=True, match exacto
        p_media = self.pago_en(aware(2026, 10, 3), referencia='00300002', usd='10.00', concepto='mensualidad')

        # Pago 3: concepto mixto sin deuda -> confianza baja, requiere_revision=True, match exacto!
        p_baja = self.pago_en(aware(2026, 10, 4), referencia='00300003', usd='10.00', concepto='mixto')

        r = self.client.post(URL_PROP, {
            'banco': self.banco.id,
            'desde': '2026-10-01',
            'hasta': '2026-10-31',
            'tolerancia': '150.00',
            'digitos': 6,
            'transacciones': [
                {'referencia': '300001', 'fecha': '2026-10-02', 'monto': '400.00', 'orden_origen': 0},
                {'referencia': '300002', 'fecha': '2026-10-03', 'monto': '400.00', 'orden_origen': 1},
                {'referencia': '300003', 'fecha': '2026-10-04', 'monto': '400.00', 'orden_origen': 2},
                {'referencia': '999999', 'fecha': '2026-10-05', 'monto': '120.00', 'orden_origen': 3},
            ],
        }, format='json')
        self.assertEqual(r.status_code, 200, r.data)

        por_op = {p['operacion_uuid']: p for p in r.data['propuestas']}
        pa = por_op[str(p_alta.operacion_uuid)]
        pm = por_op[str(p_media.operacion_uuid)]
        pb = por_op[str(p_baja.operacion_uuid)]

        self.assertEqual(pa['estado'], 'exacta')
        self.assertEqual(pa['estado_match'], 'exacta')
        self.assertEqual(pa['confianza_concepto'], 'alta')
        self.assertEqual(pa['transaccion']['orden_origen'], 0)
        self.assertTrue(pa['evidencias_match'])

        self.assertEqual(pm['estado_match'], 'exacta')
        self.assertEqual(pm['confianza_concepto'], 'media')
        self.assertTrue(pm['periodo_no_identificado'])
        self.assertTrue(pm['requiere_revision'])
        self.assertEqual(pm['concepto_resumen'], 'Mensualidad · período no identificado')
        self.assertEqual(pm['transaccion']['orden_origen'], 1)

        # Match exacto independiente de confianza baja en concepto
        self.assertEqual(pb['estado_match'], 'exacta')
        self.assertEqual(pb['confianza_concepto'], 'baja')
        self.assertTrue(pb['requiere_revision'])
        self.assertEqual(pb['transaccion']['orden_origen'], 2)

        resumen = r.data['resumen']
        self.assertEqual(resumen['tolerancia_aplicada_ves'], '150.00')
        self.assertEqual(resumen['digitos_comparados'], 6)
        self.assertEqual(resumen['por_confianza'], {'alta': 1, 'media': 1, 'baja': 1})
        self.assertEqual(resumen['periodos_no_identificados'], 1)
        self.assertEqual(resumen['requieren_revision'], 2)

        self.assertEqual(len(r.data['sin_operacion']), 1)
        so = r.data['sin_operacion'][0]
        self.assertEqual(so['referencia'], '999999')
        self.assertEqual(so['orden_origen'], 3)
        self.assertEqual(so['estado_match'], 'sin_operacion')
        self.assertEqual(so['evidencias_match'], ['Sin operación coincidente en el sistema'])

    def test_conciliar_y_lote_abierto_devuelven_conciliaciones_enriquecidas(self):
        p = self.pago(referencia='00400001', usd='10.00', concepto='mensualidad')
        mens = Mensualidad.objects.create(alumno=self.alumno, mes=10, anio=2026, monto_usd=Decimal('10.00'))
        registrar_aplicacion(p, mens, Decimal('10.00'))

        r = self.client.post(
            URL_CONC,
            self.body(p.operacion_uuid, monto='400.00', ref='00400001', fecha='2026-10-02'),
            format='json',
        )
        self.assertEqual(r.status_code, 201, r.data)
        conc = r.data['conciliacion']
        self.assertEqual(conc['concepto_resumen'], 'Mensualidad · Octubre 2026')
        self.assertEqual(conc['periodo_resumen'], 'Octubre 2026')
        self.assertEqual(conc['confianza_concepto'], 'alta')
        self.assertFalse(conc['requiere_revision'])
        self.assertEqual(conc['representante'], 'Rosa Mena')
        self.assertEqual(conc['alumnos'], ['Luis Mena'])
        self.assertEqual(conc['referencia_sistema'], '00400001')
        self.assertIn('fecha_sistema', conc)
        self.assertIn('detalle_concepto', conc)

        lote_resp = self.client.get(URL_ABIERTO)
        self.assertEqual(lote_resp.status_code, 200)
        conc_lote = lote_resp.data['lote']['conciliaciones'][0]
        self.assertEqual(conc_lote['concepto_resumen'], 'Mensualidad · Octubre 2026')
        self.assertEqual(conc_lote['representante'], 'Rosa Mena')

    def test_confirmar_masiva_devuelve_conciliacion_enriquecida_y_tolerancia(self):
        p = self.pago_en(aware(2026, 10, 2), referencia='00500001', usd='10.00', concepto='mensualidad')
        mens = Mensualidad.objects.create(alumno=self.alumno, mes=10, anio=2026, monto_usd=Decimal('10.00'))
        registrar_aplicacion(p, mens, Decimal('10.00'))

        r = self.client.post(URL_CONF, {
            'banco': self.banco.id,
            'tolerancia': '125.50',
            'archivo': 'estado.xlsx',
            'items': [{
                'operacion_uuid': str(p.operacion_uuid),
                'transaccion': {'referencia': '00500001', 'fecha': '2026-10-02', 'monto': '400.00'},
            }],
        }, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['tolerancia_aplicada_ves'], '125.50')
        self.assertEqual(len(r.data['conciliadas']), 1)
        item = r.data['conciliadas'][0]
        self.assertEqual(item['indice'], 0)
        self.assertIn('conciliacion_id', item)
        self.assertEqual(item['conciliacion']['id'], item['conciliacion_id'])
        self.assertEqual(item['conciliacion']['concepto_resumen'], 'Mensualidad · Octubre 2026')
        self.assertEqual(item['conciliacion']['confianza_concepto'], 'alta')
        self.assertEqual(item['conciliacion']['representante'], 'Rosa Mena')
        self.assertEqual(item['conciliacion']['alumnos'], ['Luis Mena'])
