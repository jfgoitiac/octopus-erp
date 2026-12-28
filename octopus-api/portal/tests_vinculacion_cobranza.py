"""
Tests de integración para la vinculación entre reportes del portal y pagos de
Cobranza: selección en caja, vinculación a pago existente sin duplicar
operaciones ni recibos, idempotencia, ambigüedad, permisos por sede, filtros y
conteos de Revisión de pagos.
"""
from datetime import timedelta
from decimal import Decimal
import uuid
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from cobranza.models import AplicacionPago, BancoInstitucional, Pago
from multisede.models import PermisoSede, Sede
from usuarios.models import LogAuditoria

from .models import AvisoPortal, ComprobantePago
from .tests import PNG_BYTES, crear_alumno, crear_mensualidad
from .tests_revision_comprobantes import RevisionBase, URL

User = get_user_model()


class VinculacionPagosTests(RevisionBase):
    def _crear_pago_previo(self, mensualidades, referencia='987654', monto_usd='35.00',
                           metodo='transferencia', multi_fila=False, sede=None, estatus='completado'):
        op_uuid = uuid.uuid4()
        alu_titular = mensualidades[0].alumno
        filas = []
        if multi_fila:
            mitad = (Decimal(monto_usd) / 2).quantize(Decimal('0.01'))
            resto = Decimal(monto_usd) - mitad
            p1 = Pago.objects.create(
                alumno=alu_titular, usuario_receptor=self.admin, banco_receptor=self.banco,
                operacion_uuid=op_uuid, metodo_pago=metodo, concepto='mensualidad',
                monto_usd=mitad, tasa_aplicada=Decimal('50.0000'),
                monto_ves=mitad * 50, referencia=referencia, estatus=estatus, sede=sede,
            )
            p2 = Pago.objects.create(
                alumno=alu_titular, usuario_receptor=self.admin, banco_receptor=self.banco,
                operacion_uuid=op_uuid, metodo_pago='efectivo', concepto='mensualidad',
                monto_usd=resto, tasa_aplicada=Decimal('50.0000'),
                monto_ves=resto * 50, referencia='', estatus=estatus, sede=sede,
            )
            filas = [p1, p2]
        else:
            p1 = Pago.objects.create(
                alumno=alu_titular, usuario_receptor=self.admin, banco_receptor=self.banco,
                operacion_uuid=op_uuid, metodo_pago=metodo, concepto='mensualidad',
                monto_usd=Decimal(monto_usd), tasa_aplicada=Decimal('50.0000'),
                monto_ves=Decimal(monto_usd) * 50, referencia=referencia, estatus=estatus, sede=sede,
            )
            filas = [p1]

        for p in filas:
            p.mensualidades_pagadas.set(mensualidades)

        from cobranza.deudas import registrar_aplicacion
        for m in mensualidades:
            m.monto_pagado = m.monto_usd
            m.save()
            registrar_aplicacion(filas[0], m, m.monto_usd, Decimal('0.00'))
        return filas[0], filas

    def test_vincular_a_pago_existente_conserva_contabilidad_y_no_reenvia_recibo(self):
        pago_principal, _ = self._crear_pago_previo([self.mensualidad], multi_fila=True)
        factura_original = pago_principal.factura_id
        pagos_antes = Pago.objects.count()
        apps_antes = AplicacionPago.objects.count()
        saldo_antes = self.mensualidad.monto_usd - self.mensualidad.monto_pagado

        self._auth_admin()
        with mock.patch('notificaciones.tasks.task_notificar_comprobante_resuelto.delay') as delay_comp, \
                mock.patch('notificaciones.tasks.task_notificar_pago_exitoso.delay') as delay_pago:
            resp = self.client.post(
                f'{URL}{self.comprobante.id}/vincular-pago/',
                {
                    'pago_id': pago_principal.id,
                    'observaciones': 'Evidencia recibida por correo.',
                    'canal_evidencia': 'correo',
                },
                format='json',
            )

        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertFalse(resp.data['idempotente'])
        self.assertEqual(resp.data['origen_resolucion'], 'vinculacion_previa')
        self.assertEqual(resp.data['canal_evidencia'], 'correo')
        self.assertEqual(resp.data['pago']['factura_id'], factura_original)

        # Ningún pago, aplicación ni saldo nuevo.
        self.assertEqual(Pago.objects.count(), pagos_antes)
        self.assertEqual(AplicacionPago.objects.count(), apps_antes)
        self.mensualidad.refresh_from_db()
        self.assertEqual(self.mensualidad.monto_usd - self.mensualidad.monto_pagado, saldo_antes)

        # Estado actualizado y auditoría registrada.
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.estatus, 'aprobado')
        self.assertEqual(self.comprobante.pago_id, pago_principal.id)
        self.assertEqual(self.comprobante.origen_resolucion, 'vinculacion_previa')
        self.assertEqual(self.comprobante.canal_evidencia, 'correo')
        self.assertEqual(self.comprobante.referencia_bancaria, '987654')
        self.assertTrue(LogAuditoria.objects.filter(
            accion='VINCULACION_COMPROBANTE_PAGO_EXISTENTE',
            usuario=self.admin,
        ).exists())

        # Aviso portal sí, correo de recibo NO.
        delay_comp.assert_called_once_with(self.comprobante.id)
        delay_pago.assert_not_called()

        # Idempotencia: repetir el mismo vínculo devuelve 200 sin repetir efectos.
        avisos_antes = AvisoPortal.objects.count()
        logs_antes = LogAuditoria.objects.count()
        with mock.patch('notificaciones.tasks.task_notificar_comprobante_resuelto.delay') as delay_comp_2:
            resp2 = self.client.post(
                f'{URL}{self.comprobante.id}/vincular-pago/',
                {'pago_id': pago_principal.id, 'canal_evidencia': 'correo'},
                format='json',
            )
        self.assertEqual(resp2.status_code, 200, resp2.content)
        self.assertTrue(resp2.data['idempotente'])
        self.assertEqual(AvisoPortal.objects.count(), avisos_antes)
        self.assertEqual(LogAuditoria.objects.count(), logs_antes)
        delay_comp_2.assert_not_called()

    def test_vincular_a_operacion_anulada_devuelve_409(self):
        pago_anulado, _ = self._crear_pago_previo([self.mensualidad], estatus='anulado')
        self._auth_admin()
        resp = self.client.post(
            f'{URL}{self.comprobante.id}/vincular-pago/',
            {'pago_id': pago_anulado.id},
            format='json',
        )
        self.assertEqual(resp.status_code, 409, resp.content)
        self.assertEqual(resp.data['codigo'], 'operacion_anulada')
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.estatus, 'pendiente')

    def test_vincular_a_otra_operacion_distinta_despues_de_aprobar_devuelve_409(self):
        pago1, _ = self._crear_pago_previo([self.mensualidad], referencia='111111')
        pago2, _ = self._crear_pago_previo([self.mensualidad], referencia='222222')
        self._auth_admin()
        r1 = self.client.post(
            f'{URL}{self.comprobante.id}/vincular-pago/',
            {'pago_id': pago1.id},
            format='json',
        )
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post(
            f'{URL}{self.comprobante.id}/vincular-pago/',
            {'pago_id': pago2.id},
            format='json',
        )
        self.assertEqual(r2.status_code, 409, r2.content)

    def test_busqueda_compatibles_detecta_ambiguedad_y_no_cierra_solo(self):
        self._crear_pago_previo([self.mensualidad], referencia='AAA111')
        self._crear_pago_previo([self.mensualidad], referencia='BBB222')
        self._auth_admin()
        resp = self.client.get(f'{URL}{self.comprobante.id}/pagos-compatibles/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['coincidencias_compatibles'], 2)
        self.assertTrue(resp.data['es_ambigua'])
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.estatus, 'pendiente')

    def test_conflicto_referencia_estructurado_en_registrar_pago(self):
        pago_prev, _ = self._crear_pago_previo([self.mensualidad], referencia='777888', metodo='pago_movil')
        # Otra cuota impaga del mismo alumno para probar colisión de referencia.
        hoy = timezone.localdate()
        otra = crear_mensualidad(self.alumno, (hoy.month % 12) + 1, hoy.year + (1 if hoy.month == 12 else 0))
        comp2 = self._comprobante(otra)
        self._auth_admin()
        resp = self.client.post('/api/cobranza/registrar-pago/', {
            'alumnos': [{'alumno_id': self.alumno.id, 'mensualidad_ids': [otra.id]}],
            'concepto': 'mensualidad',
            'pagos': [{
                'metodo_pago': 'pago_movil', 'monto_ves': '1750.00',
                'referencia': '777888', 'banco_receptor_id': self.banco.id,
            }],
            'comprobante_portal_id': comp2.id,
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        ref_dup = resp.data['referencia_duplicada']
        self.assertEqual(ref_dup['tipo_conflicto'], 'pago_registrado')
        self.assertEqual(ref_dup['pago_id'], pago_prev.id)
        self.assertTrue(ref_dup['puede_vincular'])

    def test_filtros_conteos_y_orden_mas_antiguo_primero(self):
        hoy = timezone.localdate()
        mes2 = (hoy.month % 12) + 1
        anio2 = hoy.year + (1 if hoy.month == 12 else 0)
        m2 = crear_mensualidad(self.alumno, mes2, anio2)
        comp_nuevo = self._comprobante(m2)
        ComprobantePago.objects.filter(pk=self.comprobante.pk).update(
            fecha_subida=timezone.now() - timedelta(days=5)
        )
        ComprobantePago.objects.filter(pk=comp_nuevo.pk).update(
            fecha_subida=timezone.now() - timedelta(hours=2)
        )
        m3 = crear_mensualidad(self.alumno, (mes2 % 12) + 1, anio2 + (1 if mes2 == 12 else 0))
        self._comprobante(m3, estatus='rechazado', observaciones='Ilegible')

        self._auth_admin()
        resp = self.client.get(f'{URL}?estatus=pendiente&incluir_meta=1')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['conteos'], {'pendiente': 2, 'aprobado': 0, 'rechazado': 1})
        self.assertEqual([r['id'] for r in resp.data['results']], [self.comprobante.id, comp_nuevo.id])

        # Filtro por período.
        periodo = f'{anio2}-{mes2:02d}'
        resp_p = self.client.get(f'{URL}?estatus=pendiente&periodo={periodo}&incluir_meta=1')
        self.assertEqual(resp_p.status_code, 200)
        self.assertEqual(resp_p.data['conteos']['pendiente'], 1)
        self.assertEqual(resp_p.data['results'][0]['id'], comp_nuevo.id)
        self.assertTrue(resp_p.data['filtros_activos'])

    def test_permisos_por_sede_bloquean_comprobante_de_otra_sede(self):
        sede_a = Sede.objects.create(nombre='Sede A', activa=True)
        sede_b = Sede.objects.create(nombre='Sede B', activa=True)
        self.alumno.sede = sede_a
        self.alumno.save(update_fields=['sede'])

        alu_b = crear_alumno(self.rep, 'CE-SEDE-B', nombre='SedeB')
        alu_b.sede = sede_b
        alu_b.save(update_fields=['sede'])
        hoy = timezone.localdate()
        m_b = crear_mensualidad(alu_b, hoy.month, hoy.year)
        comp_b = self._comprobante(m_b)

        PermisoSede.objects.create(user=self.admin, sede=sede_a, rol='cobranza', activo=True)
        self._auth_admin()

        # Solo ve comprobante de Sede A en la lista.
        resp_lista = self.client.get(f'{URL}?estatus=pendiente')
        self.assertEqual(resp_lista.status_code, 200)
        self.assertEqual([c['id'] for c in resp_lista.data], [self.comprobante.id])

        # Acceso directo a comprobante de Sede B devuelve 404.
        self.assertEqual(self.client.get(f'{URL}{comp_b.id}/').status_code, 404)
        self.assertEqual(self.client.get(f'{URL}{comp_b.id}/pagos-compatibles/').status_code, 404)

        pago_b, _ = self._crear_pago_previo([m_b], referencia='SEDEB1', sede=sede_b)
        self.assertEqual(
            self.client.post(f'{URL}{comp_b.id}/vincular-pago/', {'pago_id': pago_b.id}, format='json').status_code,
            404,
        )

    def test_sufijo_referencia_requiere_confirmacion_manual_y_nota_obligatoria(self):
        self.comprobante.referencia_bancaria = '3701130657216'
        self.comprobante.metodo_pago = 'transferencia'
        self.comprobante.banco_receptor = self.banco
        self.comprobante.save(update_fields=['referencia_bancaria', 'metodo_pago', 'banco_receptor'])

        pago_prev, _ = self._crear_pago_previo(
            [self.mensualidad], referencia='657216', metodo='transferencia',
        )
        self._auth_admin()

        resp_list = self.client.get(f'{URL}{self.comprobante.id}/pagos-compatibles/')
        self.assertEqual(resp_list.status_code, 200)
        op = resp_list.data['operaciones'][0]
        self.assertFalse(op['compatible'])
        self.assertTrue(op['requiere_confirmacion_referencia'])
        self.assertTrue(op['permite_vinculo_confirmado'])
        self.assertEqual(op['referencia_linea_sufijo'], '657216')

        # Sin confirmación ni nota => 409.
        r_sin = self.client.post(
            f'{URL}{self.comprobante.id}/vincular-pago/',
            {'pago_id': pago_prev.id},
            format='json',
        )
        self.assertEqual(r_sin.status_code, 409)
        self.assertEqual(r_sin.data['codigo'], 'confirmacion_referencia_requerida')

        # Con confirmación y sin nota => 409.
        r_sin_nota = self.client.post(
            f'{URL}{self.comprobante.id}/vincular-pago/',
            {'pago_id': pago_prev.id, 'confirmar_referencia_parcial': True},
            format='json',
        )
        self.assertEqual(r_sin_nota.status_code, 409)
        self.assertEqual(r_sin_nota.data['codigo'], 'confirmacion_referencia_requerida')

        # Con confirmación explícita y nota => 200 + auditoría completa.
        with mock.patch('notificaciones.tasks.task_notificar_comprobante_resuelto.delay'), \
                mock.patch('notificaciones.tasks.task_notificar_pago_exitoso.delay') as delay_pago:
            r_ok = self.client.post(
                f'{URL}{self.comprobante.id}/vincular-pago/',
                {
                    'pago_id': pago_prev.id,
                    'confirmar_referencia_parcial': True,
                    'observaciones': 'Caja registró los últimos 6 dígitos del comprobante Banesco.',
                },
                format='json',
            )
        self.assertEqual(r_ok.status_code, 200, r_ok.content)
        delay_pago.assert_not_called()
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.referencia_bancaria, '3701130657216')
        log = LogAuditoria.objects.filter(accion='VINCULACION_COMPROBANTE_PAGO_EXISTENTE').latest('id')
        self.assertTrue(log.detalles['confirmacion_referencia_parcial'])
        self.assertEqual(log.detalles['referencia_pago'], '657216')

    def test_sufijo_corto_menor_a_6_digitos_se_rechaza(self):
        self.comprobante.referencia_bancaria = '3701130657216'
        self.comprobante.metodo_pago = 'transferencia'
        self.comprobante.banco_receptor = self.banco
        self.comprobante.save(update_fields=['referencia_bancaria', 'metodo_pago', 'banco_receptor'])

        self._crear_pago_previo([self.mensualidad], referencia='57216', metodo='transferencia')
        self._auth_admin()
        resp = self.client.get(f'{URL}{self.comprobante.id}/pagos-compatibles/')
        op = resp.data['operaciones'][0]
        self.assertFalse(op['compatible'])
        self.assertFalse(op['requiere_confirmacion_referencia'])
        self.assertFalse(op['permite_vinculo_confirmado'])
