"""
Tests del Portal de Representantes.

Cubren los flujos críticos:
  - Login del portal (token JWT separado del panel admin)
  - Aislamiento de datos entre representantes (IDOR)
  - Subida y validación de comprobantes de pago
  - Recordatorios de cobranza (días 0/5/10/15)
"""
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection
from rest_framework.test import APIClient

from authentication.models import PerfilUsuario
from cobranza.models import CuotaProyectoInversion, Mensualidad, Pago, ReglaRecargoPago, TasaCambio
from secretaria.models import Alumno, Representante

from .models import ComprobantePago, RepresentanteUser, asignar_rol_portal

User = get_user_model()

# PNG válido de 1x1 px (magic bytes reales)
PNG_BYTES = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
    b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


def crear_representante_con_portal(cedula, correo, password):
    """Helper: crea Representante + usuario Django + RepresentanteUser."""
    rep = Representante.objects.create(
        cedula=cedula,
        nombre='Maria',
        apellido='Gonzalez',
        telefono='04141234567',
        correo=correo,
        direccion='Av. Principal',
    )
    user = User.objects.create_user(username=cedula, password=password, email=correo)
    rep_user = RepresentanteUser.objects.create(representante=rep, user=user)
    asignar_rol_portal(user)  # mismo flujo que las vistas de activación
    return rep, user, rep_user


def asignar_rol(user, rol):
    """El signal create_perfil_usuario ya creó el perfil; solo cambia el rol."""
    user.perfil.rol = rol
    user.perfil.save(update_fields=['rol'])


def crear_alumno(representante, cedula_escolar, **kwargs):
    defaults = dict(
        nombre='Pedro',
        apellido='Gonzalez',
        fecha_nacimiento=date(2015, 3, 10),
        grado_seccion='1er Grado A',
    )
    defaults.update(kwargs)
    return Alumno.objects.create(
        representante=representante,
        cedula_escolar=cedula_escolar,
        **defaults,
    )


def crear_mensualidad(alumno, mes, anio, monto='35.00', **kwargs):
    """Crea una mensualidad sin disparar la programación de notificaciones."""
    with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
        return Mensualidad.objects.create(
            alumno=alumno, mes=mes, anio=anio, monto_usd=Decimal(monto), **kwargs
        )


class PortalTestBase(TestCase):
    def setUp(self):
        cache.clear()  # evita que el throttle de login acumule entre tests
        self.client = APIClient()
        self.password = 'clave-segura-123'
        self.rep, self.user, self.rep_user = crear_representante_con_portal(
            'V11111111', 'rep1@example.com', self.password
        )
        self.alumno = crear_alumno(self.rep, 'E84000001')
        hoy = date.today()
        # Vence hoy: ya cuenta como vencida (mismo día inclusive, ver
        # cobranza/mora.py) sin depender del día del mes en que corra el test.
        self.mensualidad = crear_mensualidad(self.alumno, hoy.month, hoy.year, fecha_vencimiento=hoy)

    def login_portal(self, cedula=None, password=None):
        resp = self.client.post('/api/portal/token/', {
            'cedula_o_email': cedula or self.rep.cedula,
            'contrasena': password or self.password,
        })
        return resp

    def auth_portal(self):
        resp = self.login_portal()
        assert resp.status_code == 200, resp.content
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")


class PortalLoginTests(PortalTestBase):
    def test_login_con_cedula_ok(self):
        resp = self.login_portal()
        self.assertEqual(resp.status_code, 200)
        self.assertIn('access', resp.data)
        # SEGURIDAD: el refresh token ya no viaja en el body — solo en la
        # cookie HttpOnly `portal_refresh_token` (ver portal/views.py).
        self.assertNotIn('refresh', resp.data)
        self.assertEqual(resp.data['cedula'], self.rep.cedula)

        cookie = resp.cookies.get('portal_refresh_token')
        self.assertIsNotNone(cookie)
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['path'], '/api/portal/')
        self.assertTrue(cookie.value)

    def test_login_con_correo_ok(self):
        resp = self.login_portal(cedula='rep1@example.com')
        self.assertEqual(resp.status_code, 200)

    def test_login_contrasena_incorrecta(self):
        resp = self.login_portal(password='incorrecta')
        self.assertEqual(resp.status_code, 400)

    def test_login_portal_desactivado(self):
        self.rep_user.esta_activo = False
        self.rep_user.save()
        resp = self.login_portal()
        self.assertEqual(resp.status_code, 400)

    def test_login_representante_sin_portal(self):
        Representante.objects.create(
            cedula='V22222222', nombre='Ana', apellido='Diaz',
            telefono='0414', correo='ana@example.com', direccion='X',
        )
        resp = self.login_portal(cedula='V22222222', password='loquesea123')
        self.assertEqual(resp.status_code, 400)


class PortalResetPasswordTests(PortalTestBase):
    def _extraer_uid_token(self):
        """El link va en el cuerpo HTML del email; lo parseamos de la query string."""
        import re
        cuerpo_html = mail.outbox[-1].alternatives[0][0]
        # Django auto-escapa "&" a "&amp;" al renderizar el link en el template HTML.
        match = re.search(r'uid=([^&"]+)&(?:amp;)?token=([^&"]+)', cuerpo_html)
        self.assertIsNotNone(match, 'No se encontró el link de reset en el email.')
        return match.group(1), match.group(2)

    def test_solicitar_reset_cedula_existente_envia_email(self):
        resp = self.client.post('/api/portal/reset-password/solicitar/', {
            'cedula_o_email': self.rep.cedula,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.rep.correo])

    def test_solicitar_reset_cedula_inexistente_no_revela_nada(self):
        """SEGURIDAD: misma respuesta 200 + mismo mensaje, sin enviar email —
        evita que alguien tantee qué cédulas tienen portal activo."""
        resp_existente = self.client.post('/api/portal/reset-password/solicitar/', {
            'cedula_o_email': self.rep.cedula,
        })
        cache.clear()  # no queremos que el throttle interfiera en esta comparación
        resp_inexistente = self.client.post('/api/portal/reset-password/solicitar/', {
            'cedula_o_email': 'V99999999',
        })
        self.assertEqual(resp_existente.status_code, resp_inexistente.status_code)
        self.assertEqual(resp_existente.data, resp_inexistente.data)
        self.assertEqual(len(mail.outbox), 1)  # solo el de la cédula real

    def test_solicitar_reset_portal_desactivado_no_envia_email(self):
        self.rep_user.esta_activo = False
        self.rep_user.save()
        resp = self.client.post('/api/portal/reset-password/solicitar/', {
            'cedula_o_email': self.rep.cedula,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_confirmar_reset_con_token_valido_cambia_password(self):
        self.client.post('/api/portal/reset-password/solicitar/', {'cedula_o_email': self.rep.cedula})
        uid, token = self._extraer_uid_token()

        resp = self.client.post('/api/portal/reset-password/confirmar/', {
            'uid': uid, 'token': token,
            'contrasena_nueva': 'nueva-clave-456', 'confirmar': 'nueva-clave-456',
        })
        self.assertEqual(resp.status_code, 200)

        # La clave vieja ya no sirve, la nueva sí
        self.assertEqual(self.login_portal(password=self.password).status_code, 400)
        self.assertEqual(self.login_portal(password='nueva-clave-456').status_code, 200)

    def test_confirmar_reset_token_ya_usado_falla(self):
        self.client.post('/api/portal/reset-password/solicitar/', {'cedula_o_email': self.rep.cedula})
        uid, token = self._extraer_uid_token()
        datos = {'uid': uid, 'token': token, 'contrasena_nueva': 'clave-uno-123', 'confirmar': 'clave-uno-123'}

        primero = self.client.post('/api/portal/reset-password/confirmar/', datos)
        self.assertEqual(primero.status_code, 200)

        # El token de Django incorpora el hash de password: al cambiar la clave
        # arriba, reusar el mismo token ya debe fallar.
        segundo = self.client.post('/api/portal/reset-password/confirmar/', {
            **datos, 'contrasena_nueva': 'clave-dos-456', 'confirmar': 'clave-dos-456',
        })
        self.assertEqual(segundo.status_code, 400)

    def test_confirmar_reset_token_invalido_falla(self):
        resp = self.client.post('/api/portal/reset-password/confirmar/', {
            'uid': 'basura', 'token': 'basura',
            'contrasena_nueva': 'clave-uno-123', 'confirmar': 'clave-uno-123',
        })
        self.assertEqual(resp.status_code, 400)

    def test_confirmar_reset_passwords_no_coinciden_falla(self):
        self.client.post('/api/portal/reset-password/solicitar/', {'cedula_o_email': self.rep.cedula})
        uid, token = self._extraer_uid_token()
        resp = self.client.post('/api/portal/reset-password/confirmar/', {
            'uid': uid, 'token': token,
            'contrasena_nueva': 'clave-uno-123', 'confirmar': 'otra-clave-456',
        })
        self.assertEqual(resp.status_code, 400)


class PortalRefreshCookieTests(PortalTestBase):
    """
    Refresh y logout del portal ahora usan la cookie HttpOnly
    `portal_refresh_token` (path=/api/portal/) en vez de un refresh token en
    el body — mismo patrón que el panel admin (authentication/cookie_views.py).
    """

    def test_refresh_sin_cookie_devuelve_401(self):
        resp = self.client.post('/api/portal/token/refresh/', {})
        self.assertEqual(resp.status_code, 401)

    def test_refresh_con_cookie_emite_nuevo_access_y_rota_cookie(self):
        login_resp = self.login_portal()
        self.assertEqual(login_resp.status_code, 200)
        cookie_original = login_resp.cookies['portal_refresh_token'].value

        # El test client de Django re-envía las cookies recibidas en respuestas
        # anteriores en las siguientes peticiones del mismo client, igual que
        # haría el navegador con `withCredentials`.
        refresh_resp = self.client.post('/api/portal/token/refresh/', {})
        self.assertEqual(refresh_resp.status_code, 200, refresh_resp.content)
        self.assertIn('access', refresh_resp.data)
        self.assertNotIn('refresh', refresh_resp.data)

        # ROTATE_REFRESH_TOKENS=True: la cookie debe rotar a un valor distinto.
        nueva_cookie = refresh_resp.cookies.get('portal_refresh_token')
        self.assertIsNotNone(nueva_cookie)
        self.assertNotEqual(nueva_cookie.value, cookie_original)

    def test_logout_borra_la_cookie_y_blacklistea_el_refresh(self):
        login_resp = self.login_portal()
        self.assertEqual(login_resp.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_resp.data['access']}")

        logout_resp = self.client.post('/api/portal/logout/')
        self.assertEqual(logout_resp.status_code, 200)
        cookie = logout_resp.cookies.get('portal_refresh_token')
        # delete_cookie() responde con la cookie vacía y expirada, no ausente.
        self.assertIsNotNone(cookie)
        self.assertEqual(cookie.value, '')

        # El refresh original ya no debe servir tras el logout (blacklist).
        refresh_resp = self.client.post('/api/portal/token/refresh/', {})
        self.assertEqual(refresh_resp.status_code, 401)


class PortalDashboardTests(PortalTestBase):
    def test_dashboard_requiere_autenticacion(self):
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 401)

    def test_dashboard_ok(self):
        self.auth_portal()
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['representante']['cedula'], self.rep.cedula)
        self.assertEqual(len(resp.data['alumnos']), 1)
        self.assertEqual(
            float(resp.data['resumen_financiero']['total_deuda_usd']), 35.0
        )

    def test_dashboard_actualiza_deuda_el_dia_que_comienza_el_recargo(self):
        """Una sesión nueva del portal cotiza con la fecha actual: el día 20
        muestra capital y desde el 21 incluye el recargo de la regla activa."""
        self.mensualidad.monto_usd = Decimal('30.00')
        self.mensualidad.mes = 11
        self.mensualidad.anio = 2026
        self.mensualidad.fecha_vencimiento = date(2026, 11, 1)
        self.mensualidad.save(update_fields=['monto_usd', 'mes', 'anio', 'fecha_vencimiento'])
        ReglaRecargoPago.objects.create(
            nombre='Recargo desde el 21', tipo='recargo',
            modo_calculo='monto_fijo_usd', valor=Decimal('5.00'),
            dia_aplicacion=21, vigente_desde=date(2026, 11, 21), activa=True,
        )
        self.auth_portal()

        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 20)):
            antes = self.client.get('/api/portal/dashboard/').data['resumen_financiero']
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 21)):
            desde = self.client.get('/api/portal/dashboard/').data['resumen_financiero']

        self.assertEqual(Decimal(str(antes['total_deuda_usd'])), Decimal('30.00'))
        self.assertEqual(Decimal(antes['mensualidades_vencidas'][0]['monto_total']), Decimal('30.00'))
        self.assertEqual(Decimal(str(desde['total_deuda_usd'])), Decimal('35.00'))
        self.assertEqual(Decimal(desde['mensualidades_vencidas'][0]['monto_recargo']), Decimal('5.00'))
        self.assertEqual(Decimal(desde['mensualidades_vencidas'][0]['monto_total']), Decimal('35.00'))

    def test_deuda_total_suma_a_todos_los_hijos_y_trae_el_desglose(self):
        hermana = crear_alumno(self.rep, 'E84000099', nombre='Ana')
        hoy = date.today()
        crear_mensualidad(hermana, hoy.month, hoy.year, fecha_vencimiento=hoy)
        self.auth_portal()
        resumen = self.client.get('/api/portal/dashboard/').data['resumen_financiero']
        self.assertEqual(float(resumen['total_deuda_usd']), 70.0)
        por_alumno = {d['alumno_id']: d['deuda_usd'] for d in resumen['deuda_por_alumno']}
        self.assertEqual(por_alumno, {self.alumno.id: 35.0, hermana.id: 35.0})

    def test_mensualidades_traen_fecha_de_vencimiento(self):
        """La fecha de vencimiento real de la cuota, la misma que usa mora."""
        self.auth_portal()
        vencida = self.client.get('/api/portal/dashboard/').data['resumen_financiero']['mensualidades_vencidas'][0]
        self.assertEqual(vencida['fecha_vencimiento'], date.today().isoformat())
        self.assertEqual(vencida['dias_mora'], 0)

    def test_cuota_que_aun_no_vence_va_a_proximos_y_no_suma_deuda(self):
        """Mismo criterio que morosos y WhatsApp: la cuota del mes que todavía
        no llega a su vencimiento no es deuda vencida."""
        from datetime import timedelta
        self.mensualidad.fecha_vencimiento = date.today() + timedelta(days=1)
        self.mensualidad.save(update_fields=['fecha_vencimiento'])
        self.auth_portal()
        resumen = self.client.get('/api/portal/dashboard/').data['resumen_financiero']
        self.assertEqual(resumen['mensualidades_vencidas'], [])
        self.assertEqual([m['id'] for m in resumen['proximos_vencimientos']], [self.mensualidad.id])
        self.assertEqual(float(resumen['total_deuda_usd']), 0.0)

    def test_dias_mora_cuentan_desde_el_vencimiento_real(self):
        from datetime import timedelta
        self.mensualidad.fecha_vencimiento = date.today() - timedelta(days=3)
        self.mensualidad.save(update_fields=['fecha_vencimiento'])
        self.auth_portal()
        vencida = self.client.get('/api/portal/dashboard/').data['resumen_financiero']['mensualidades_vencidas'][0]
        self.assertEqual(vencida['dias_mora'], 3)

    def test_cargo_especial_suma_su_saldo_y_la_solvencia_aparece(self):
        """Proyecto de inversión por su saldo (no el bruto) y la solvencia
        pendiente, igual que el cobro por WhatsApp."""
        from cobranza.models import CuotaSolvencia, TipoCargoEspecial
        tipo = TipoCargoEspecial.objects.create(
            nombre='Proyecto familiar', monto_defecto_usd=Decimal('50.00'), bloquea_inscripcion=True,
        )
        CuotaProyectoInversion.objects.create(
            representante=self.rep, periodo_escolar='2026-2027', tipo_concepto=tipo,
            monto_usd=Decimal('50.00'), monto_pagado=Decimal('10.00'),
        )
        CuotaSolvencia.objects.create(
            alumno=self.alumno, periodo_escolar='2026-2027', concepto='Solvencia anual',
            monto_usd=Decimal('25.00'), monto_pagado=Decimal('5.00'),
        )
        self.auth_portal()
        resumen = self.client.get('/api/portal/dashboard/').data['resumen_financiero']
        otros = {o['tipo']: o for o in resumen['otros_conceptos_pendientes']}
        self.assertEqual(Decimal(otros['proyecto_inversion']['monto_usd']), Decimal('40.00'))
        self.assertEqual(otros['proyecto_inversion']['concepto'], 'Proyecto familiar 2026-2027')
        self.assertEqual(Decimal(otros['solvencia']['monto_usd']), Decimal('20.00'))
        self.assertEqual(otros['solvencia']['alumno_id'], self.alumno.id)
        # 35 de la mensualidad + 40 del cargo + 20 de la solvencia
        self.assertEqual(float(resumen['total_deuda_usd']), 95.0)

    def test_trae_la_tasa_bcv_vigente(self):
        TasaCambio.objects.create(valor_bs=Decimal('40.5000'))
        self.auth_portal()
        tasa = self.client.get('/api/portal/dashboard/').data['resumen_financiero']['tasa_bcv']
        self.assertEqual(Decimal(tasa['valor']), Decimal('40.5'))
        self.assertTrue(tasa['fecha'])

    def test_sin_tasa_registrada_tasa_bcv_es_none(self):
        TasaCambio.objects.all().delete()
        self.auth_portal()
        resumen = self.client.get('/api/portal/dashboard/').data['resumen_financiero']
        self.assertIsNone(resumen['tasa_bcv'])

    def test_token_admin_no_sirve_en_portal(self):
        """Un usuario administrativo (sin RepresentanteUser) no puede usar el portal."""
        admin = User.objects.create_user(username='admin1', password='clave123456')
        asignar_rol(admin, 'director')
        from rest_framework_simplejwt.tokens import RefreshToken
        token = str(RefreshToken.for_user(admin).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 401)

    def test_abono_parcial_resta_monto_pagado_de_monto_total_y_deuda_total(self):
        """Tras un abono parcial, el portal debe cobrar el saldo pendiente real
        (monto_usd - monto_pagado), nunca el monto bruto de la mensualidad."""
        self.mensualidad.monto_usd = Decimal('35.00')
        self.mensualidad.monto_pagado = Decimal('15.00')
        self.mensualidad.save()

        self.auth_portal()
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Cache-Control'], 'no-store')

        resumen = resp.data['resumen_financiero']
        vencida = resumen['mensualidades_vencidas'][0]
        self.assertEqual(Decimal(str(vencida['monto_pagado'])), Decimal('15.00'))
        self.assertEqual(Decimal(str(vencida['saldo'])), Decimal('20.00'))
        self.assertEqual(Decimal(vencida['monto_total']), Decimal('20.00'))
        self.assertEqual(Decimal(str(resumen['total_deuda_usd'])), Decimal('20.00'))
        self.assertEqual(Decimal(str(resumen['deuda_por_alumno'][0]['deuda_usd'])), Decimal('20.00'))

    def test_abono_parcial_con_recargo_suma_recargo_al_saldo(self):
        """Si hay abono parcial y recargo pendiente, monto_total = saldo + recargo."""
        self.mensualidad.monto_usd = Decimal('30.00')
        self.mensualidad.monto_pagado = Decimal('10.00')
        self.mensualidad.mes = 11
        self.mensualidad.anio = 2026
        self.mensualidad.fecha_vencimiento = date(2026, 11, 1)
        self.mensualidad.save()
        ReglaRecargoPago.objects.create(
            nombre='Recargo desde el 21', tipo='recargo',
            modo_calculo='monto_fijo_usd', valor=Decimal('5.00'),
            dia_aplicacion=21, vigente_desde=date(2026, 11, 21), activa=True,
        )
        self.auth_portal()
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 21)):
            resumen = self.client.get('/api/portal/dashboard/').data['resumen_financiero']

        vencida = resumen['mensualidades_vencidas'][0]
        self.assertEqual(Decimal(str(vencida['saldo'])), Decimal('20.00'))
        self.assertEqual(Decimal(vencida['monto_recargo']), Decimal('5.00'))
        self.assertEqual(Decimal(vencida['monto_total']), Decimal('25.00'))
        self.assertEqual(Decimal(str(resumen['total_deuda_usd'])), Decimal('25.00'))

    def test_abono_parcial_con_descuento_ya_aplicado_no_descuenta_dos_veces(self):
        """Si un abono previo ya creó LineaDescuentoPago, el descuento no se vuelve a restar."""
        from cobranza.models import LineaDescuentoPago
        self.mensualidad.monto_usd = Decimal('40.00')
        self.mensualidad.monto_pagado = Decimal('25.00')
        self.mensualidad.mes = 11
        self.mensualidad.anio = 2026
        self.mensualidad.fecha_vencimiento = date(2026, 11, 1)
        self.mensualidad.save()
        ReglaRecargoPago.objects.create(
            nombre='Pronto pago', tipo='descuento',
            modo_calculo='monto_fijo_usd', valor=Decimal('35.00'),
            dia_desde=1, dia_hasta=15, vigente_desde=date(2026, 11, 1), activa=True,
        )
        pago = Pago.objects.create(
            alumno=self.alumno, monto_usd=Decimal('20.00'), metodo_pago='efectivo',
            concepto='mensualidad', estatus='completado',
            tasa_aplicada=Decimal('40.00'), usuario_receptor=self.user,
        )
        LineaDescuentoPago.objects.create(
            pago=pago, mensualidad=self.mensualidad,
            nombre='Pronto pago', monto_descontado_usd=Decimal('5.00'),
        )
        self.auth_portal()
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 11, 5)):
            resumen = self.client.get('/api/portal/dashboard/').data['resumen_financiero']

        vencida = resumen['mensualidades_vencidas'][0]
        self.assertEqual(Decimal(vencida['monto_descuento']), Decimal('0.00'))
        self.assertEqual(Decimal(vencida['monto_total']), Decimal('15.00'))
        self.assertEqual(Decimal(str(resumen['total_deuda_usd'])), Decimal('15.00'))

    def test_ultimos_pagos_excluye_anulados_y_comprobantes_envia_no_store(self):
        Pago.objects.create(
            alumno=self.alumno, monto_usd=Decimal('35.00'), metodo_pago='efectivo',
            concepto='mensualidad', estatus='completado',
            tasa_aplicada=Decimal('40.00'), usuario_receptor=self.user,
        )
        Pago.objects.create(
            alumno=self.alumno, monto_usd=Decimal('35.00'), metodo_pago='efectivo',
            concepto='mensualidad', estatus='anulado',
            tasa_aplicada=Decimal('40.00'), usuario_receptor=self.user,
        )
        self.auth_portal()
        dash = self.client.get('/api/portal/dashboard/')
        self.assertEqual(len(dash.data['ultimos_pagos']), 1)
        self.assertEqual(dash.data['ultimos_pagos'][0]['estatus'], 'completado')

        comp = self.client.get('/api/portal/comprobante/')
        self.assertEqual(comp.status_code, 200)
        self.assertEqual(comp['Cache-Control'], 'no-store')


class PortalDashboardNPlusOneTest(PortalTestBase):
    """
    PortalDashboardView hacía 2 queries de Mensualidad por cada alumno del
    representante (N+1). Verifica que el nº de queries no escale con la
    cantidad de alumnos y que el resumen financiero siga siendo correcto.
    """

    def setUp(self):
        super().setUp()
        hoy = date.today()
        mes_pasado = hoy.month - 1 or 12
        anio_mes_pasado = hoy.year if hoy.month > 1 else hoy.year - 1

        # self.alumno (de PortalTestBase) ya tiene 1 mensualidad vencida (mes actual, $35).
        # Agregamos 2 alumnos más, cada uno con 1 vencida (mes anterior) y 3 futuras.
        self.alumno2 = crear_alumno(self.rep, 'E84000002', nombre='Ana', apellido='Gonzalez')
        self.alumno3 = crear_alumno(self.rep, 'E84000003', nombre='Luis', apellido='Gonzalez')

        for alumno in (self.alumno2, self.alumno3):
            crear_mensualidad(alumno, mes_pasado, anio_mes_pasado, monto='40.00')
            for i in range(1, 4):
                mes_futuro = hoy.month + i
                anio_futuro = hoy.year
                if mes_futuro > 12:
                    mes_futuro -= 12
                    anio_futuro += 1
                crear_mensualidad(alumno, mes_futuro, anio_futuro, monto='50.00')

    def test_totales_y_agrupacion_correctos_con_varios_alumnos(self):
        self.auth_portal()
        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        # 1 vencida propia ($35) + 1 vencida por cada alumno nuevo ($40 x2) = 115
        self.assertEqual(float(resp.data['resumen_financiero']['total_deuda_usd']), 115.0)
        self.assertEqual(len(resp.data['resumen_financiero']['mensualidades_vencidas']), 3)

        # Cada alumno nuevo tiene 3 futuras pero el endpoint limita a 2 por alumno
        futuras = resp.data['resumen_financiero']['proximos_vencimientos']
        self.assertEqual(len(futuras), 4)  # 2 (alumno2) + 2 (alumno3), self.alumno no tiene futuras
        futuras_alumno2 = [f for f in futuras if f['alumno_id'] == self.alumno2.id]
        self.assertEqual(len(futuras_alumno2), 2)

    def test_query_count_no_escala_con_cantidad_de_alumnos(self):
        """El nº de queries con 3 alumnos debe ser el mismo que con 1 solo."""
        self.auth_portal()
        with CaptureQueriesContext(connection) as ctx_varios:
            resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        # Quita los 2 alumnos extra y sus mensualidades para medir la línea base.
        self.alumno2.delete()
        self.alumno3.delete()
        with CaptureQueriesContext(connection) as ctx_uno:
            resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200)

        self.assertEqual(len(ctx_varios.captured_queries), len(ctx_uno.captured_queries))


class PortalIDORTests(PortalTestBase):
    """Un representante no debe acceder a datos de alumnos de otros representantes."""

    def setUp(self):
        super().setUp()
        self.rep2, self.user2, _ = crear_representante_con_portal(
            'V33333333', 'rep2@example.com', 'otra-clave-456'
        )
        self.alumno2 = crear_alumno(self.rep2, 'E84000002')
        hoy = date.today()
        self.mensualidad2 = crear_mensualidad(self.alumno2, hoy.month, hoy.year)

    def test_historial_de_alumno_ajeno_devuelve_404(self):
        self.auth_portal()
        resp = self.client.get(f'/api/portal/historial/?alumno_id={self.alumno2.id}')
        self.assertEqual(resp.status_code, 404)

    def test_no_puede_subir_comprobante_a_mensualidad_ajena(self):
        self.auth_portal()
        archivo = SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png')
        resp = self.client.post('/api/portal/comprobante/', {
            'mensualidad_id': self.mensualidad2.id,
            'archivo': archivo,
        }, format='multipart')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(ComprobantePago.objects.count(), 0)

    def test_representante_no_accede_a_endpoints_admin(self):
        self.auth_portal()
        resp = self.client.get('/api/portal/admin/comprobantes/')
        self.assertIn(resp.status_code, (401, 403))

    def test_token_portal_rechazado_en_panel_administrativo(self):
        """
        Escalación de privilegios: el perfil por defecto ('cajero') que el
        signal asigna a usuarios nuevos permitía a un representante consumir
        endpoints administrativos. AdminJWTAuthentication debe rechazarlo.
        """
        self.auth_portal()
        for url in (
            '/api/cobranza/stats/',
            '/api/cobranza/pagos/lista/',
            f'/api/cobranza/buscar/{self.rep2.cedula}/',
            '/api/cobranza/auditoria-diaria/',
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 401, f'{url} → {resp.status_code}')

    def test_usuario_portal_tiene_rol_representante(self):
        self.user.perfil.refresh_from_db()
        self.assertEqual(self.user.perfil.rol, 'representante')


class PortalComprobanteTests(PortalTestBase):
    def _subir(self, archivo, mensualidad_id=None, mensualidad_ids=None):
        # El representante solo envía archivo + mensualidad: la referencia la
        # llena el revisor al aprobar (ver tests_revision_comprobantes.py).
        with mock.patch('portal.tasks.notificar_comprobante_subido.delay'):
            data = {'archivo': archivo}
            if mensualidad_ids is not None:
                data['mensualidad_ids'] = mensualidad_ids
            else:
                data['mensualidad_id'] = mensualidad_id or self.mensualidad.id
            return self.client.post('/api/portal/comprobante/', data, format='multipart')

    def test_subida_png_valido(self):
        self.auth_portal()
        archivo = SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png')
        resp = self._subir(archivo)
        self.assertEqual(resp.status_code, 201, resp.content)
        comprobante = ComprobantePago.objects.get()
        self.assertEqual(comprobante.estatus, 'pendiente')
        self.assertEqual(comprobante.mensualidad_id, self.mensualidad.id)
        self.assertEqual(list(comprobante.mensualidades.values_list('id', flat=True)), [self.mensualidad.id])

    def test_un_comprobante_puede_incluir_varias_mensualidades_vencidas(self):
        self.auth_portal()
        alumno2 = crear_alumno(self.rep, 'E84000009', nombre='Ana')
        mensualidad2 = crear_mensualidad(
            alumno2, date.today().month, date.today().year,
            monto='40.00', fecha_vencimiento=date.today(),
        )
        resp = self._subir(
            SimpleUploadedFile('grupo.png', PNG_BYTES, content_type='image/png'),
            mensualidad_ids=[self.mensualidad.id, mensualidad2.id],
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        comprobante = ComprobantePago.objects.get()
        self.assertCountEqual(
            comprobante.mensualidades.values_list('id', flat=True),
            [self.mensualidad.id, mensualidad2.id],
        )
        self.assertEqual(resp.data['cantidad_mensualidades'], 2)
        self.assertCountEqual(resp.data['mensualidad_ids'], [self.mensualidad.id, mensualidad2.id])

    def test_rechaza_mensualidades_que_aun_no_vencen(self):
        self.auth_portal()
        futura = crear_mensualidad(
            self.alumno, (date.today().month % 12) + 1,
            date.today().year + (1 if date.today().month == 12 else 0),
            fecha_vencimiento=date.today() + timedelta(days=1),
        )
        resp = self._subir(
            SimpleUploadedFile('futura.png', PNG_BYTES, content_type='image/png'),
            mensualidad_ids=[futura.id],
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn('vencidas', resp.data['error'])
        self.assertFalse(ComprobantePago.objects.exists())

    def test_subida_sin_banco_receptor_es_valida(self):
        """El banco receptor es opcional en el portal — nunca bloquea el
        envío del comprobante, sin importar el método de pago."""
        self.auth_portal()
        archivo = SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png')
        resp = self._subir(archivo)
        self.assertEqual(resp.status_code, 201, resp.content)
        comprobante = ComprobantePago.objects.get()
        self.assertIsNone(comprobante.banco_receptor_id)

    def test_dos_comprobantes_con_la_misma_referencia_se_suben_y_se_ignora(self):
        """La referencia que mande un cliente viejo se ignora en la subida: el
        antifraude de referencia pasó a la aprobación (el revisor la escribe;
        ver tests_revision_comprobantes.AprobarConDatosTests)."""
        self.auth_portal()
        archivo1 = SimpleUploadedFile('pago1.png', PNG_BYTES, content_type='image/png')
        with mock.patch('portal.tasks.notificar_comprobante_subido.delay'):
            resp1 = self.client.post('/api/portal/comprobante/', {
                'mensualidad_id': self.mensualidad.id, 'archivo': archivo1,
                'referencia_bancaria': '123456',
            }, format='multipart')
        self.assertEqual(resp1.status_code, 201, resp1.content)

        otra_fecha = date.today() - timedelta(days=35)
        mes_siguiente = crear_mensualidad(
            self.alumno, otra_fecha.month, otra_fecha.year, fecha_vencimiento=otra_fecha,
        )
        # Bytes distintos para no caer en el antifraude de hash duplicado.
        archivo2 = SimpleUploadedFile('pago2.png', PNG_BYTES + b'\x00', content_type='image/png')
        with mock.patch('portal.tasks.notificar_comprobante_subido.delay'):
            resp2 = self.client.post('/api/portal/comprobante/', {
                'mensualidad_id': mes_siguiente.id, 'archivo': archivo2,
                'referencia_bancaria': '123456',
            }, format='multipart')
        self.assertEqual(resp2.status_code, 201, resp2.content)
        self.assertFalse(ComprobantePago.objects.exclude(referencia_bancaria=None).exists())

    def test_mismo_archivo_en_otra_mensualidad_se_rechaza(self):
        """El antifraude de archivo (hash) sigue en la subida."""
        self.auth_portal()
        self.assertEqual(
            self._subir(SimpleUploadedFile('a.png', PNG_BYTES, content_type='image/png')).status_code, 201)
        otra_fecha = date.today() - timedelta(days=35)
        mes_siguiente = crear_mensualidad(
            self.alumno, otra_fecha.month, otra_fecha.year, fecha_vencimiento=otra_fecha,
        )
        resp = self._subir(SimpleUploadedFile('b.png', PNG_BYTES, content_type='image/png'),
                           mensualidad_id=mes_siguiente.id)
        self.assertEqual(resp.status_code, 409, resp.content)
        self.assertEqual(ComprobantePago.objects.count(), 1)

    def test_rechaza_extension_invalida(self):
        self.auth_portal()
        archivo = SimpleUploadedFile('script.exe', b'MZ...', content_type='application/pdf')
        resp = self._subir(archivo)
        self.assertEqual(resp.status_code, 400)

    def test_rechaza_content_type_invalido(self):
        self.auth_portal()
        archivo = SimpleUploadedFile('pago.png', PNG_BYTES, content_type='text/html')
        resp = self._subir(archivo)
        self.assertEqual(resp.status_code, 400)

    def test_rechaza_magic_bytes_falsos(self):
        """Extensión y content-type de imagen pero contenido que no es imagen."""
        self.auth_portal()
        archivo = SimpleUploadedFile(
            'pago.png', b'<html>no soy un png</html>', content_type='image/png'
        )
        resp = self._subir(archivo)
        self.assertEqual(resp.status_code, 400)

    def test_rechaza_archivo_muy_grande(self):
        self.auth_portal()
        contenido = PNG_BYTES + b'\x00' * (10 * 1024 * 1024)  # > 10 MB
        archivo = SimpleUploadedFile('pago.png', contenido, content_type='image/png')
        resp = self._subir(archivo)
        self.assertEqual(resp.status_code, 400)

    def test_consulta_estado_comprobantes(self):
        self.auth_portal()
        ComprobantePago.objects.create(
            mensualidad=self.mensualidad,
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
        )
        resp = self.client.get('/api/portal/comprobante/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['estatus'], 'pendiente')
        # Datos legibles para que el portal muestre a qué mes y a qué hijo
        # corresponde cada comprobante sin otra consulta.
        self.assertEqual(resp.data[0]['anio'], self.mensualidad.anio)
        self.assertEqual(resp.data[0]['mes_nombre'], self.mensualidad.get_mes_display())
        self.assertEqual(resp.data[0]['alumno_id'], self.alumno.id)
        self.assertEqual(resp.data[0]['alumno_nombre'], 'Pedro Gonzalez')

    def test_comprobante_rechazado_expone_el_motivo_al_representante(self):
        self.auth_portal()
        ComprobantePago.objects.create(
            mensualidad=self.mensualidad,
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
            estatus='rechazado',
            observaciones='La referencia no coincide con el banco.',
        )
        dato = self.client.get('/api/portal/comprobante/').data[0]
        self.assertEqual(dato['estatus'], 'rechazado')
        self.assertEqual(dato['observaciones'], 'La referencia no coincide con el banco.')

    def test_rechaza_referencia_ya_usada_en_recarga_de_cantina(self):
        """
        Validación cruzada (cantina.md §5.9): una referencia ya usada para
        recargar la tarjeta de cantina de un alumno no puede reciclarse para
        "pagar" una mensualidad. Desde que el representante solo sube el
        archivo, el chequeo corre al procesar el comprobante en caja (el cajero
        escribe la referencia) y responde 400.
        """
        from cantina.models import RecargaTarjeta, TarjetaPrepago
        from cobranza.models import BancoInstitucional

        banco = BancoInstitucional.objects.create(nombre='Banesco', tipos=['transferencia'])
        tarjeta = TarjetaPrepago.objects.create(
            alumno=self.alumno, serial='L001-0001', codigo='CANT-TTTTTTTTTT',
            estado='activa', saldo=Decimal('0.00'), limite_credito=Decimal('5.00'),
        )
        # Misma clave compuesta (referencia, método, banco) para que el caso
        # cruzado se detecte.
        RecargaTarjeta.objects.create(
            tarjeta=tarjeta, metodo_pago='transferencia', monto_usd=Decimal('10.00'),
            tasa_aplicada=Decimal('40.0000'), monto_ves=Decimal('400.00'),
            referencia='REF-YA-USADA', estatus='pendiente', registrado_por_portal=True,
            banco_receptor=banco,
        )
        TasaCambio.objects.create(valor_bs=Decimal('40.0000'))
        comprobante = ComprobantePago.objects.create(
            mensualidad=self.mensualidad,
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
        )
        admin = User.objects.create_user(username='cobranza9', password='clave123456')
        asignar_rol(admin, 'cobranza')
        from rest_framework_simplejwt.tokens import RefreshToken
        self.client.credentials(
            HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(admin).access_token}')
        resp = self.client.post('/api/cobranza/registrar-pago/', {
            'alumnos': [{'alumno_id': self.alumno.id, 'mensualidad_ids': [self.mensualidad.id]}],
            'concepto': 'mensualidad',
            'pagos': [{'metodo_pago': 'transferencia', 'monto_ves': '1400.00',
                       'referencia': 'ref-ya-usada', 'banco_receptor_id': banco.id}],
            'comprobante_portal_id': comprobante.id,
        }, format='json')

        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn('cantina', str(resp.content))
        comprobante.refresh_from_db()
        self.assertEqual(comprobante.estatus, 'pendiente')
        self.assertEqual(Pago.objects.count(), 0)


class AdminComprobantesTests(PortalTestBase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user(
            username='cobranza1', password='clave123456', email='cobranza@example.com'
        )
        asignar_rol(self.admin, 'cobranza')
        from rest_framework_simplejwt.tokens import RefreshToken
        self.admin_token = str(RefreshToken.for_user(self.admin).access_token)
        self.comprobante = ComprobantePago.objects.create(
            mensualidad=self.mensualidad,
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
        )

    def _auth_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')

    def test_listar_pendientes(self):
        self._auth_admin()
        resp = self.client.get('/api/portal/admin/comprobantes/?estatus=pendiente')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)

    def test_aprobar_desde_el_panel_devuelve_400(self):
        """El panel ya no aprueba: se aprueba registrando el pago en caja."""
        self._auth_admin()
        resp = self.client.patch(
            f'/api/portal/admin/comprobantes/{self.comprobante.id}/',
            {'estatus': 'aprobado'}, format='json',
        )
        self.assertEqual(resp.status_code, 400)
        self.mensualidad.refresh_from_db()
        self.assertFalse(self.mensualidad.pagado)
        self.assertEqual(Pago.objects.count(), 0)

    def test_procesar_en_caja_en_efectivo_sin_banco(self):
        """Regresión de la unicidad compuesta con banco_receptor=None: un
        comprobante sin banco ni método procesado en caja en efectivo."""
        self.assertIsNone(self.comprobante.banco_receptor_id)
        TasaCambio.objects.create(valor_bs=Decimal('40.0000'))
        self._auth_admin()
        with mock.patch('notificaciones.tasks.task_notificar_comprobante_resuelto.delay'), \
                mock.patch('notificaciones.tasks.task_notificar_pago_exitoso.delay'):
            resp = self.client.post('/api/cobranza/registrar-pago/', {
                'alumnos': [{'alumno_id': self.alumno.id, 'mensualidad_ids': [self.mensualidad.id]}],
                'concepto': 'mensualidad',
                'pagos': [{'metodo_pago': 'efectivo', 'monto_usd': '35.00'}],
                'comprobante_portal_id': self.comprobante.id,
            }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.mensualidad.refresh_from_db()
        self.assertTrue(self.mensualidad.pagado)
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.estatus, 'aprobado')
        self.assertIsNone(self.comprobante.banco_receptor_id)

    def test_caja_exige_todas_las_mensualidades_del_comprobante(self):
        otra_fecha = date.today() - timedelta(days=35)
        mensualidad2 = crear_mensualidad(
            self.alumno, otra_fecha.month, otra_fecha.year,
            monto='40.00', fecha_vencimiento=otra_fecha,
        )
        self.comprobante.mensualidades.set([self.mensualidad, mensualidad2])
        TasaCambio.objects.create(valor_bs=Decimal('40.0000'))
        self._auth_admin()
        resp = self.client.post('/api/cobranza/registrar-pago/', {
            'alumnos': [{'alumno_id': self.alumno.id, 'mensualidad_ids': [self.mensualidad.id]}],
            'concepto': 'mensualidad',
            'pagos': [{'metodo_pago': 'efectivo', 'monto_usd': '35.00'}],
            'comprobante_portal_id': self.comprobante.id,
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(resp.data['mensualidad_ids_faltantes'], [mensualidad2.id])
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.estatus, 'pendiente')

    def test_rechazar_no_marca_pagada(self):
        self._auth_admin()
        with mock.patch('notificaciones.tasks.task_notificar_comprobante_resuelto.delay'):
            resp = self.client.patch(
                f'/api/portal/admin/comprobantes/{self.comprobante.id}/',
                {'estatus': 'rechazado', 'observaciones': 'Ilegible'},
            )
        self.assertEqual(resp.status_code, 200)
        self.mensualidad.refresh_from_db()
        self.assertFalse(self.mensualidad.pagado)
        self.comprobante.refresh_from_db()
        self.assertEqual(self.comprobante.estatus, 'rechazado')


@override_settings(PORTAL_EMAIL_DIRECTOR='director@example.com')
class RecordatoriosCobranzaTests(PortalTestBase):
    """Flujo de recordatorios automáticos día 0/5/10/15."""

    def test_dia_0_envia_email_al_representante(self):
        from notificaciones.tasks import task_notificar_mora_programada
        task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_0'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.rep.correo, mail.outbox[0].to)

    def test_dia_0_omite_si_ya_pagada(self):
        from notificaciones.tasks import task_notificar_mora_programada
        self.mensualidad.pagado = True
        self.mensualidad.save()
        task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_0'])
        self.assertEqual(len(mail.outbox), 0)

    def test_dia_15_alerta_al_director(self):
        # notificar_mora (notificaciones/services.py) envía la alerta de día 15
        # solo al director — el aviso al representante ocurre en los días 5/10.
        from notificaciones.tasks import task_notificar_mora_programada
        task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_15'])
        destinatarios = [d for m in mail.outbox for d in m.to]
        self.assertIn('director@example.com', destinatarios)

    @override_settings(DIRECTOR_WHATSAPP='')
    def test_dia_15_sin_whatsapp_del_director_no_avisa_al_representante(self):
        # La alerta interna (con datos de cobranza) nunca debe caer en el
        # teléfono del representante por falta del número del director.
        from notificaciones.tasks import task_notificar_mora_programada
        with mock.patch('notificaciones.services.enviar_whatsapp') as wa:
            task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_15'])
        wa.assert_not_called()

    @override_settings(DIRECTOR_WHATSAPP='04120000000')
    def test_dia_15_whatsapp_va_al_director(self):
        from notificaciones.tasks import task_notificar_mora_programada
        with mock.patch('notificaciones.services.enviar_whatsapp') as wa:
            task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_15'])
        wa.assert_called_once()
        self.assertEqual(wa.call_args.args[0], '04120000000')

    def test_recordatorio_omitido_con_comprobante_pendiente(self):
        from notificaciones.tasks import task_notificar_mora_programada
        ComprobantePago.objects.create(
            mensualidad=self.mensualidad,
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
        )
        task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_5'])
        self.assertEqual(len(mail.outbox), 0)

    def test_recordatorio_sale_si_el_comprobante_fue_rechazado(self):
        from notificaciones.tasks import task_notificar_mora_programada
        ComprobantePago.objects.create(
            mensualidad=self.mensualidad, estatus='rechazado',
            archivo=SimpleUploadedFile('pago.png', PNG_BYTES, content_type='image/png'),
        )
        task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_5'])
        self.assertEqual(len(mail.outbox), 1)

    def test_dia_0_registra_en_notificacion_log(self):
        from notificaciones.tasks import task_notificar_mora_programada
        from notificaciones.models import NotificacionLog
        task_notificar_mora_programada.apply(args=[self.mensualidad.id, 'mora_dia_0'])
        self.assertTrue(
            NotificacionLog.objects.filter(tipo='mora_dia_0', destinatario=self.rep.correo).exists()
        )

    def test_beat_dispara_recordatorio_segun_dias_vencidos(self):
        """La task periódica dispara la notificación que corresponde (día 5)."""
        from notificaciones.tasks import revisar_y_programar_notificaciones_pendientes

        vencimiento = date.today() - timedelta(days=5)
        self.alumno.dia_limite_pago = vencimiento.day
        self.alumno.save(update_fields=['dia_limite_pago'])
        Mensualidad.objects.filter(id=self.mensualidad.id).update(
            mes=vencimiento.month, anio=vencimiento.year
        )

        with mock.patch('notificaciones.tasks.task_notificar_mora_programada.delay') as m:
            revisar_y_programar_notificaciones_pendientes()

        m.assert_called_once_with(self.mensualidad.id, 'mora_dia_5')


class ConfiguracionColegioPublicaCacheTest(TestCase):
    """
    ConfiguracionColegioPublicaView es pública y se pega en cada carga del
    portal. Verifica que la segunda llamada no golpee la BD, y que guardar
    ConfiguracionSistema desde el admin invalide el cache (secretaria/signals.py).
    """

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_segunda_llamada_no_toca_la_bd(self):
        from secretaria.models import ConfiguracionSistema
        ConfiguracionSistema.objects.create(
            nombre_colegio='Colegio Test', color_primario='#111111',
            fecha_inicio_inscripciones=date.today(), fecha_fin_inscripciones=date.today(),
            fecha_inicio_ano_escolar=date.today(), fecha_fin_ano_escolar=date.today(),
        )
        resp1 = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp1.data['nombre_colegio'], 'Colegio Test')

        with CaptureQueriesContext(connection) as ctx:
            resp2 = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp2.data, resp1.data)
        self.assertEqual(len(ctx.captured_queries), 0)

    def test_guardar_configuracion_invalida_el_cache(self):
        from secretaria.models import ConfiguracionSistema
        config = ConfiguracionSistema.objects.create(
            nombre_colegio='Nombre Viejo', color_primario='#111111',
            fecha_inicio_inscripciones=date.today(), fecha_fin_inscripciones=date.today(),
            fecha_inicio_ano_escolar=date.today(), fecha_fin_ano_escolar=date.today(),
        )
        resp1 = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp1.data['nombre_colegio'], 'Nombre Viejo')

        config.nombre_colegio = 'Nombre Nuevo'
        config.save(update_fields=['nombre_colegio'])

        resp2 = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp2.data['nombre_colegio'], 'Nombre Nuevo')

    def test_payload_incluye_titulo_descripcion_y_favicon(self):
        from secretaria.models import ConfiguracionSistema
        ConfiguracionSistema.objects.create(
            nombre_colegio='Colegio Test', color_primario='#111111',
            titulo_web='Mi Colegio Web', descripcion_web='Descripción de prueba',
            favicon_url='https://ejemplo.com/favicon.png',
            fecha_inicio_inscripciones=date.today(), fecha_fin_inscripciones=date.today(),
            fecha_inicio_ano_escolar=date.today(), fecha_fin_ano_escolar=date.today(),
        )
        resp = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp.data['titulo_web'], 'Mi Colegio Web')
        self.assertEqual(resp.data['descripcion_web'], 'Descripción de prueba')
        self.assertEqual(resp.data['favicon_url'], 'https://ejemplo.com/favicon.png')

    def test_guardar_titulo_o_favicon_invalida_el_cache(self):
        from secretaria.models import ConfiguracionSistema
        config = ConfiguracionSistema.objects.create(
            nombre_colegio='Colegio Test', color_primario='#111111',
            titulo_web='Título Viejo',
            fecha_inicio_inscripciones=date.today(), fecha_fin_inscripciones=date.today(),
            fecha_inicio_ano_escolar=date.today(), fecha_fin_ano_escolar=date.today(),
        )
        resp1 = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp1.data['titulo_web'], 'Título Viejo')

        config.titulo_web = 'Título Nuevo'
        config.favicon_url = 'https://ejemplo.com/nuevo-favicon.png'
        config.save(update_fields=['titulo_web', 'favicon_url'])

        resp2 = self.client.get('/api/portal/config-colegio/')
        self.assertEqual(resp2.data['titulo_web'], 'Título Nuevo')
        self.assertEqual(resp2.data['favicon_url'], 'https://ejemplo.com/nuevo-favicon.png')


class PortalReciboPagoTests(PortalTestBase):
    """GET /api/portal/recibo/<id>/ — recibo de cobranza en PDF (motor único)."""

    def setUp(self):
        super().setUp()
        self.rep2, self.user2, _ = crear_representante_con_portal(
            'V33333333', 'rep2@example.com', 'otra-clave-456'
        )
        self.alumno2 = crear_alumno(self.rep2, 'E84000002')
        self.cajero = User.objects.create_user(username='cajero1', password='x')

    def _pago(self, alumno, estatus='completado', **kw):
        return Pago.objects.create(
            alumno=alumno, metodo_pago='efectivo', concepto='mensualidad',
            monto_usd=Decimal('50.00'), tasa_aplicada=Decimal('40.00'),
            usuario_receptor=self.cajero, estatus=estatus, **kw,
        )

    def _url(self, pago_id):
        return f'/api/portal/recibo/{pago_id}/'

    def _texto_pdf(self, resp):
        import io
        import pdfplumber
        with pdfplumber.open(io.BytesIO(b''.join(resp.streaming_content))) as pdf:
            return ' '.join(page.extract_text() or '' for page in pdf.pages)

    def _config(self, **kw):
        from secretaria.models import ConfiguracionSistema
        return ConfiguracionSistema.objects.create(
            fecha_inicio_inscripciones=date.today(), fecha_fin_inscripciones=date.today(),
            fecha_inicio_ano_escolar=date.today(), fecha_fin_ano_escolar=date.today(), **kw
        )

    def test_exito_devuelve_el_pdf_con_datos_del_colegio(self):
        self._config(nombre_colegio='Colegio Demo', rif='J-1')
        pago = self._pago(self.alumno)
        self.auth_portal()
        resp = self.client.get(self._url(pago.id))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertIn(f'Recibo_{pago.factura_id}.pdf', resp['Content-Disposition'])
        texto = self._texto_pdf(resp)
        self.assertIn('RECIBO DE PAGO - COBRANZA ESCOLAR', texto)
        self.assertIn('Colegio Demo', texto)
        self.assertIn(pago.factura_id, texto)

    def test_operacion_multipago_usa_el_numero_de_recibo_del_primer_pago(self):
        """Cualquier fila de la operación descarga el recibo con el N° que
        imprimió el panel al cobrar (factura_id del primer pago)."""
        primero = self._pago(self.alumno)
        segundo = self._pago(self.alumno, operacion_uuid=primero.operacion_uuid)
        self.assertNotEqual(primero.factura_id, segundo.factura_id)
        self.auth_portal()
        for pago_id in (primero.id, segundo.id):
            resp = self.client.get(self._url(pago_id))
            self.assertEqual(resp.status_code, 200)
            self.assertIn(f'Recibo_{primero.factura_id}.pdf', resp['Content-Disposition'])
            texto = self._texto_pdf(resp)
            self.assertIn(primero.factura_id, texto)
            self.assertNotIn(segundo.factura_id, texto)

    def test_sin_autenticacion_devuelve_401(self):
        pago = self._pago(self.alumno)
        self.assertEqual(self.client.get(self._url(pago.id)).status_code, 401)

    def test_token_del_panel_admin_devuelve_401(self):
        from rest_framework_simplejwt.tokens import AccessToken
        admin = User.objects.create_user(username='admin1', password='x')
        asignar_rol(admin, 'administrador')
        pago = self._pago(self.alumno)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(admin)}')
        self.assertEqual(self.client.get(self._url(pago.id)).status_code, 401)

    def test_pago_ajeno_devuelve_404(self):
        pago = self._pago(self.alumno2)
        self.auth_portal()
        self.assertEqual(self.client.get(self._url(pago.id)).status_code, 404)

    def test_pago_no_confirmado_devuelve_404(self):
        pago = self._pago(self.alumno, estatus='en_revision')
        self.auth_portal()
        self.assertEqual(self.client.get(self._url(pago.id)).status_code, 404)

    def test_id_inexistente_devuelve_404(self):
        self.auth_portal()
        self.assertEqual(self.client.get(self._url(999999)).status_code, 404)

    def test_404_no_distingue_entre_ajeno_no_confirmado_e_inexistente(self):
        ajeno = self._pago(self.alumno2)
        pendiente = self._pago(self.alumno, estatus='en_revision')
        self.auth_portal()
        cuerpos = {
            str(self.client.get(self._url(i)).content)
            for i in (ajeno.id, pendiente.id, 999999)
        }
        self.assertEqual(len(cuerpos), 1)

    def test_colegio_sin_configuracion_usa_el_membrete_por_defecto(self):
        pago = self._pago(self.alumno)  # sin ConfiguracionSistema ni recortes
        self.auth_portal()
        resp = self.client.get(self._url(pago.id))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('República Bolivariana de Venezuela', self._texto_pdf(resp))




class PortalAppInstalableTest(TestCase):
    """Manifest e íconos del portal instalable con la identidad del colegio
    (portal/app_instalable.py)."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _config(self, **extra):
        from secretaria.models import ConfiguracionSistema
        return ConfiguracionSistema.objects.create(
            fecha_inicio_inscripciones=date.today(), fecha_fin_inscripciones=date.today(),
            fecha_inicio_ano_escolar=date.today(), fecha_fin_ano_escolar=date.today(),
            **extra,
        )

    def _logo_png(self, ancho=300, alto=100):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGBA', (ancho, alto), (200, 0, 0, 255)).save(buf, format='PNG')
        return SimpleUploadedFile('logo.png', buf.getvalue(), content_type='image/png')

    def test_nombre_corto_usa_iniciales_si_es_largo(self):
        from .app_instalable import nombre_corto
        self.assertEqual(nombre_corto('Colegio La Hora de María Auxiliadora'), 'CLHMA')
        self.assertEqual(nombre_corto('San José'), 'San José')

    def test_manifest_sin_logo_usa_nombre_y_color_del_colegio_con_iconos_genericos(self):
        self._config(nombre_colegio='Colegio La Hora de María Auxiliadora', color_primario='#123456')
        resp = self.client.get('/api/portal/manifest.webmanifest')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/manifest+json')
        data = resp.json()
        self.assertEqual(data['name'], 'Colegio La Hora de María Auxiliadora')
        self.assertEqual(data['short_name'], 'CLHMA')
        self.assertEqual(data['theme_color'], '#123456')
        self.assertEqual(data['start_url'], '/portal')
        self.assertEqual(data['icons'][0]['src'], '/icons/icon-192.png')
        self.assertEqual(self.client.get('/api/portal/icono-app/192.png').status_code, 404)

    def test_con_logo_genera_iconos_cuadrados_del_colegio(self):
        import io
        import tempfile
        from PIL import Image
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            self._config(nombre_colegio='San José', logo_colegio=self._logo_png())
            data = self.client.get('/api/portal/manifest.webmanifest').json()
            self.assertTrue(data['icons'][0]['src'].startswith('icono-app/192.png?v='))

            resp = self.client.get('/api/portal/icono-app/512.png')
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp['Content-Type'], 'image/png')
            self.assertEqual(Image.open(io.BytesIO(resp.content)).size, (512, 512))

            branding = self.client.get('/api/portal/config-colegio/').data
            self.assertEqual(branding['nombre_app'], 'San José')
            self.assertTrue(branding['icono_app_url'].startswith('/api/portal/icono-app/180.png?v='))

    def test_tamano_no_permitido_da_404(self):
        self._config(nombre_colegio='X')
        self.assertEqual(self.client.get('/api/portal/icono-app/64.png').status_code, 404)


class PortalSinIncidentesDisciplinariosTests(PortalTestBase):
    """
    Regla de negocio: el representante NO ve los incidentes disciplinarios
    de sus hijos. El registro es de uso interno (docentes y dirección). Estos
    tests fijan las dos vías por las que podría filtrarse: el endpoint
    administrativo con el token del portal y los datos que devuelven las
    vistas del propio portal.
    """

    def setUp(self):
        super().setUp()
        from academico.models import IncidenteDisciplinario
        docente = User.objects.create_user(username='docente-inc', password='clave123456')
        asignar_rol(docente, 'docente')
        self.incidente = IncidenteDisciplinario.objects.create(
            alumno=self.alumno, descripcion='Texto interno del incidente',
            severidad='G', registrado_por=docente,
        )

    def test_token_del_portal_no_abre_la_lista_de_incidentes(self):
        self.auth_portal()
        resp = self.client.get('/api/academico/incidentes/')
        self.assertIn(resp.status_code, (401, 403))

    def test_token_del_portal_no_abre_el_detalle_de_un_incidente(self):
        self.auth_portal()
        resp = self.client.get(f'/api/academico/incidentes/{self.incidente.id}/')
        self.assertIn(resp.status_code, (401, 403))

    def test_ninguna_vista_del_portal_devuelve_el_incidente(self):
        self.auth_portal()
        rutas = [
            '/api/portal/dashboard/',
            f'/api/portal/historial/?alumno_id={self.alumno.id}',
            f'/api/portal/academico/rendimiento/alumno/{self.alumno.id}/',
            f'/api/portal/academico/planes-evaluacion/alumno/{self.alumno.id}/',
            '/api/portal/comunicacion/circulares/',
            f'/api/portal/comunicacion/mensajes/?alumno_id={self.alumno.id}',
        ]
        for ruta in rutas:
            with self.subTest(ruta=ruta):
                resp = self.client.get(ruta)
                self.assertEqual(resp.status_code, 200, resp.content)
                cuerpo = resp.content.decode('utf-8').lower()
                self.assertNotIn('texto interno del incidente', cuerpo)
                self.assertNotIn('incidente', cuerpo)


class ActivarPortalRepresentantePermisosTests(TestCase):
    """Control de roles para activar/desactivar acceso al portal de representantes
    y verificación de que la activación masiva fue retirada."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.rep = Representante.objects.create(
            cedula='V22222222',
            nombre='Carlos',
            apellido='Perez',
            telefono='04141112233',
            correo='carlos@example.com',
            direccion='Calle 1',
        )

    def _auth_como(self, rol):
        user = User.objects.create_user(username=f'user_{rol}', password='clave-segura-123')
        asignar_rol(user, rol)
        self.client.force_authenticate(user=user)
        return user

    def test_roles_permitidos_pueden_activar_y_desactivar(self):
        for idx, rol in enumerate(('director', 'sistemas', 'administrador', 'cobranza'), start=1):
            with self.subTest(rol=rol):
                rep = Representante.objects.create(
                    cedula=f'V3000000{idx}',
                    nombre='Rep',
                    apellido=rol,
                    telefono='04140000000',
                    correo=f'rep_{rol}@example.com',
                    direccion='Av. 1',
                )
                self._auth_como(rol)

                resp_activar = self.client.post(
                    '/api/portal/activar-representante/',
                    {'representante_id': rep.id},
                    format='json',
                )
                self.assertEqual(resp_activar.status_code, 201, resp_activar.content)
                self.assertTrue(RepresentanteUser.objects.get(representante=rep).esta_activo)

                resp_desactivar = self.client.delete(
                    f'/api/portal/activar-representante/{rep.id}/',
                )
                self.assertEqual(resp_desactivar.status_code, 200, resp_desactivar.content)
                self.assertFalse(RepresentanteUser.objects.get(representante=rep).esta_activo)

    def test_roles_no_permitidos_reciben_403(self):
        for rol in ('secretaria', 'cajero', 'docente', 'coordinador', 'directivo_red'):
            with self.subTest(rol=rol):
                self._auth_como(rol)

                resp_activar = self.client.post(
                    '/api/portal/activar-representante/',
                    {'representante_id': self.rep.id},
                    format='json',
                )
                self.assertEqual(resp_activar.status_code, 403, resp_activar.content)

                resp_desactivar = self.client.delete(
                    f'/api/portal/activar-representante/{self.rep.id}/',
                )
                self.assertEqual(resp_desactivar.status_code, 403, resp_desactivar.content)

    def test_endpoint_activar_portal_masivo_eliminado(self):
        self._auth_como('director')
        resp = self.client.post('/api/authentication/activar-portal-masivo/')
        self.assertEqual(resp.status_code, 404)


class PagosConMoraPortalTests(TestCase):
    """Verifica que pagos con recargo por mora (simples, mixtos, con vuelto
    y abonos parciales) muestren el monto REAL pagado (ej. 35 y no 30) en
    historial, dashboard, avisos de comprobante y notificación de pago."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.rep = Representante.objects.create(
            cedula='V88881111',
            nombre='Ana',
            apellido='Gomez',
            telefono='04141234567',
            correo='ana@example.com',
            direccion='Av. Principal',
        )
        self.user = User.objects.create_user(username='portal_ana', password='clave-segura-123')
        self.cajero = User.objects.create_user(username='cajero_mora_test', password='clave-segura-123')
        self.rep_user = RepresentanteUser.objects.create(
            user=self.user, representante=self.rep, esta_activo=True,
        )
        self.alumno = Alumno.objects.create(
            representante=self.rep,
            nombre='Luis',
            apellido='Gomez',
            cedula_escolar='E88881111',
            fecha_nacimiento='2014-05-10',
            grado_seccion='5to Grado A',
            activo=True,
        )
        self.client.force_authenticate(user=self.user)

    def test_pago_con_mora_muestra_35_en_historial_dashboard_aviso_y_notificacion(self):
        from decimal import Decimal
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from cobranza.deudas import registrar_aplicacion
        from cobranza.models import LineaRecargoPago, Mensualidad, Pago
        from notificaciones.plantillas_aviso import valores_comprobante
        from notificaciones.services import notificar_pago_exitoso

        mensualidad = Mensualidad.objects.create(
            alumno=self.alumno, mes=3, anio=2026,
            monto_usd=Decimal('30.00'), monto_pagado=Decimal('30.00'), pagado=True,
        )
        pago = Pago.objects.create(
            alumno=self.alumno,
            usuario_receptor=self.cajero,
            metodo_pago='pago_movil',
            concepto='mensualidad',
            monto_usd=Decimal('35.00'),
            tasa_aplicada=Decimal('40.00'),
            monto_ves=Decimal('1400.00'),
            estatus='completado',
            referencia='REF123456',
        )
        pago.mensualidades_pagadas.add(mensualidad)
        registrar_aplicacion(pago, mensualidad, Decimal('30.00'))
        LineaRecargoPago.objects.create(
            pago=pago, mensualidad=mensualidad,
            nombre='Mora', monto_usd=Decimal('5.00'),
        )
        comprobante = ComprobantePago.objects.create(
            mensualidad=mensualidad,
            archivo=SimpleUploadedFile('comp.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
            estatus='aprobado',
            pago=pago,
            referencia_bancaria='REF123456',
        )

        # 1. Historial del portal
        resp_hist = self.client.get(f'/api/portal/historial/?alumno_id={self.alumno.id}')
        self.assertEqual(resp_hist.status_code, 200, resp_hist.content)
        self.assertEqual(len(resp_hist.data['results']), 1)
        item = resp_hist.data['results'][0]
        self.assertEqual(item['monto_usd'], '35.00')
        self.assertEqual(item['monto_recargo_usd'], '5.00')
        self.assertEqual(item['monto_capital_usd'], '30.00')
        self.assertTrue(item['tiene_recargo'])

        # 2. Dashboard (ultimos_pagos)
        resp_dash = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp_dash.status_code, 200, resp_dash.content)
        self.assertEqual(resp_dash.data['ultimos_pagos'][0]['monto_usd'], '35.00')
        self.assertEqual(resp_dash.data['ultimos_pagos'][0]['monto_recargo_usd'], '5.00')

        # 3. Aviso / correo de comprobante aprobado (antes decía REF. 30,00)
        tokens = valores_comprobante(comprobante)
        self.assertEqual(tokens['{{monto}}'], 'REF. 35,00')

        # 4. Comprobantes del portal
        resp_comp = self.client.get('/api/portal/comprobante/')
        self.assertEqual(resp_comp.status_code, 200, resp_comp.content)
        self.assertEqual(resp_comp.data[0]['monto_pagado_usd'], '35.00')

        # 5. Notificación de pago exitoso (antes usaba mensualidad.monto_usd = 30)
        with patch('notificaciones.services.enviar_email') as mock_email, \
                patch('notificaciones.services.enviar_whatsapp'), \
                patch('notificaciones.services.enviar_whatsapp_documento', return_value=False), \
                patch('notificaciones.services._push_representante') as mock_push:
            notificar_pago_exitoso(mensualidad, pago)
        self.assertIn('REF. 35,00', mock_email.call_args.args[2])
        self.assertIn('REF. 35,00', mock_push.call_args.args[3])

    def test_pago_mixto_con_mora_se_consolida_como_una_sola_operacion_de_35(self):
        import uuid
        from decimal import Decimal
        from cobranza.deudas import registrar_aplicacion
        from cobranza.models import LineaRecargoPago, Mensualidad, Pago

        mensualidad = Mensualidad.objects.create(
            alumno=self.alumno, mes=4, anio=2026,
            monto_usd=Decimal('30.00'), monto_pagado=Decimal('30.00'), pagado=True,
        )
        op_uuid = uuid.uuid4()
        p1 = Pago.objects.create(
            alumno=self.alumno, usuario_receptor=self.cajero, operacion_uuid=op_uuid,
            metodo_pago='pago_movil', concepto='mensualidad',
            monto_usd=Decimal('30.00'), tasa_aplicada=Decimal('40.00'),
            monto_ves=Decimal('1200.00'), estatus='completado',
        )
        p2 = Pago.objects.create(
            alumno=self.alumno, usuario_receptor=self.cajero, operacion_uuid=op_uuid,
            metodo_pago='efectivo', concepto='mensualidad',
            monto_usd=Decimal('5.00'), tasa_aplicada=Decimal('40.00'),
            monto_ves=Decimal('200.00'), estatus='completado',
        )
        p1.mensualidades_pagadas.add(mensualidad)
        p2.mensualidades_pagadas.add(mensualidad)
        registrar_aplicacion(p1, mensualidad, Decimal('30.00'))
        LineaRecargoPago.objects.create(
            pago=p1, mensualidad=mensualidad, nombre='Mora', monto_usd=Decimal('5.00'),
        )

        resp_hist = self.client.get(f'/api/portal/historial/?alumno_id={self.alumno.id}')
        self.assertEqual(resp_hist.status_code, 200, resp_hist.content)
        self.assertEqual(resp_hist.data['total'], 1)
        item = resp_hist.data['results'][0]
        self.assertEqual(item['monto_usd'], '35.00')
        self.assertEqual(item['monto_recargo_usd'], '5.00')
        self.assertEqual(item['metodos_pago'], ['pago_movil', 'efectivo'])

    def test_abono_parcial_con_mora_expone_monto_total_pagado_en_dashboard(self):
        from decimal import Decimal
        from cobranza.models import LineaRecargoPago, Mensualidad, Pago

        # Cuota 30 + mora 5; representante abonó 20 (5 mora + 15 capital)
        mensualidad = Mensualidad.objects.create(
            alumno=self.alumno, mes=2, anio=2026,
            monto_usd=Decimal('30.00'), monto_pagado=Decimal('15.00'), pagado=False,
        )
        pago = Pago.objects.create(
            alumno=self.alumno, usuario_receptor=self.cajero,
            metodo_pago='efectivo', concepto='mensualidad',
            monto_usd=Decimal('20.00'), tasa_aplicada=Decimal('40.00'),
            monto_ves=Decimal('800.00'), estatus='completado',
        )
        LineaRecargoPago.objects.create(
            pago=pago, mensualidad=mensualidad, nombre='Mora', monto_usd=Decimal('5.00'),
        )

        resp = self.client.get('/api/portal/dashboard/')
        self.assertEqual(resp.status_code, 200, resp.content)
        vencidas = resp.data['resumen_financiero']['mensualidades_vencidas']
        self.assertEqual(len(vencidas), 1)
        self.assertEqual(vencidas[0]['monto_pagado'], '15.00')
        self.assertEqual(vencidas[0]['monto_recargo_pagado'], '5.00')
        self.assertEqual(vencidas[0]['monto_total_pagado'], '20.00')

    def test_pago_con_mora_y_vuelto_muestra_neto_real_35(self):
        from decimal import Decimal
        from cobranza.deudas import registrar_aplicacion
        from cobranza.models import LineaRecargoPago, Mensualidad, Pago

        mensualidad = Mensualidad.objects.create(
            alumno=self.alumno, mes=5, anio=2026,
            monto_usd=Decimal('30.00'), monto_pagado=Decimal('30.00'), pagado=True,
        )
        # Pagó con billete de 40 USD y recibió 5 USD de vuelto → neto pagado = 35 USD
        pago = Pago.objects.create(
            alumno=self.alumno, usuario_receptor=self.cajero,
            metodo_pago='efectivo', concepto='mensualidad',
            monto_usd=Decimal('40.00'), vuelto_usd=Decimal('5.00'),
            tasa_aplicada=Decimal('40.00'), monto_ves=Decimal('1600.00'),
            estatus='completado',
        )
        pago.mensualidades_pagadas.add(mensualidad)
        registrar_aplicacion(pago, mensualidad, Decimal('30.00'))
        LineaRecargoPago.objects.create(
            pago=pago, mensualidad=mensualidad, nombre='Mora', monto_usd=Decimal('5.00'),
        )

        resp_hist = self.client.get(f'/api/portal/historial/?alumno_id={self.alumno.id}')
        self.assertEqual(resp_hist.status_code, 200, resp_hist.content)
        self.assertEqual(resp_hist.data['results'][0]['monto_usd'], '35.00')
        self.assertEqual(resp_hist.data['results'][0]['monto_recargo_usd'], '5.00')
