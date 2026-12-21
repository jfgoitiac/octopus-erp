"""
Pruebas de los endpoints académicos que alimentan el Dashboard del Portal Docente.

Verifica:
  - Respuestas vacías (docente sin materias, sin notas, sin horario, sin eventos, sin lapso activo)
  - Respuestas parciales (docente con materia y lapso activo, sin plan de evaluación ni notas)
  - Metadatos comunes (calculado_en y meta) en endpoints que retornan dict
  - Header X-Calculado-En y preservación de contrato de lista en endpoints que retornan list
  - Permisos (anónimo 401, no docente 403, materia de otro docente 403)
"""
from datetime import date, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from multisede.models import Sede
from secretaria.models import Alumno, Representante

from .models import (
    EventoCalendario,
    HorarioClase,
    Lapso,
    Materia,
    PeriodoEscolar,
)

User = get_user_model()


def _crear_usuario_con_rol(username, rol, password='clave-docente-123', first_name='Ana', last_name='Perez'):
    user = User.objects.create_user(
        username=username,
        password=password,
        first_name=first_name,
        last_name=last_name,
        email=f'{username}@example.com',
    )
    user.perfil.rol = rol
    user.perfil.save(update_fields=['rol'])
    return user


class DocenteDashboardEndpointsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.sede = Sede.objects.create(nombre='Sede Docente Test', activa=True)
        self.docente = _crear_usuario_con_rol('docente_dash_1', 'docente')
        self.otro_docente = _crear_usuario_con_rol('docente_dash_2', 'docente')
        self.cajero = _crear_usuario_con_rol('cajero_dash_1', 'cajero')

    def test_docente_sin_materias_ni_eventos_ni_lapso_responde_vacio_sin_500(self):
        self.client.force_authenticate(user=self.docente)

        # Endpoints tipo lista: deben retornar 200, lista vacía y header X-Calculado-En
        for url in (
            '/api/academico/docente/mis-materias/',
            '/api/academico/docente/mi-horario/',
            '/api/academico/docente/proximas-evaluaciones/',
            '/api/academico/docente/alertas-riesgo/',
            '/api/academico/eventos-calendario/',
            '/api/academico/incidentes/',
            '/api/academico/lapsos/',
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'{url} -> {resp.status_code}: {resp.content}')
            self.assertIsInstance(resp.data, list, f'{url} debe preservar contrato de lista')
            self.assertEqual(resp.data, [], f'{url} debe retornar [] para docente vacío')
            self.assertTrue(resp.get('X-Calculado-En'), f'{url} debe incluir header X-Calculado-En')

        # Endpoint tipo dict: perfil docente
        resp_perfil = self.client.get('/api/academico/docente/mi-perfil/')
        self.assertEqual(resp_perfil.status_code, 200)
        self.assertEqual(resp_perfil.data['username'], self.docente.username)
        self.assertTrue(resp_perfil.data['calculado_en'])
        self.assertEqual(resp_perfil.data['meta']['timezone'], settings.TIME_ZONE)
        self.assertEqual(resp_perfil.data['meta']['calidad']['estado'], 'ok')

        # Endpoint tipo dict: radar cierre de lapso sin lapso activo
        resp_radar = self.client.get('/api/academico/docente/radar-cierre-lapso/')
        self.assertEqual(resp_radar.status_code, 200)
        self.assertIsNone(resp_radar.data['lapso'])
        self.assertIsNone(resp_radar.data['dias_para_cierre'])
        self.assertEqual(resp_radar.data['materias_sin_plan'], [])
        self.assertEqual(resp_radar.data['items_vencidos'], [])
        self.assertEqual(resp_radar.data['items_por_vencer'], [])
        self.assertTrue(resp_radar.data['calculado_en'])
        self.assertEqual(resp_radar.data['meta']['calidad']['estado'], 'con_advertencias')

    def test_respuestas_parciales_con_materia_lapso_y_sin_notas(self):
        hoy = date.today()
        periodo = PeriodoEscolar.objects.create(
            nombre='2025-2026',
            sede=self.sede,
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=180),
            estado='activo',
        )
        lapso = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2025-2026',
            periodo=periodo,
            fecha_inicio=hoy - timedelta(days=15),
            fecha_fin=hoy + timedelta(days=30),
            activo=True,
        )
        materia = Materia.objects.create(
            nombre='Matemática',
            grado_seccion='3er Grado A',
            docente=self.docente,
            sede=self.sede,
            activa=True,
        )
        HorarioClase.objects.create(
            materia=materia,
            dia_semana='lunes',
            hora_inicio=time(8, 0),
            hora_fin=time(9, 0),
        )
        EventoCalendario.objects.create(
            propietario=self.docente,
            titulo='Reunión de padres',
            fecha=hoy,
            tipo='reunion',
        )
        rep = Representante.objects.create(
            cedula='V77000111', nombre='Luis', apellido='Rojas',
            telefono='04141112233', correo='luis.rojas@example.com', direccion='Centro',
        )
        Alumno.objects.create(
            representante=rep,
            cedula_escolar='E77000111',
            nombre='Carlos',
            apellido='Rojas',
            fecha_nacimiento=date(2016, 5, 10),
            grado_seccion='3er Grado A',
            sede=self.sede,
            activo=True,
        )

        self.client.force_authenticate(user=self.docente)

        # Mis materias devuelve la materia asignada
        resp_mat = self.client.get('/api/academico/docente/mis-materias/')
        self.assertEqual(resp_mat.status_code, 200)
        self.assertEqual(len(resp_mat.data), 1)
        self.assertEqual(resp_mat.data[0]['id'], materia.id)
        self.assertTrue(resp_mat.get('X-Calculado-En'))

        # Radar detecta la materia sin plan de evaluación
        resp_radar = self.client.get('/api/academico/docente/radar-cierre-lapso/')
        self.assertEqual(resp_radar.status_code, 200)
        self.assertEqual(resp_radar.data['lapso'], '1er Lapso')
        self.assertEqual(len(resp_radar.data['materias_sin_plan']), 1)
        self.assertEqual(resp_radar.data['materias_sin_plan'][0]['materia_id'], materia.id)
        self.assertEqual(resp_radar.data['meta']['calidad']['estado'], 'ok')

        # Comparación materia sin notas cargadas retorna None limpio + calculado_en + meta
        resp_comp = self.client.get(
            f'/api/academico/docente/comparacion-materia/{materia.id}/?lapso_id={lapso.id}'
        )
        self.assertEqual(resp_comp.status_code, 200)
        self.assertEqual(resp_comp.data['materia_id'], materia.id)
        self.assertIsNone(resp_comp.data['porcentaje_propio'])
        self.assertIsNone(resp_comp.data['porcentaje_otras_secciones'])
        self.assertTrue(resp_comp.data['calculado_en'])
        self.assertIn('meta', resp_comp.data)

        # Calificaciones (dict) retorna alumno sin notas + calculado_en + meta
        resp_cal = self.client.get(
            f'/api/academico/calificaciones/?materia_id={materia.id}&lapso_id={lapso.id}'
        )
        self.assertEqual(resp_cal.status_code, 200, resp_cal.content)
        self.assertTrue(resp_cal.data['calculado_en'])
        self.assertIn('meta', resp_cal.data)

        # Notas legacy (lista) preserva lista y agrega X-Calculado-En
        resp_notas = self.client.get(
            f'/api/academico/notas/?materia_id={materia.id}&lapso_id={lapso.id}'
        )
        self.assertEqual(resp_notas.status_code, 200)
        self.assertIsInstance(resp_notas.data, list)
        self.assertEqual(len(resp_notas.data), 1)
        self.assertIsNone(resp_notas.data[0]['definitiva'])
        self.assertTrue(resp_notas.get('X-Calculado-En'))

        # Horario y calendario con datos parciales
        resp_hor = self.client.get('/api/academico/docente/mi-horario/')
        self.assertEqual(resp_hor.status_code, 200)
        self.assertEqual(len(resp_hor.data), 1)
        self.assertTrue(resp_hor.get('X-Calculado-En'))

        resp_cal_ev = self.client.get(
            f'/api/academico/eventos-calendario/?mes={hoy.month}&anio={hoy.year}'
        )
        self.assertEqual(resp_cal_ev.status_code, 200)
        self.assertEqual(len(resp_cal_ev.data), 1)
        self.assertTrue(resp_cal_ev.get('X-Calculado-En'))

    def test_permisos_anonimo_no_docente_y_materia_ajena(self):
        hoy = date.today()
        periodo = PeriodoEscolar.objects.create(
            nombre='2026-2027',
            sede=self.sede,
            fecha_inicio=hoy - timedelta(days=10),
            fecha_fin=hoy + timedelta(days=180),
            estado='activo',
        )
        lapso = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2026-2027',
            periodo=periodo,
            fecha_inicio=hoy - timedelta(days=5),
            fecha_fin=hoy + timedelta(days=30),
            activo=True,
        )
        materia_ajena = Materia.objects.create(
            nombre='Historia',
            grado_seccion='4to Grado A',
            docente=self.otro_docente,
            sede=self.sede,
            activa=True,
        )

        # Anónimo -> 401
        for url in (
            '/api/academico/docente/mi-perfil/',
            '/api/academico/docente/mis-materias/',
            '/api/academico/docente/mi-horario/',
            '/api/academico/docente/radar-cierre-lapso/',
            '/api/academico/docente/alertas-riesgo/',
        ):
            self.assertEqual(self.client.get(url).status_code, 401, url)

        # Usuario no docente (cajero) -> 403
        self.client.force_authenticate(user=self.cajero)
        for url in (
            '/api/academico/docente/mi-perfil/',
            '/api/academico/docente/mis-materias/',
            '/api/academico/docente/mi-horario/',
            '/api/academico/docente/proximas-evaluaciones/',
            '/api/academico/docente/alertas-riesgo/',
            '/api/academico/docente/radar-cierre-lapso/',
            f'/api/academico/docente/comparacion-materia/{materia_ajena.id}/?lapso_id={lapso.id}',
        ):
            self.assertEqual(self.client.get(url).status_code, 403, url)

        # Docente intentando consultar materia de otro docente -> 403
        self.client.force_authenticate(user=self.docente)
        resp_ajena = self.client.get(
            f'/api/academico/docente/comparacion-materia/{materia_ajena.id}/?lapso_id={lapso.id}'
        )
        self.assertEqual(resp_ajena.status_code, 403)
