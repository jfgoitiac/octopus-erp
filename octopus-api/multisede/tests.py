from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from cobranza.models import Pago
from secretaria.models import Alumno, Representante

from .models import Sede

User = get_user_model()


class DashboardSedeNPlusOneTest(TestCase):
    """
    DashboardSedeView.ultimos_pagos accedía a `p.alumno.nombre` sin
    select_related('alumno') en el queryset base (_get_pagos_de_sede),
    disparando una query extra por cada uno de los 5 últimos pagos.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='directivo1', password='clave123456')
        self.user.perfil.rol = 'directivo_red'
        self.user.perfil.save(update_fields=['rol'])
        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')

        self.sede = Sede.objects.create(nombre='Sede Central')
        self.sede2 = Sede.objects.create(nombre='Sede Norte')  # fuerza total_sedes > 1

        self.representante = Representante.objects.create(
            cedula='V99999999', nombre='Carla', apellido='Diaz', correo='carla@example.com',
        )

        for i in range(5):
            alumno = Alumno.objects.create(
                nombre=f'Alumno{i}', apellido='Diaz', cedula_escolar=f'E9900000{i}',
                fecha_nacimiento=date(2015, 3, 10), representante=self.representante,
                sede=self.sede,
            )
            Pago.objects.create(
                alumno=alumno, usuario_receptor=self.user, metodo_pago='efectivo',
                monto_usd=Decimal('10.00'), tasa_aplicada=Decimal('40.00'),
                estatus='completado', sede=self.sede,
            )

    def test_ultimos_pagos_incluye_nombre_del_alumno(self):
        resp = self.client.get(f'/api/multisede/dashboard/{self.sede.id}/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data['ultimos_pagos']), 5)
        for pago in resp.data['ultimos_pagos']:
            self.assertTrue(pago['alumno'].startswith('Alumno'))

    def test_query_count_no_escala_con_cantidad_de_pagos(self):
        """El nº de queries para armar ultimos_pagos no debe crecer con el
        número de pagos devueltos (antes: 1 query extra por pago por acceder
        a p.alumno sin select_related)."""
        with CaptureQueriesContext(connection) as ctx_cinco:
            resp = self.client.get(f'/api/multisede/dashboard/{self.sede.id}/')
        self.assertEqual(resp.status_code, 200)

        # Deja solo 1 pago y compara: el conteo de queries debe ser el mismo.
        Pago.objects.exclude(pk=Pago.objects.first().pk).delete()
        Alumno.objects.exclude(pk=Alumno.objects.first().pk).delete()
        with CaptureQueriesContext(connection) as ctx_uno:
            resp = self.client.get(f'/api/multisede/dashboard/{self.sede.id}/')
        self.assertEqual(resp.status_code, 200)

        self.assertEqual(len(ctx_cinco.captured_queries), len(ctx_uno.captured_queries))


class DashboardConsolidadoNPlusOneTest(TestCase):
    """
    Dos problemas apilados en el mismo endpoint:
    1) DashboardConsolidadoView recalculaba en un loop aparte (alumnos_activos,
       deuda, pagos del mes, morosos) las mismas 4 métricas por sede que
       SedeResumenSerializer ya computa (8 queries por sede en vez de 4).
    2) SedeResumenSerializer._total_sedes() usaba
       `self.context.get('total_sedes', Sede.objects...count())` — el default
       de dict.get() se evalúa siempre en Python, así que disparaba esa query
       en cada una de las 4 llamadas por sede (4 queries extra por sede),
       ignorando el valor ya pasado por contexto.
    Con ambos arreglados: 4 queries por sede (antes: 12).
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='directivo2', password='clave123456')
        self.user.perfil.rol = 'directivo_red'
        self.user.perfil.save(update_fields=['rol'])
        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.representante = Representante.objects.create(
            cedula='V88888888', nombre='Jose', apellido='Ruiz', correo='jose@example.com',
        )

    def _crear_sede_con_datos(self, nombre, moroso=False):
        from cobranza.models import Mensualidad
        sede = Sede.objects.create(nombre=nombre)
        alumno = Alumno.objects.create(
            nombre='Alumno', apellido=nombre, cedula_escolar=f'E{nombre}',
            fecha_nacimiento=date(2015, 3, 10), representante=self.representante,
            sede=sede, estatus_financiero='mora' if moroso else 'solvente',
        )
        # mock: evita que el signal post_save intente agendar notificaciones
        # vía Celery contra un broker Redis que no existe en tests (sin esto,
        # el test tarda varios minutos por los reintentos de conexión).
        # El moroso debe una mensualidad vencida (2020); el solvente tiene solo
        # deuda futura no vencida — así el conteo de morosos (criterio canónico
        # en vivo) y la deuda total son consistentes entre sí.
        anio_mensualidad = 2020 if moroso else date.today().year + 1
        with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
            Mensualidad.objects.create(alumno=alumno, mes=1, anio=anio_mensualidad, monto_usd=Decimal('35.00'))
        Pago.objects.create(
            alumno=alumno, usuario_receptor=self.user, metodo_pago='efectivo',
            monto_usd=Decimal('20.00'), tasa_aplicada=Decimal('40.00'),
            estatus='completado', sede=sede,
        )
        return sede

    def test_totales_correctos_con_varias_sedes(self):
        self._crear_sede_con_datos('SedeA', moroso=True)
        self._crear_sede_con_datos('SedeB', moroso=False)

        resp = self.client.get('/api/multisede/dashboard/')
        self.assertEqual(resp.status_code, 200)
        totales = resp.data['totales']
        self.assertEqual(totales['alumnos_activos'], 2)
        self.assertEqual(totales['morosos'], 1)
        # Solo la cuota vencida de SedeA (2020) cuenta como deuda vencida;
        # la cuota futura de SedeB (año siguiente) NO infla la deuda total.
        self.assertEqual(totales['deuda_total_usd'], 35.0)
        self.assertEqual(totales['pagos_mes_actual'], 40.0)  # 20 x 2 sedes (Pago es de hoy)

    def test_costo_por_sede_no_se_duplica(self):
        """Cada sede agregada ejecuta exactamente las 5 queries compactas de
        `_calcular_metricas_sede` sin duplicación en totales."""
        self._crear_sede_con_datos('SedeUno')
        with CaptureQueriesContext(connection) as ctx_una_sede:
            resp = self.client.get('/api/multisede/dashboard/')
        self.assertEqual(resp.status_code, 200)

        self._crear_sede_con_datos('SedeDos')
        with CaptureQueriesContext(connection) as ctx_dos_sedes:
            resp = self.client.get('/api/multisede/dashboard/')
        self.assertEqual(resp.status_code, 200)

        delta = len(ctx_dos_sedes.captured_queries) - len(ctx_una_sede.captured_queries)
        self.assertEqual(delta, 5)


class DashboardMultisedeRenovadoTest(TestCase):
    """
    Pruebas para las mejoras del dashboard multisede:
      - Filtro ?mes=&anio= en consolidado y detalle por sede (echo mes/anio).
      - Deuda vencida real (saldo monto_usd - monto_pagado, sin cuotas futuras ni becados).
      - Conteo real de morosos > 20 en DashboardSedeView (sin truncar por [:20]).
      - Métricas normalizadas por sede y globales.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='directivo3', password='clave123456')
        self.user.perfil.rol = 'directivo_red'
        self.user.perfil.save(update_fields=['rol'])
        token = str(RefreshToken.for_user(self.user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        self.rep = Representante.objects.create(
            cedula='V77777777', nombre='Luis', apellido='Mendez', correo='luis@example.com',
        )
        self.sede1 = Sede.objects.create(nombre='Sede Principal')
        self.sede2 = Sede.objects.create(nombre='Sede Sur')

    def test_morosos_mayor_a_20_no_se_trunca_en_dashboard_sede(self):
        from cobranza.models import Mensualidad
        with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
            for i in range(23):
                a = Alumno.objects.create(
                    nombre=f'Moroso{i}', apellido='Test', cedula_escolar=f'EM200{i:03d}',
                    fecha_nacimiento=date(2015, 5, 1), representante=self.rep, sede=self.sede1,
                )
                Mensualidad.objects.create(
                    alumno=a, mes=1, anio=2023,
                    monto_usd=Decimal('50.00'), monto_pagado=Decimal('10.00'),
                )
            # Becado con cuota vencida no cuenta como moroso ni suma deuda
            becado = Alumno.objects.create(
                nombre='Becado', apellido='Test', cedula_escolar='EB200999',
                fecha_nacimiento=date(2015, 5, 1), representante=self.rep,
                sede=self.sede1, estatus_financiero='becado',
            )
            Mensualidad.objects.create(
                alumno=becado, mes=1, anio=2023, monto_usd=Decimal('50.00'),
            )

        resp = self.client.get(f'/api/multisede/dashboard/{self.sede1.id}/')
        self.assertEqual(resp.status_code, 200)
        metricas = resp.data['metricas']
        self.assertEqual(metricas['morosos'], 23)
        self.assertEqual(len(resp.data['morosos_detalle']), 20)
        self.assertEqual(metricas['becados'], 1)
        self.assertEqual(metricas['base_cobrable'], 23)
        # 23 alumnos * ($50 - $10) = $920.00 (excluye becado)
        self.assertEqual(metricas['deuda_total_usd'], 920.0)
        self.assertEqual(metricas['deuda_por_alumno_usd'], 40.0)
        self.assertEqual(metricas['tasa_morosidad_pct'], 100.0)
        self.assertEqual(metricas['tasa_solvencia_pct'], 0.0)

    def test_filtro_mes_anio_y_metricas_normalizadas(self):
        from datetime import datetime
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.utils import timezone
        from cobranza.models import Mensualidad
        from portal.models import ComprobantePago

        tz = timezone.get_current_timezone()
        a1 = Alumno.objects.create(
            nombre='Ana', apellido='Perez', cedula_escolar='EA5001',
            fecha_nacimiento=date(2015, 1, 1), representante=self.rep, sede=self.sede1,
        )
        a2 = Alumno.objects.create(
            nombre='Beto', apellido='Perez', cedula_escolar='EA5002',
            fecha_nacimiento=date(2015, 1, 1), representante=self.rep, sede=self.sede1,
        )

        with mock.patch('notificaciones.tasks.programar_notificaciones_mensualidad'):
            m_feb_1 = Mensualidad.objects.create(
                alumno=a1, mes=2, anio=2025, monto_usd=Decimal('100.00'), monto_pagado=Decimal('100.00'), pagado=True,
            )
            m_feb_2 = Mensualidad.objects.create(
                alumno=a2, mes=2, anio=2025, monto_usd=Decimal('100.00'), monto_pagado=Decimal('25.00'),
            )
            # Cuota futura no debe entrar en deuda_total_usd
            Mensualidad.objects.create(
                alumno=a1, mes=12, anio=date.today().year + 2, monto_usd=Decimal('999.00'),
            )

        Pago.objects.create(
            alumno=a1, usuario_receptor=self.user, metodo_pago='efectivo',
            monto_usd=Decimal('100.00'), tasa_aplicada=Decimal('50.00'),
            estatus='completado', sede=self.sede1,
            fecha_pago=timezone.make_aware(datetime(2025, 2, 10, 12, 0), tz),
        )
        ComprobantePago.objects.create(
            mensualidad=m_feb_2,
            archivo=SimpleUploadedFile('c.jpg', b'123'),
            estatus='pendiente',
        )

        # Consolidado con ?mes=2&anio=2025
        resp_c = self.client.get('/api/multisede/dashboard/?mes=2&anio=2025')
        self.assertEqual(resp_c.status_code, 200)
        self.assertEqual(resp_c.data['mes'], 2)
        self.assertEqual(resp_c.data['anio'], 2025)
        sede1_data = next(s for s in resp_c.data['sedes'] if s['id'] == self.sede1.id)
        self.assertEqual(sede1_data['exigible_mes_usd'], 200.0)
        self.assertEqual(sede1_data['cumplimiento_mes_pct'], 62.5)
        self.assertEqual(sede1_data['pagos_mes_actual'], 100.0)
        self.assertEqual(sede1_data['recaudacion_por_alumno_usd'], 50.0)
        self.assertEqual(sede1_data['deuda_total_usd'], 75.0)
        self.assertEqual(sede1_data['comprobantes_pendientes'], 1)
        self.assertEqual(resp_c.data['totales']['comprobantes_pendientes'], 1)
        self.assertEqual(resp_c.data['totales']['cumplimiento_mes_pct'], 62.5)

        # Detalle de sede con ?mes=2&anio=2025
        resp_s = self.client.get(f'/api/multisede/dashboard/{self.sede1.id}/?mes=2&anio=2025')
        self.assertEqual(resp_s.status_code, 200)
        self.assertEqual(resp_s.data['mes'], 2)
        self.assertEqual(resp_s.data['anio'], 2025)
        self.assertEqual(resp_s.data['metricas']['exigible_mes_usd'], 200.0)
        self.assertEqual(resp_s.data['metricas']['cumplimiento_mes_pct'], 62.5)
        self.assertEqual(resp_s.data['metricas']['comprobantes_pendientes'], 1)
