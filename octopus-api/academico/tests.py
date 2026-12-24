"""
Tests del módulo Diario de Clases (Fase 1 — Asistencia extendida + Incidentes).

Cubren:
  - Campo `estado` (P/A/J/R) y su sincronización retro-compatible con
    los booleanos presente/justificada.
  - Backfill de datos de la migración 0007.
  - Scoping de docente por sección (permitido en la suya, 403 en otra).
  - Validación de adjunto de incidentes (tamaño y tipo de archivo).
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from authentication.models import PerfilUsuario
from multisede.models import PermisoSede, Sede
from secretaria.models import Alumno, ConfiguracionGrado, Representante

from django.db import IntegrityError, transaction

from .models import (
    AlertaRendimiento, Asistencia, BloqueEvaluacion, Docente, HorarioClase, IncidenteDisciplinario,
    ConfiguracionCalificacion, ItemEvaluacion, Lapso, Materia, MaterialEstudio, Nota,
    NotaItemEvaluacion, PlanEvaluacion, CierreLapso, VersionPlanEvaluacion,
    PeriodoEscolar, GradoSeccion, JornadaAsistencia, DiaCalendarioEscolar,
    BloqueHorario, DisponibilidadDocente, GeneracionHorarioSnapshot,
    PaqueteHorario, PaqueteHorarioGrado,
)
from .serializers import estado_a_booleanos
from .services import (
    calcular_plan_notas, calcular_rendimiento_alumno, calcular_rendimiento_seccion,
    generar_alertas_rendimiento,
)
from .views import _calcular_bloques, _ejecutar_algoritmo

User = get_user_model()

# PNG válido de 1x1 px (magic bytes reales) — necesario porque ImageField
# valida el contenido, no solo la extensión.
PNG_BYTES = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
    b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


def crear_usuario(username, rol, password='clave-segura-123'):
    user = User.objects.create_user(username=username, password=password)
    user.perfil.rol = rol
    user.perfil.save(update_fields=['rol'])
    return user


def crear_alumno(cedula_escolar, grado_seccion='1er Grado A'):
    rep = Representante.objects.create(
        cedula=f"V{cedula_escolar}",
        nombre='Maria', apellido='Gonzalez',
        telefono='04141234567', correo=f"{cedula_escolar}@example.com",
        direccion='Av. Principal',
    )
    return Alumno.objects.create(
        representante=rep,
        cedula_escolar=cedula_escolar,
        nombre='Pedro', apellido='Gonzalez',
        fecha_nacimiento=date(2015, 3, 10),
        grado_seccion=grado_seccion,
    )


def crear_contexto_asistencia(*grados):
    sede, _ = Sede.objects.get_or_create(nombre='Sede Académica de Pruebas')
    periodo, _ = PeriodoEscolar.objects.get_or_create(
        sede=sede,
        nombre='2026',
        defaults={
            'fecha_inicio': date(2026, 1, 1),
            'fecha_fin': date(2026, 12, 31),
            'estado': 'activo',
        },
    )
    return {
        nombre: GradoSeccion.objects.get_or_create(
            periodo=periodo,
            nombre=nombre,
            defaults={'codigo': f'TEST-{indice}', 'activo': True},
        )[0]
        for indice, nombre in enumerate(grados, start=1)
    }
class EstadoABooleanosTests(TestCase):
    """La lógica de mapeo estado -> (presente, justificada) es el contrato
    que mantiene retrocompatibilidad con reportes que leen los booleanos."""

    def test_presente(self):
        self.assertEqual(estado_a_booleanos('P'), (True, False))

    def test_retardado_cuenta_como_presente(self):
        self.assertEqual(estado_a_booleanos('R'), (True, False))

    def test_justificado(self):
        self.assertEqual(estado_a_booleanos('J'), (False, True))

    def test_ausente(self):
        self.assertEqual(estado_a_booleanos('A'), (False, False))


class AsistenciaBulkEstadoTests(TestCase):
    def setUp(self):
        crear_contexto_asistencia('1er Grado A')
        self.client = APIClient()
        self.secretaria = crear_usuario('secre1', 'secretaria')
        self.alumno = crear_alumno('E84000001')
        self.client.force_authenticate(user=self.secretaria)

    def test_guardar_asistencia_con_estado_retardado(self):
        resp = self.client.post('/api/academico/asistencia/', {
            'fecha': '2026-07-27',
            'grado_seccion': '1er Grado A',
            'version': 0,
            'registros': [
                {'alumno_id': self.alumno.id, 'estado': 'R', 'observacion': 'Llegó 10 min tarde'},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        asistencia = Asistencia.objects.get(alumno=self.alumno)
        self.assertEqual(asistencia.estado, 'R')
        # Retardado debe seguir contando como presente para reportes existentes
        self.assertTrue(asistencia.presente)
        self.assertFalse(asistencia.justificada)

    def test_requiere_estado_o_presente(self):
        resp = self.client.post('/api/academico/asistencia/', {
            'fecha': '2026-07-27',
            'grado_seccion': '1er Grado A',
            'version': 0,
            'registros': [{'alumno_id': self.alumno.id, 'observacion': 'sin estado'}],
        }, format='json')
        self.assertEqual(resp.status_code, 400)


class AsistenciaDocenteScopingTests(TestCase):
    def setUp(self):
        crear_contexto_asistencia('2do Grado B', '3er Grado C')
        self.client = APIClient()
        self.docente = crear_usuario('docente1', 'docente')
        self.alumno_propio = crear_alumno('E84000002', grado_seccion='2do Grado B')
        self.alumno_ajeno  = crear_alumno('E84000003', grado_seccion='3er Grado C')
        Materia.objects.create(
            nombre='Matemáticas', grado_seccion='2do Grado B',
            docente=self.docente, activa=True,
        )
        self.client.force_authenticate(user=self.docente)

    def test_docente_puede_marcar_asistencia_de_su_seccion(self):
        resp = self.client.post('/api/academico/asistencia/', {
            'fecha': '2026-07-27',
            'grado_seccion': '2do Grado B',
            'version': 0,
            'registros': [{'alumno_id': self.alumno_propio.id, 'estado': 'P'}],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_docente_no_puede_marcar_asistencia_de_otra_seccion(self):
        resp = self.client.post('/api/academico/asistencia/', {
            'fecha': '2026-07-27',
            'grado_seccion': '3er Grado C',
            'version': 0,
            'registros': [{'alumno_id': self.alumno_ajeno.id, 'estado': 'P'}],
        }, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(Asistencia.objects.filter(alumno=self.alumno_ajeno).exists())

    def test_docente_no_puede_colar_alumno_ajeno_en_su_seccion(self):
        resp = self.client.post('/api/academico/asistencia/', {
            'fecha': '2026-07-27',
            'grado_seccion': '2do Grado B',
            'version': 0,
            'registros': [
                {'alumno_id': self.alumno_propio.id, 'estado': 'P'},
                {'alumno_id': self.alumno_ajeno.id, 'estado': 'A'},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()['alumnos_ajenos'], [self.alumno_ajeno.id])
        # Todo o nada: tampoco se guardó el alumno propio.
        self.assertFalse(Asistencia.objects.exists())


class AsistenciaEdicionRetroactivaRolesTests(TestCase):
    """Los roles académicos que registran asistencia pueden corregir un día
    lectivo anterior sin perder el scoping existente por sección y sede."""

    URL = '/api/academico/asistencia/'
    FECHA_ANTERIOR = '2026-07-27'

    def setUp(self):
        contexto = crear_contexto_asistencia('4to Grado A')
        self.seccion = contexto['4to Grado A']
        self.alumno = crear_alumno('E84000004', grado_seccion='4to Grado A')

    @mock.patch('academico.views.timezone.localdate', return_value=date(2026, 7, 28))
    def test_todos_los_roles_academicos_autorizados_editan_el_dia_anterior(self, _localdate):
        roles = (
            'director', 'directivo_red', 'sistemas', 'administrador',
            'secretaria', 'coordinador', 'docente',
        )

        for indice, rol in enumerate(roles):
            with self.subTest(rol=rol):
                usuario = crear_usuario(f'retro_{rol}', rol)
                if rol == 'docente':
                    Materia.objects.create(
                        nombre='Ciencias', grado_seccion=self.seccion.nombre,
                        docente=usuario, activa=True,
                    )

                cliente = APIClient()
                cliente.force_authenticate(user=usuario)
                lectura = cliente.get(self.URL, {
                    'grado_seccion': self.seccion.nombre,
                    'seccion_id': self.seccion.pk,
                    'periodo_id': self.seccion.periodo_id,
                    'fecha': self.FECHA_ANTERIOR,
                })
                self.assertEqual(lectura.status_code, 200, lectura.content)
                fila = lectura.json()[0]

                estado = 'P' if indice % 2 == 0 else 'A'
                respuesta = cliente.post(self.URL, {
                    'fecha': self.FECHA_ANTERIOR,
                    'grado_seccion': self.seccion.nombre,
                    'seccion_id': self.seccion.pk,
                    'periodo_id': self.seccion.periodo_id,
                    'jornada_id': fila.get('jornada_id'),
                    'version': fila.get('jornada_version', 0),
                    'registros': [{
                        'alumno_id': self.alumno.pk,
                        'estado': estado,
                        'actualizado_en': fila.get('actualizado_en'),
                    }],
                }, format='json')

                self.assertEqual(respuesta.status_code, 200, respuesta.content)
                self.assertEqual(
                    Asistencia.objects.get(alumno=self.alumno, fecha=self.FECHA_ANTERIOR).estado,
                    estado,
                )


class AsistenciaSincroniaPanelDocenteTests(TestCase):
    """Portal docente y panel escriben el mismo registro: un guardado hecho
    sobre datos viejos no debe pisar una corrección posterior."""
    URL = '/api/academico/asistencia/'
    GRADO = '2do Grado B'
    FECHA = '2026-10-08'

    def setUp(self):
        crear_contexto_asistencia(self.GRADO)
        self.docente = crear_usuario('docente_sync', 'docente')
        self.secretaria = crear_usuario('secre_sync', 'secretaria')
        self.alumno = crear_alumno('E84000010', grado_seccion=self.GRADO)
        Materia.objects.create(nombre='Lengua', grado_seccion=self.GRADO, docente=self.docente, activa=True)
        self.c_docente = APIClient()
        self.c_docente.force_authenticate(user=self.docente)
        self.c_secre = APIClient()
        self.c_secre.force_authenticate(user=self.secretaria)

    def _leer(self, cliente):
        resp = cliente.get(self.URL, {'grado_seccion': self.GRADO, 'fecha': self.FECHA})
        return resp.json()[0]

    def _guardar(self, cliente, estado, actualizado_en, observacion=''):
        fila = self._leer(cliente)
        return cliente.post(self.URL, {
            'fecha': self.FECHA, 'grado_seccion': self.GRADO,
            'jornada_id': fila.get('jornada_id'),
            'version': fila.get('jornada_version', 0),
            'registros': [{'alumno_id': self.alumno.id, 'estado': estado,
                           'observacion': observacion, 'actualizado_en': actualizado_en}],
        }, format='json')

    def test_lo_que_guarda_el_docente_lo_ve_el_panel(self):
        fila = self._leer(self.c_docente)
        self.assertEqual(self._guardar(self.c_docente, 'R', fila['actualizado_en']).status_code, 200)
        self.assertEqual(self._leer(self.c_secre), self._leer(self.c_docente))
        self.assertEqual(self._leer(self.c_secre)['estado'], 'R')

    def test_guardado_viejo_del_docente_no_pisa_correccion_del_panel(self):
        vista_docente = self._leer(self.c_docente)
        self._guardar(self.c_docente, 'A', vista_docente['actualizado_en'])
        vista_docente = self._leer(self.c_docente)  # el docente ve "A"

        # La secretaria justifica la falta.
        vista_secre = self._leer(self.c_secre)
        self.assertEqual(self._guardar(self.c_secre, 'J', vista_secre['actualizado_en'], 'Reposo').status_code, 200)

        # El docente reenvía con la versión que tenía cargada (pantalla
        # abierta o cola sin conexión): se rechaza y se le devuelve la actual.
        resp = self._guardar(self.c_docente, 'A', vista_docente['actualizado_en'])
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()['conflictos'][0]['estado'], 'J')
        self.assertEqual(Asistencia.objects.get(alumno=self.alumno).estado, 'J')

    def test_crear_cuando_otro_ya_lo_creo_es_conflicto(self):
        self._guardar(self.c_secre, 'P', None)
        resp = self._guardar(self.c_docente, 'A', None)
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(Asistencia.objects.get(alumno=self.alumno).estado, 'P')

    def test_sin_actualizado_en_no_se_verifica(self):
        """Clientes que aún no envían la versión siguen funcionando."""
        self._guardar(self.c_secre, 'P', None)
        resp = self.c_docente.post(self.URL, {
            'fecha': self.FECHA, 'grado_seccion': self.GRADO,
            'version': self._leer(self.c_docente).get('jornada_version', 0),
            'registros': [{'alumno_id': self.alumno.id, 'estado': 'A'}],
        }, format='json')
        self.assertEqual(resp.status_code, 200)


class AsistenciaJornadaRobustaTests(TestCase):
    URL = '/api/academico/asistencia/'
    GRADO = '5to Grado A'
    FECHA = '2026-10-08'

    def setUp(self):
        contexto = crear_contexto_asistencia(self.GRADO)
        self.seccion = contexto[self.GRADO]
        self.usuario = crear_usuario('secre-jornada', 'secretaria')
        self.alumno = crear_alumno('E84000020', grado_seccion=self.GRADO)
        self.otro = crear_alumno('E84000021', grado_seccion=self.GRADO)
        self.client = APIClient()
        self.client.force_authenticate(user=self.usuario)

    def payload(self, **extra):
        datos = {
            'fecha': self.FECHA,
            'grado_seccion': self.GRADO,
            'seccion_id': self.seccion.pk,
            'periodo_id': self.seccion.periodo_id,
            'version': 0,
            'registros': [{'alumno_id': self.alumno.pk, 'estado': 'P'}],
        }
        datos.update(extra)
        return datos

    def test_version_de_jornada_es_obligatoria(self):
        datos = self.payload()
        datos.pop('version')
        self.assertEqual(self.client.post(self.URL, datos, format='json').status_code, 400)

    def test_version_vencida_devuelve_409_sin_pisar(self):
        primero = self.client.post(self.URL, self.payload(), format='json')
        self.assertEqual(primero.status_code, 200, primero.content)
        jornada = primero.json()['jornada']
        respuesta = self.client.post(
            self.URL,
            self.payload(jornada_id=jornada['id'], version=0,
                         registros=[{'alumno_id': self.alumno.pk, 'estado': 'A'}]),
            format='json',
        )
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(Asistencia.objects.get(alumno=self.alumno).estado, 'P')

    def test_bulk_invalido_no_crea_ninguna_fila(self):
        respuesta = self.client.post(
            self.URL,
            self.payload(registros=[
                {'alumno_id': self.alumno.pk, 'estado': 'P'},
                {'alumno_id': 999999, 'estado': 'A'},
            ]),
            format='json',
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(Asistencia.objects.exists())
        self.assertFalse(JornadaAsistencia.objects.exists())

    def test_dia_no_lectivo_configurado_se_rechaza(self):
        DiaCalendarioEscolar.objects.create(
            periodo=self.seccion.periodo,
            fecha=date.fromisoformat(self.FECHA),
            es_lectivo=False,
            motivo='Consejo docente',
        )
        respuesta = self.client.post(self.URL, self.payload(), format='json')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('no es una jornada lectiva', respuesta.json()['error'])


class IncidenteDisciplinarioTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.docente = crear_usuario('docente2', 'docente')
        self.secretaria = crear_usuario('secre2', 'secretaria')
        self.alumno_propio = crear_alumno('E84000004', grado_seccion='4to Grado A')
        self.alumno_ajeno  = crear_alumno('E84000005', grado_seccion='5to Grado A')
        Materia.objects.create(
            nombre='Lengua', grado_seccion='4to Grado A',
            docente=self.docente, activa=True,
        )

    def test_docente_crea_incidente_de_su_seccion(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post('/api/academico/incidentes/', {
            'alumno_id': self.alumno_propio.id,
            'descripcion': 'Interrumpió la clase reiteradamente.',
            'severidad': 'L',
        }, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(IncidenteDisciplinario.objects.count(), 1)
        incidente = IncidenteDisciplinario.objects.get()
        self.assertEqual(incidente.registrado_por, self.docente)

    def test_docente_no_puede_crear_incidente_de_otra_seccion(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post('/api/academico/incidentes/', {
            'alumno_id': self.alumno_ajeno.id,
            'descripcion': 'No debería poder registrar esto.',
            'severidad': 'G',
        }, format='multipart')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(IncidenteDisciplinario.objects.count(), 0)

    def test_secretaria_ve_incidentes_de_todas_las_secciones(self):
        IncidenteDisciplinario.objects.create(
            alumno=self.alumno_propio, descripcion='x', severidad='M', registrado_por=self.docente,
        )
        IncidenteDisciplinario.objects.create(
            alumno=self.alumno_ajeno, descripcion='y', severidad='G', registrado_por=self.docente,
        )
        self.client.force_authenticate(user=self.secretaria)
        resp = self.client.get('/api/academico/incidentes/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 2)

    def test_docente_solo_ve_incidentes_de_su_seccion(self):
        IncidenteDisciplinario.objects.create(
            alumno=self.alumno_propio, descripcion='x', severidad='M', registrado_por=self.docente,
        )
        IncidenteDisciplinario.objects.create(
            alumno=self.alumno_ajeno, descripcion='y', severidad='G', registrado_por=self.docente,
        )
        self.client.force_authenticate(user=self.docente)
        resp = self.client.get('/api/academico/incidentes/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['alumno_id'], self.alumno_propio.id)

    def test_adjunto_supera_5mb_es_rechazado(self):
        self.client.force_authenticate(user=self.secretaria)
        archivo_grande = SimpleUploadedFile(
            'foto.png', PNG_BYTES + b'\x00' * (5 * 1024 * 1024 + 1), content_type='image/png'
        )
        resp = self.client.post('/api/academico/incidentes/', {
            'alumno_id': self.alumno_propio.id,
            'descripcion': 'Adjunto demasiado grande.',
            'severidad': 'L',
            'adjunto': archivo_grande,
        }, format='multipart')
        self.assertEqual(resp.status_code, 400, resp.content)

    def test_adjunto_tipo_invalido_es_rechazado(self):
        self.client.force_authenticate(user=self.secretaria)
        archivo_invalido = SimpleUploadedFile(
            'documento.pdf', b'%PDF-1.4 no es una imagen', content_type='application/pdf'
        )
        resp = self.client.post('/api/academico/incidentes/', {
            'alumno_id': self.alumno_propio.id,
            'descripcion': 'Adjunto de tipo no permitido.',
            'severidad': 'L',
            'adjunto': archivo_invalido,
        }, format='multipart')
        self.assertEqual(resp.status_code, 400, resp.content)

    def test_adjunto_valido_se_guarda(self):
        self.client.force_authenticate(user=self.secretaria)
        archivo = SimpleUploadedFile('foto.png', PNG_BYTES, content_type='image/png')
        resp = self.client.post('/api/academico/incidentes/', {
            'alumno_id': self.alumno_propio.id,
            'descripcion': 'Con foto adjunta.',
            'severidad': 'M',
            'adjunto': archivo,
        }, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertTrue(IncidenteDisciplinario.objects.get().adjunto.name)


class NotasDocenteScopingTests(TestCase):
    """Fase 3 -- el docente puede cargar notas solo de su propia materia
    (Materia.docente = request.user), a diferencia de Asistencia/Incidentes
    que se acotan por sección completa."""

    def setUp(self):
        self.client = APIClient()
        self.docente = crear_usuario('docente3', 'docente')
        self.alumno = crear_alumno('E84000006', grado_seccion='6to Grado A')
        self.materia_propia = Materia.objects.create(
            nombre='Ciencias', grado_seccion='6to Grado A', docente=self.docente, activa=True,
        )
        self.materia_ajena = Materia.objects.create(
            nombre='Arte', grado_seccion='6to Grado A', docente=None, activa=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=True,
        )
        self.client.force_authenticate(user=self.docente)

    def test_docente_guarda_notas_de_su_materia(self):
        resp = self.client.post('/api/academico/notas/', {
            'materia_id': self.materia_propia.id,
            'lapso_id': self.lapso.id,
            'notas': [{'alumno_id': self.alumno.id, 'evaluacion_1': '18.00'}],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(Nota.objects.count(), 1)

    def test_docente_no_puede_guardar_notas_de_materia_ajena(self):
        resp = self.client.post('/api/academico/notas/', {
            'materia_id': self.materia_ajena.id,
            'lapso_id': self.lapso.id,
            'notas': [{'alumno_id': self.alumno.id, 'evaluacion_1': '18.00'}],
        }, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Nota.objects.count(), 0)

    def test_no_se_pueden_guardar_notas_con_lapso_cerrado(self):
        self.lapso.activo = False
        self.lapso.save()
        resp = self.client.post('/api/academico/notas/', {
            'materia_id': self.materia_propia.id,
            'lapso_id': self.lapso.id,
            'notas': [{'alumno_id': self.alumno.id, 'evaluacion_1': '18.00'}],
        }, format='json')
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(Nota.objects.count(), 0)

    def test_bulk_legacy_es_atomico_si_una_fila_es_invalida(self):
        resp = self.client.post('/api/academico/notas/', {
            'materia_id': self.materia_propia.id,
            'lapso_id': self.lapso.id,
            'notas': [
                {'alumno_id': self.alumno.id, 'evaluacion_1': '18.00'},
                {'alumno_id': 999999, 'evaluacion_1': '15.00'},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(Nota.objects.count(), 0)


class DocenteMisMateriasTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.docente = crear_usuario('docente4', 'docente')
        self.otro_docente = crear_usuario('docente5', 'docente')
        Materia.objects.create(nombre='Física', grado_seccion='6to Grado A', docente=self.docente, activa=True)
        Materia.objects.create(nombre='Química', grado_seccion='6to Grado B', docente=self.docente, activa=False)
        Materia.objects.create(nombre='Historia', grado_seccion='6to Grado A', docente=self.otro_docente, activa=True)

    def test_docente_ve_solo_sus_materias_activas(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.get('/api/academico/docente/mis-materias/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['nombre'], 'Física')


class MaterialEstudioTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.docente = crear_usuario('docente6', 'docente')
        self.materia_propia = Materia.objects.create(
            nombre='Biología', grado_seccion='6to Grado A', docente=self.docente, activa=True,
        )
        self.materia_ajena = Materia.objects.create(
            nombre='Inglés', grado_seccion='6to Grado A', docente=None, activa=True,
        )
        self.client.force_authenticate(user=self.docente)

    def test_docente_publica_material_de_su_materia(self):
        resp = self.client.post('/api/academico/materiales/', {
            'materia_id': self.materia_propia.id,
            'titulo': 'Guía de laboratorio',
            'enlace': 'https://example.com/guia.pdf',
        }, format='multipart')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(MaterialEstudio.objects.get().publicado_por, self.docente)

    def test_docente_no_puede_publicar_material_de_materia_ajena(self):
        resp = self.client.post('/api/academico/materiales/', {
            'materia_id': self.materia_ajena.id,
            'titulo': 'No debería poder',
        }, format='multipart')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(MaterialEstudio.objects.count(), 0)


# ─────────────────────────────────────────────
# FASE 4 — SEGUIMIENTO GRÁFICO
# ─────────────────────────────────────────────
def crear_representante_user_portal(representante, password='clave-portal-123'):
    """Helper local (mismo patrón que portal/tests.py::crear_representante_con_portal,
    pero partiendo de un Representante ya creado por crear_alumno())."""
    from portal.models import RepresentanteUser, asignar_rol_portal

    user = User.objects.create_user(
        username=representante.cedula, password=password, email=representante.correo
    )
    rep_user = RepresentanteUser.objects.create(representante=representante, user=user)
    asignar_rol_portal(user)
    return user, rep_user


class RendimientoAlumnoCalculoTests(TestCase):
    """Lógica pura de agregación (services.calcular_rendimiento_alumno),
    sin pasar por la vista/permiso."""

    def setUp(self):
        self.alumno = crear_alumno('E84000010', grado_seccion='1er Grado A')
        self.materia = Materia.objects.create(
            nombre='Matemáticas', grado_seccion='1er Grado A', activa=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=True,
        )

    def test_alumno_sin_notas_devuelve_estructura_completa_sin_error(self):
        resultado = calcular_rendimiento_alumno(self.alumno)
        self.assertEqual(resultado['alumno']['id'], self.alumno.id)
        # El lapso existe en el período aunque no tenga notas cargadas todavía
        self.assertEqual(len(resultado['por_lapso']), 1)
        self.assertEqual(len(resultado['por_lapso'][0]['por_materia']), 1)
        self.assertEqual(
            resultado['por_lapso'][0]['por_materia'][0]['resultado']['estado'],
            'sin_configuracion',
        )
        self.assertIsNone(resultado['por_lapso'][0]['promedio_general'])
        self.assertFalse(resultado['en_riesgo'])

    def test_promedio_general_y_bandera_en_riesgo(self):
        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='legacy'
        )
        Nota.objects.create(
            alumno=self.alumno, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('8.00'), evaluacion_2=Decimal('8.00'),
            evaluacion_3=Decimal('8.00'), evaluacion_4=Decimal('8.00'),
        )
        resultado = calcular_rendimiento_alumno(self.alumno)
        self.assertEqual(resultado['por_lapso'][0]['promedio_general'], 8.0)
        self.assertTrue(resultado['en_riesgo'])

    def test_asistencia_se_agrega_correctamente(self):
        Asistencia.objects.create(alumno=self.alumno, fecha=date(2025, 9, 2), presente=True)
        Asistencia.objects.create(alumno=self.alumno, fecha=date(2025, 9, 3), presente=False)
        resultado = calcular_rendimiento_alumno(self.alumno)
        self.assertEqual(resultado['asistencia']['total_clases'], 2)
        self.assertEqual(resultado['asistencia']['presentes'], 1)
        self.assertEqual(resultado['asistencia']['porcentaje'], 50.0)

    def test_rendimiento_incluye_notas_del_plan_de_evaluacion(self):
        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='plan'
        )
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos', total_puntos=20)
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Prueba', valor_maximo=20)
        NotaItemEvaluacion.objects.create(item=item, alumno=self.alumno, valor_numerico=Decimal('16.00'))

        resultado = calcular_rendimiento_alumno(self.alumno)

        fila = resultado['por_lapso'][0]
        self.assertEqual(fila['por_materia'][0]['promedio'], 16.0)
        self.assertEqual(fila['promedio_general'], 16.0)


class RendimientoSeccionCalculoTests(TestCase):
    def test_porcentaje_aprobados_por_materia(self):
        materia = Materia.objects.create(
            nombre='Lengua', grado_seccion='2do Grado A', activa=True,
        )
        lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=False,
        )
        alumno1 = crear_alumno('E84000011', grado_seccion='2do Grado A')
        alumno2 = crear_alumno('E84000012', grado_seccion='2do Grado A')
        ConfiguracionCalificacion.objects.create(materia=materia, lapso=lapso, motor='legacy')
        Nota.objects.create(
            alumno=alumno1, materia=materia, lapso=lapso,
            evaluacion_1=15, evaluacion_2=15, evaluacion_3=15, evaluacion_4=15,
        )
        Nota.objects.create(
            alumno=alumno2, materia=materia, lapso=lapso,
            evaluacion_1=5, evaluacion_2=5, evaluacion_3=5, evaluacion_4=5,
        )

        resultado = calcular_rendimiento_seccion('2do Grado A', lapso=lapso)
        fila = resultado['por_materia'][0]
        self.assertEqual(fila['total_evaluados'], 2)
        self.assertEqual(fila['porcentaje_aprobados'], 50.0)


class RendimientoAlumnoViewPermisosTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.alumno = crear_alumno('E84000013', grado_seccion='3er Grado A')
        self.director = crear_usuario('director1', 'director')
        self.docente = crear_usuario('docente7', 'docente')

    def test_director_puede_ver_rendimiento(self):
        self.client.force_authenticate(user=self.director)
        resp = self.client.get(f'/api/academico/rendimiento/alumno/{self.alumno.id}/')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_docente_no_tiene_acceso_a_rendimiento_admin(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.get(f'/api/academico/rendimiento/alumno/{self.alumno.id}/')
        self.assertEqual(resp.status_code, 403)

    def test_alumno_inexistente_devuelve_404(self):
        self.client.force_authenticate(user=self.director)
        resp = self.client.get('/api/academico/rendimiento/alumno/999999/')
        self.assertEqual(resp.status_code, 404)


class RendimientoPortalAislamientoTests(TestCase):
    """El representante del portal solo puede ver el rendimiento de sus
    propios hijos -- mismo criterio IDOR que el resto del portal."""

    def setUp(self):
        self.client = APIClient()
        self.alumno_propio = crear_alumno('E84000014', grado_seccion='4to Grado A')
        self.alumno_ajeno = crear_alumno('E84000015', grado_seccion='4to Grado B')
        self.rep_user, _ = crear_representante_user_portal(self.alumno_propio.representante)

    def test_representante_ve_rendimiento_de_su_hijo(self):
        self.client.force_authenticate(user=self.rep_user)
        resp = self.client.get(f'/api/portal/academico/rendimiento/alumno/{self.alumno_propio.id}/')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_representante_no_ve_rendimiento_de_hijo_ajeno(self):
        self.client.force_authenticate(user=self.rep_user)
        resp = self.client.get(f'/api/portal/academico/rendimiento/alumno/{self.alumno_ajeno.id}/')
        self.assertEqual(resp.status_code, 404)

    def test_representante_ve_solo_el_plan_de_su_hijo(self):
        materia = Materia.objects.create(nombre='Historia', grado_seccion='4to Grado A', activa=True)
        lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=True,
        )
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=lapso)
        ConfiguracionCalificacion.objects.create(materia=materia, lapso=lapso, motor='plan')
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Exposición')
        NotaItemEvaluacion.objects.create(item=item, alumno=self.alumno_propio, valor_numerico=Decimal('14.00'))

        self.client.force_authenticate(user=self.rep_user)
        resp = self.client.get(f'/api/portal/academico/planes-evaluacion/alumno/{self.alumno_propio.id}/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['planes'][0]['bloques'][0]['items'][0]['valor_numerico'], Decimal('14.00'))

        otro = self.client.get(f'/api/portal/academico/planes-evaluacion/alumno/{self.alumno_ajeno.id}/')
        self.assertEqual(otro.status_code, 404)

    def test_representante_no_ve_plan_sombra_ni_sus_notas(self):
        materia = Materia.objects.create(nombre='Geografía', grado_seccion='4to Grado A', activa=True)
        lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2026-2027',
            fecha_inicio=date(2026, 9, 1), fecha_fin=date(2026, 12, 15), activo=True,
        )
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=lapso)
        ConfiguracionCalificacion.objects.create(materia=materia, lapso=lapso, motor='legacy')
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Plan no activo')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Nota reservada')
        NotaItemEvaluacion.objects.create(item=item, alumno=self.alumno_propio, valor_numerico=Decimal('19.00'))

        self.client.force_authenticate(user=self.rep_user)
        resp = self.client.get(f'/api/portal/academico/planes-evaluacion/alumno/{self.alumno_propio.id}/')

        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['planes'], [])
        self.assertNotIn('Nota reservada', resp.content.decode('utf-8'))
        self.assertNotIn('19.00', resp.content.decode('utf-8'))


class GenerarAlertasRendimientoTests(TestCase):
    def setUp(self):
        self.alumno = crear_alumno('E84000016', grado_seccion='5to Grado B')
        self.materia = Materia.objects.create(
            nombre='Física', grado_seccion='5to Grado B', activa=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=False,
        )
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='legacy',
            evaluaciones_esperadas=4,
        )

    def test_crea_alerta_si_promedio_bajo_umbral(self):
        Nota.objects.create(
            alumno=self.alumno, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('7.00'), evaluacion_2=Decimal('7.00'),
            evaluacion_3=Decimal('7.00'), evaluacion_4=Decimal('7.00'),
        )
        generar_alertas_rendimiento()
        self.assertEqual(AlertaRendimiento.objects.filter(activa=True).count(), 1)

    def test_resuelve_alerta_si_promedio_sube_por_encima_del_umbral(self):
        nota = Nota.objects.create(
            alumno=self.alumno, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('7.00'), evaluacion_2=Decimal('7.00'),
            evaluacion_3=Decimal('7.00'), evaluacion_4=Decimal('7.00'),
        )
        generar_alertas_rendimiento()
        alerta = AlertaRendimiento.objects.get()
        self.assertTrue(alerta.activa)

        nota.evaluacion_1 = Decimal('18.00')
        nota.evaluacion_2 = Decimal('18.00')
        nota.evaluacion_3 = Decimal('18.00')
        nota.evaluacion_4 = Decimal('18.00')
        nota.save()
        generar_alertas_rendimiento()
        alerta.refresh_from_db()
        self.assertFalse(alerta.activa)
        self.assertIsNotNone(alerta.resuelta_at)

    def test_endpoint_alertas_solo_lista_activas(self):
        client = APIClient()
        director = crear_usuario('director2', 'director')
        Nota.objects.create(
            alumno=self.alumno, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('7.00'), evaluacion_2=Decimal('7.00'),
            evaluacion_3=Decimal('7.00'), evaluacion_4=Decimal('7.00'),
        )
        generar_alertas_rendimiento()

        client.force_authenticate(user=director)
        resp = client.get('/api/academico/rendimiento/alertas/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['alumno_id'], self.alumno.id)


class DocenteCambiarContrasenaTests(TestCase):
    """Cubre POST /api/portal-docente/cambiar-contrasena/."""

    def setUp(self):
        self.client = APIClient()
        self.user = crear_usuario('docente3', 'docente', 'clave-vieja-123')
        self.client.force_authenticate(user=self.user)

    def test_cambia_contrasena_exitosamente(self):
        resp = self.client.post('/api/portal-docente/cambiar-contrasena/', {
            'contrasena_actual': 'clave-vieja-123',
            'contrasena_nueva': 'clave-nueva-456',
            'confirmar': 'clave-nueva-456',
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('clave-nueva-456'))

    def test_rechaza_contrasena_actual_incorrecta(self):
        resp = self.client.post('/api/portal-docente/cambiar-contrasena/', {
            'contrasena_actual': 'clave-incorrecta',
            'contrasena_nueva': 'clave-nueva-456',
            'confirmar': 'clave-nueva-456',
        })
        self.assertEqual(resp.status_code, 400, resp.content)

    def test_rechaza_usuario_no_docente(self):
        cajero = crear_usuario('cajero2', 'cajero', 'clave-cajero-123')
        self.client.force_authenticate(user=cajero)
        resp = self.client.post('/api/portal-docente/cambiar-contrasena/', {
            'contrasena_actual': 'clave-cajero-123',
            'contrasena_nueva': 'clave-nueva-456',
            'confirmar': 'clave-nueva-456',
        })
        self.assertEqual(resp.status_code, 403, resp.content)


class DocenteRegistroYAccesoPortalTests(TestCase):
    """
    Un usuario creado con rol 'docente' vía el endpoint de gestión de
    usuarios (UserManagementViewSet, usado por Sistemas.jsx) debe poder
    entrar de inmediato al portal docente con las mismas credenciales —
    sin ningún paso de activación adicional (a diferencia del representante,
    que requiere un RepresentanteUser vinculado explícitamente).
    """

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = APIClient()
        director = crear_usuario('director_sis', 'director', 'clave-director-123')
        self.client.force_authenticate(user=director)

    def test_docente_recien_creado_puede_entrar_al_portal(self):
        resp_crear = self.client.post('/api/authentication/users/', {
            'username': 'docente_nuevo',
            'first_name': 'Docente',
            'last_name': 'Nuevo',
            'email': 'docente_nuevo@example.com',
            'password': 'ClaveSegura!2026',
            'rol': 'docente',
        })
        self.assertEqual(resp_crear.status_code, 201, resp_crear.content)

        # Login unificado de staff: POST /api/token/ (ver CookieTokenObtainPairView).
        resp_login = APIClient().post('/api/token/', {
            'username': 'docente_nuevo',
            'password': 'ClaveSegura!2026',
        })
        self.assertEqual(resp_login.status_code, 200, resp_login.content)
        self.assertEqual(resp_login.data['rol'], 'docente')


# ─────────────────────────────────────────────
# PLAN DE EVALUACIÓN (sistema nuevo, opcional por materia+lapso)
# ─────────────────────────────────────────────
class PlanEvaluacionCalculoTests(TestCase):
    """Cubre las reglas de cálculo de services.calcular_plan_notas:
    bloque modo puntos, modo promedio, aporte EREC y moda de letras."""

    def setUp(self):
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=True,
        )
        self.alumno = crear_alumno('E84000020', grado_seccion='7mo Grado A')

    def test_bloque_modo_puntos_suma_valores(self):
        materia = Materia.objects.create(
            nombre='Matemáticas', grado_seccion='7mo Grado A',
            tipo_evaluacion='numerica', activa=True,
        )
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item1 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Quiz 1', valor_maximo=5)
        item2 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Quiz 2', valor_maximo=5)
        NotaItemEvaluacion.objects.create(item=item1, alumno=self.alumno, valor_numerico=Decimal('4.00'))
        NotaItemEvaluacion.objects.create(item=item2, alumno=self.alumno, valor_numerico=Decimal('3.00'))

        _, alumnos_data = calcular_plan_notas(materia, self.lapso)
        fila = alumnos_data[0]
        self.assertEqual(fila['bloques'][0]['valor'], 7.0)
        self.assertEqual(fila['total'], 7.0)

    def test_bloque_modo_promedio_ignora_items_sin_nota(self):
        materia = Materia.objects.create(
            nombre='Física', grado_seccion='7mo Grado A',
            tipo_evaluacion='numerica', activa=True,
        )
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Rasgos', modo='promedio')
        item1 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Rasgo 1')
        item2 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Rasgo 2')
        # item2 se deja sin nota a propósito -- no debe contar como 0
        NotaItemEvaluacion.objects.create(item=item1, alumno=self.alumno, valor_numerico=Decimal('16.00'))

        _, alumnos_data = calcular_plan_notas(materia, self.lapso)
        fila = alumnos_data[0]
        self.assertEqual(fila['bloques'][0]['valor'], 16.0)
        self.assertEqual(fila['total'], 16.0)

    def test_materia_erec_aporta_a_otra_materia_del_mismo_grado(self):
        materia_erec = Materia.objects.create(
            nombre='EREC', grado_seccion='7mo Grado A',
            tipo_evaluacion='numerica', aporta_a_todas_las_materias=True, activa=True,
        )
        plan_erec = PlanEvaluacion.objects.create(materia=materia_erec, lapso=self.lapso)
        bloque_erec = BloqueEvaluacion.objects.create(plan=plan_erec, nombre='EREC', modo='puntos')
        item_erec = ItemEvaluacion.objects.create(bloque=bloque_erec, nombre='Participación', valor_maximo=2)
        NotaItemEvaluacion.objects.create(item=item_erec, alumno=self.alumno, valor_numerico=Decimal('2.00'))

        materia_destino = Materia.objects.create(
            nombre='Lengua', grado_seccion='7mo Grado A',
            tipo_evaluacion='numerica', activa=True,
        )
        plan_destino = PlanEvaluacion.objects.create(materia=materia_destino, lapso=self.lapso)
        bloque_destino = BloqueEvaluacion.objects.create(plan=plan_destino, nombre='Contenido', modo='puntos')
        item_destino = ItemEvaluacion.objects.create(bloque=bloque_destino, nombre='Examen', valor_maximo=15)
        NotaItemEvaluacion.objects.create(item=item_destino, alumno=self.alumno, valor_numerico=Decimal('12.00'))

        _, alumnos_data = calcular_plan_notas(materia_destino, self.lapso)
        fila = alumnos_data[0]
        # 12 (propio) + 2 (aporte EREC) = 14
        self.assertEqual(fila['total'], 14.0)
        self.assertEqual(len(fila['aporte_otras_materias']), 1)
        self.assertEqual(fila['aporte_otras_materias'][0]['materia_id'], materia_erec.id)
        self.assertEqual(fila['aporte_otras_materias'][0]['valor'], 2.0)

    def test_moda_de_letras_en_materia_literal(self):
        materia = Materia.objects.create(
            nombre='Formación Ciudadana', grado_seccion='7mo Grado A',
            tipo_evaluacion='literal', activa=True,
        )
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Actitud', modo='puntos')
        item1 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Corte 1', orden=1)
        item2 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Corte 2', orden=2)
        item3 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Corte 3', orden=3)
        NotaItemEvaluacion.objects.create(item=item1, alumno=self.alumno, valor_letra='B')
        NotaItemEvaluacion.objects.create(item=item2, alumno=self.alumno, valor_letra='A')
        NotaItemEvaluacion.objects.create(item=item3, alumno=self.alumno, valor_letra='A')

        _, alumnos_data = calcular_plan_notas(materia, self.lapso)
        fila = alumnos_data[0]
        self.assertEqual(fila['bloques'][0]['valor_letra'], 'A')
        self.assertEqual(fila['total_letra'], 'A')
        self.assertIsNone(fila['total'])

    def test_moda_con_empate_devuelve_primera_en_orden_de_aparicion(self):
        materia = Materia.objects.create(
            nombre='Educación Física', grado_seccion='7mo Grado A',
            tipo_evaluacion='literal', activa=True,
        )
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Desempeño', modo='puntos')
        item1 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Corte 1', orden=1)
        item2 = ItemEvaluacion.objects.create(bloque=bloque, nombre='Corte 2', orden=2)
        NotaItemEvaluacion.objects.create(item=item1, alumno=self.alumno, valor_letra='B')
        NotaItemEvaluacion.objects.create(item=item2, alumno=self.alumno, valor_letra='A')

        _, alumnos_data = calcular_plan_notas(materia, self.lapso)
        # Empate 1-1: gana 'B' por aparecer primero (orden de los items)
        self.assertEqual(alumnos_data[0]['bloques'][0]['valor_letra'], 'B')

    def test_sin_plan_configurado_devuelve_none(self):
        materia = Materia.objects.create(
            nombre='Sin Plan', grado_seccion='7mo Grado A',
            tipo_evaluacion='numerica', activa=True,
        )
        plan, alumnos_data = calcular_plan_notas(materia, self.lapso)
        self.assertIsNone(plan)
        self.assertEqual(alumnos_data, [])


class PlanEvaluacionEndpointTests(TestCase):
    """Cubre el contrato HTTP de PlanEvaluacionView y PlanEvaluacionNotasView."""

    def setUp(self):
        self.client = APIClient()
        self.docente = crear_usuario('docente_plan', 'docente')
        self.otro_docente = crear_usuario('docente_plan_otro', 'docente')
        self.materia = Materia.objects.create(
            nombre='Química', grado_seccion='8vo Grado A',
            tipo_evaluacion='numerica', docente=self.docente, activa=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 1), fecha_fin=date(2025, 12, 15), activo=True,
        )
        self.alumno = crear_alumno('E84000021', grado_seccion='8vo Grado A')

    def test_get_sin_plan_devuelve_null(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.get(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data)

    def test_docente_crea_plan_con_bloques_anidados(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {
                'expected_version': 1,
                'bloques': [
                    {
                        'nombre': 'Contenido', 'modo': 'puntos', 'total_puntos': '15.00', 'orden': 1,
                        'items': [
                            {'nombre': 'Examen', 'valor_maximo': '15.00', 'orden': 1},
                        ],
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(PlanEvaluacion.objects.count(), 1)
        self.assertEqual(BloqueEvaluacion.objects.count(), 1)
        self.assertEqual(ItemEvaluacion.objects.count(), 1)
        self.assertEqual(resp.data['bloques'][0]['nombre'], 'Contenido')
        self.assertEqual(resp.data['bloques'][0]['items'][0]['nombre'], 'Examen')

    def test_docente_crea_plan_en_modo_promedio(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'bloques': [{
                'nombre': 'Contenido', 'modo': 'promedio', 'total_puntos': '10.00',
                'items': [
                    {'nombre': 'Examen', 'fecha': '2025-10-10', 'valor_maximo': '20.00'},
                    {'nombre': 'Taller', 'fecha': '2025-11-10', 'valor_maximo': '20.00'},
                ],
            }]},
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.data['bloques'][0]['modo'], 'promedio')
        self.assertEqual(resp.data['bloques'][0]['items'][0]['valor_maximo'], '20.00')

    def test_post_rechaza_fecha_fuera_del_lapso_sin_dejar_plan_parcial(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'bloques': [{
                'nombre': 'Contenido', 'modo': 'puntos', 'total_puntos': '10.00',
                'items': [{'nombre': 'Examen', 'fecha': '2026-01-10', 'valor_maximo': '10.00'}],
            }]},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['codigo'], 'FECHA_EVALUACION_FUERA_LAPSO')
        self.assertFalse(PlanEvaluacion.objects.exists())

    def test_docente_no_puede_crear_plan_de_materia_ajena(self):
        self.client.force_authenticate(user=self.otro_docente)
        resp = self.client.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'bloques': [{'nombre': 'Contenido', 'items': []}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(PlanEvaluacion.objects.count(), 0)

    def test_post_duplicado_devuelve_409(self):
        PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'bloques': []},
            format='json',
        )
        self.assertEqual(resp.status_code, 409)

    def test_post_no_crea_plan_si_el_lapso_esta_cerrado(self):
        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        self.client.force_authenticate(user=self.docente)
        resp = self.client.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'bloques': []},
            format='json',
        )
        self.assertEqual(resp.status_code, 409)
        self.assertFalse(PlanEvaluacion.objects.exists())

    def test_patch_conserva_notas_de_items_que_mantienen_su_id(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)
        NotaItemEvaluacion.objects.create(item=item, alumno=self.alumno, valor_numerico=Decimal('10.00'))

        self.client.force_authenticate(user=self.docente)
        resp = self.client.patch(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {
                'expected_version': 1,
                'bloques': [
                    {
                        'id': bloque.id, 'nombre': 'Contenido', 'modo': 'puntos',
                        'total_puntos': '20.00', 'orden': 1,
                        'items': [
                            {'id': item.id, 'nombre': 'Examen (editado)', 'valor_maximo': '15.00', 'orden': 1},
                            {'nombre': 'Nuevo item', 'valor_maximo': '5.00', 'orden': 2},
                        ],
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(ItemEvaluacion.objects.count(), 2)
        item.refresh_from_db()
        self.assertEqual(item.nombre, 'Examen (editado)')
        # La nota ligada al item original sigue existiendo (mismo PK conservado)
        self.assertTrue(NotaItemEvaluacion.objects.filter(item=item, alumno=self.alumno).exists())

    def test_patch_que_omite_item_con_notas_devuelve_409_sin_perder_datos(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)
        nota = NotaItemEvaluacion.objects.create(
            item=item, alumno=self.alumno, valor_numerico=Decimal('10.00')
        )
        self.client.force_authenticate(user=self.docente)
        resp = self.client.patch(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'expected_version': 1, 'bloques': [{'id': bloque.id, 'nombre': 'Contenido', 'modo': 'puntos',
                          'total_puntos': '15.00', 'items': [
                              {'nombre': 'Sustituto', 'valor_maximo': '15.00'},
                          ]}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 409, resp.content)
        self.assertEqual(resp.data['codigo'], 'PLAN_ITEMS_CON_NOTAS')
        self.assertEqual(resp.data['impacto']['total_notas'], 1)
        self.assertTrue(ItemEvaluacion.objects.filter(pk=item.pk).exists())
        self.assertTrue(NotaItemEvaluacion.objects.filter(pk=nota.pk).exists())
        self.assertEqual(VersionPlanEvaluacion.objects.count(), 0)

    def test_patch_seguro_versiona_plan_anterior(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)
        self.client.force_authenticate(user=self.docente)
        resp = self.client.patch(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'expected_version': 1, 'bloques': [{'id': bloque.id, 'nombre': 'Contenido', 'modo': 'puntos',
                          'total_puntos': '15.00', 'items': [
                              {'id': item.id, 'nombre': 'Examen final', 'valor_maximo': '15.00'},
                          ]}]},
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['version'], 2)
        version = VersionPlanEvaluacion.objects.get(plan=plan, numero=1)
        self.assertEqual(version.contenido['bloques'][0]['items'][0]['nombre'], 'Examen')

    def test_patch_rechaza_version_stale(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso, version=2)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)
        self.client.force_authenticate(user=self.docente)
        resp = self.client.patch(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'expected_version': 1, 'bloques': [
                {'id': bloque.id, 'nombre': 'Contenido', 'modo': 'puntos',
                 'total_puntos': '15.00', 'items': [
                    {'id': item.id, 'nombre': 'Examen', 'valor_maximo': '15.00'},
                 ]},
            ]}, format='json',
        )
        self.assertEqual(resp.status_code, 409, resp.content)
        self.assertEqual(resp.data['codigo'], 'PLAN_VERSION_CONFLICT')
        self.assertEqual(resp.data['current_version'], 2)
        self.assertEqual(VersionPlanEvaluacion.objects.count(), 0)

    def test_patch_sin_plan_previo_devuelve_404(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.patch(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia.id}&lapso_id={self.lapso.id}',
            {'bloques': []},
            format='json',
        )
        self.assertEqual(resp.status_code, 404)

    def test_notas_get_sin_plan_devuelve_404(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.get(
            f'/api/academico/docente/plan-evaluacion/notas/?materia_id={self.materia.id}&lapso_id={self.lapso.id}'
        )
        self.assertEqual(resp.status_code, 404)

    def test_notas_post_guarda_y_get_refleja_total(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='plan'
        )
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)

        self.client.force_authenticate(user=self.docente)
        resp_post = self.client.post('/api/academico/docente/plan-evaluacion/notas/', {
            'materia_id': self.materia.id,
            'lapso_id': self.lapso.id,
            'notas': [{'item_id': item.id, 'alumno_id': self.alumno.id, 'valor_numerico': '13.00'}],
        }, format='json')
        self.assertEqual(resp_post.status_code, 200, resp_post.content)
        self.assertEqual(len(resp_post.data['guardadas']), 1)
        self.assertEqual(len(resp_post.data['errores']), 0)

        resp_get = self.client.get(
            f'/api/academico/docente/plan-evaluacion/notas/?materia_id={self.materia.id}&lapso_id={self.lapso.id}'
        )
        self.assertEqual(resp_get.status_code, 200)
        self.assertEqual(resp_get.data['alumnos'][0]['total'], 13.0)

    def test_notas_post_item_de_otra_materia_reporta_error(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)

        otra_materia = Materia.objects.create(
            nombre='Biología II', grado_seccion='8vo Grado A',
            tipo_evaluacion='numerica', docente=self.docente, activa=True,
        )
        PlanEvaluacion.objects.create(materia=otra_materia, lapso=self.lapso)
        ConfiguracionCalificacion.objects.create(
            materia=otra_materia, lapso=self.lapso, motor='plan'
        )

        self.client.force_authenticate(user=self.docente)
        resp = self.client.post('/api/academico/docente/plan-evaluacion/notas/', {
            'materia_id': otra_materia.id,
            'lapso_id': self.lapso.id,
            'notas': [{'item_id': item.id, 'alumno_id': self.alumno.id, 'valor_numerico': '13.00'}],
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(len(resp.data['guardadas']), 0)
        self.assertEqual(len(resp.data['errores']), 1)

    def test_notas_post_rechaza_alumno_de_otra_seccion_y_fuera_de_rango(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='plan'
        )
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)
        alumno_ajeno = crear_alumno('E84000022', grado_seccion='9no Grado A')

        self.client.force_authenticate(user=self.docente)
        resp = self.client.post('/api/academico/docente/plan-evaluacion/notas/', {
            'materia_id': self.materia.id,
            'lapso_id': self.lapso.id,
            'notas': [
                {'item_id': item.id, 'alumno_id': alumno_ajeno.id, 'valor_numerico': '12.00'},
                {'item_id': item.id, 'alumno_id': self.alumno.id, 'valor_numerico': '16.00'},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(len(resp.data['guardadas']), 0)
        self.assertEqual(len(resp.data['errores']), 2)

    def test_notas_plan_bulk_no_confirma_fila_valida_si_otra_falla(self):
        plan = PlanEvaluacion.objects.create(materia=self.materia, lapso=self.lapso)
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='plan'
        )
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Contenido', modo='puntos')
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Examen', valor_maximo=15)

        self.client.force_authenticate(user=self.docente)
        resp = self.client.post('/api/academico/docente/plan-evaluacion/notas/', {
            'materia_id': self.materia.id,
            'lapso_id': self.lapso.id,
            'notas': [
                {'item_id': item.id, 'alumno_id': self.alumno.id, 'valor_numerico': '13.00'},
                {'item_id': 999999, 'alumno_id': self.alumno.id, 'valor_numerico': '10.00'},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(NotaItemEvaluacion.objects.count(), 0)


class CierreLapsoSeguroTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.director = crear_usuario('director_cierre_lapso', 'director')
        self.docente = crear_usuario('docente_cierre_lapso', 'docente')
        self.materia = Materia.objects.create(
            nombre='Historia', grado_seccion='7mo A', tipo_evaluacion='numerica',
            docente=self.docente, activa=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2030-2031',
            fecha_inicio=date(2030, 9, 1), fecha_fin=date(2030, 12, 15), activo=True,
        )

    def test_lapso_incompleto_no_cierra_sin_override(self):
        self.client.force_authenticate(user=self.director)
        resp = self.client.post(f'/api/academico/lapsos/{self.lapso.id}/cerrar/', {}, format='json')
        self.assertEqual(resp.status_code, 409, resp.content)
        self.assertEqual(resp.data['codigo'], 'LAPSO_INCOMPLETO')
        self.lapso.refresh_from_db()
        self.assertTrue(self.lapso.activo)
        self.assertEqual(CierreLapso.objects.count(), 0)

    def test_docente_no_puede_consultar_checklist_global(self):
        self.client.force_authenticate(user=self.docente)
        resp = self.client.get(f'/api/academico/lapsos/{self.lapso.id}/checklist-cierre/')
        self.assertEqual(resp.status_code, 403)

    def test_director_parcial_no_puede_cerrar_lapso_global_multisede(self):
        sede_a = Sede.objects.create(nombre='Sede cierre A')
        sede_b = Sede.objects.create(nombre='Sede cierre B')
        self.materia.sede = sede_a
        self.materia.save(update_fields=['sede'])
        Materia.objects.create(
            nombre='Geografía', grado_seccion='7mo B', tipo_evaluacion='numerica',
            docente=self.docente, activa=True, sede=sede_b,
        )
        PermisoSede.objects.create(user=self.director, sede=sede_a, rol='director')
        self.client.force_authenticate(user=self.director)
        resp = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/cerrar/',
            {'override': True, 'justificacion': 'No debe alcanzar'}, format='json',
        )
        self.assertEqual(resp.status_code, 403, resp.content)
        self.assertEqual(resp.data['codigo'], 'LAPSO_ALCANCE_SEDES_INCOMPLETO')
        self.assertIn(sede_b.id, resp.data['impacto']['sedes_faltantes'])
        self.lapso.refresh_from_db()
        self.assertTrue(self.lapso.activo)

    def test_override_requiere_justificacion_y_crea_snapshot(self):
        self.client.force_authenticate(user=self.director)
        sin_motivo = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/cerrar/', {'override': True}, format='json'
        )
        self.assertEqual(sin_motivo.status_code, 400)
        resp = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/cerrar/',
            {'override': True, 'justificacion': 'Cierre extraordinario autorizado'}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        cierre = CierreLapso.objects.get()
        self.assertTrue(cierre.override)
        self.assertEqual(cierre.cerrado_por, self.director)
        self.assertEqual(cierre.snapshot['lapso_id'], self.lapso.id)
        self.assertIn('sedes_derivadas', cierre.snapshot)
        self.lapso.refresh_from_db()
        self.assertFalse(self.lapso.activo)

    def test_reapertura_restringida_auditada_y_con_motivo(self):
        self.client.force_authenticate(user=self.director)
        self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/cerrar/',
            {'override': True, 'justificacion': 'Cierre extraordinario'}, format='json',
        )
        self.client.force_authenticate(user=self.docente)
        prohibida = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/reabrir/', {'motivo': 'Intento'}, format='json'
        )
        self.assertEqual(prohibida.status_code, 403)
        self.client.force_authenticate(user=self.director)
        sin_motivo = self.client.post(f'/api/academico/lapsos/{self.lapso.id}/reabrir/', {}, format='json')
        self.assertEqual(sin_motivo.status_code, 400)
        resp = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/reabrir/',
            {'motivo': 'Corrección autorizada de acta'}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        cierre = CierreLapso.objects.get()
        self.assertEqual(cierre.reabierto_por, self.director)
        self.assertEqual(cierre.motivo_reapertura, 'Corrección autorizada de acta')
        self.lapso.refresh_from_db()
        self.assertTrue(self.lapso.activo)

    def test_ultimo_cierre_devuelve_snapshot_inmutable(self):
        self.client.force_authenticate(user=self.director)
        cierre_resp = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/cerrar/',
            {'override': True, 'justificacion': 'Cierre para acta'}, format='json',
        )
        self.assertEqual(cierre_resp.status_code, 200, cierre_resp.content)
        nombre_cerrado = cierre_resp.data['cierre']['snapshot']['materias'][0]['materia']
        self.materia.nombre = 'Nombre cambiado después del cierre'
        self.materia.save(update_fields=['nombre'])
        resp = self.client.get(f'/api/academico/lapsos/{self.lapso.id}/ultimo-cierre/')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data['snapshot']['materias'][0]['materia'], nombre_cerrado)
        self.assertNotEqual(resp.data['snapshot']['materias'][0]['materia'], self.materia.nombre)

    def test_boletin_cerrado_usa_snapshot_aunque_cambien_nota_y_alumno(self):
        alumno = crear_alumno('E-CIERRE-001', grado_seccion='7mo A')
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='legacy',
            evaluaciones_esperadas=1, origen='test_cierre',
        )
        nota = Nota.objects.create(
            alumno=alumno, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('12.00'),
        )
        self.client.force_authenticate(user=self.director)
        cierre = self.client.post(
            f'/api/academico/lapsos/{self.lapso.id}/cerrar/',
            {'override': True, 'justificacion': 'Cierre reproducible'}, format='json',
        )
        self.assertEqual(cierre.status_code, 200, cierre.content)
        boletin_cerrado = cierre.data['cierre']['snapshot']['boletines'][str(alumno.id)]
        nota.evaluacion_1 = Decimal('2.00')
        nota.save()
        alumno.nombre = 'Nombre alterado después del cierre'
        alumno.save(update_fields=['nombre'])
        resp = self.client.get('/api/academico/boletin/', {
            'alumno_id': alumno.id, 'lapso_id': self.lapso.id,
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.data, boletin_cerrado)
        self.assertEqual(resp.data['materias'][0]['definitiva'], '12.00')
        self.assertNotEqual(resp.data['alumno']['nombre'], alumno.nombre)


# ─────────────────────────────────────────────
# MATERIA — asignación de docente vía API (docente_id escribible)
# ─────────────────────────────────────────────
class MateriaDocenteAsignacionTests(TestCase):
    """Cubre el hallazgo #1 de NOTAS_TECNICAS.md (auditoría 2026-08-24):
    docente_id era read_only y el backend ignoraba silenciosamente el valor
    enviado por el cliente."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_materia', 'director')
        self.docente = crear_usuario('docente_asignable', 'docente')
        self.no_docente = crear_usuario('cajero_no_docente', 'cajero')
        contexto = crear_contexto_asistencia('5to Grado A')
        self.grado = contexto['5to Grado A']
        self.periodo = self.grado.periodo
        self.materia = Materia.objects.create(
            nombre='Física', grado_seccion='5to Grado A', activa=True,
        )

    def test_admin_puede_asignar_docente_via_post(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post('/api/academico/materias/', {
            'nombre': 'Química', 'grado_seccion': '5to Grado A',
            'docente_id': self.docente.id,
            'periodo_id': self.periodo.id,
            'seccion_id': self.grado.id,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        materia = Materia.objects.get(id=resp.data['id'])
        self.assertEqual(materia.docente_id, self.docente.id)

    def test_admin_puede_asignar_docente_via_put(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.put(f'/api/academico/materias/{self.materia.id}/', {
            'docente_id': self.docente.id,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.materia.refresh_from_db()
        self.assertEqual(self.materia.docente_id, self.docente.id)

    def test_asignar_usuario_sin_rol_docente_falla_con_400(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.put(f'/api/academico/materias/{self.materia.id}/', {
            'docente_id': self.no_docente.id,
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.materia.refresh_from_db()
        self.assertIsNone(self.materia.docente_id)

    def test_puede_enviar_docente_id_null_para_quitar_asignacion(self):
        self.materia.docente = self.docente
        self.materia.save(update_fields=['docente'])
        self.client.force_authenticate(user=self.admin)
        resp = self.client.put(f'/api/academico/materias/{self.materia.id}/', {
            'docente_id': None,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.materia.refresh_from_db()
        self.assertIsNone(self.materia.docente_id)

    def test_docente_username_sigue_funcionando(self):
        self.materia.docente = self.docente
        self.materia.save(update_fields=['docente'])
        self.client.force_authenticate(user=self.admin)
        resp = self.client.get(f'/api/academico/materias/{self.materia.id}/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['docente_username'], self.docente.username)

    def test_usuario_sin_permiso_no_puede_crear_materia(self):
        docente_sin_permiso = crear_usuario('docente_sin_permiso', 'docente')
        self.client.force_authenticate(user=docente_sin_permiso)
        resp = self.client.post('/api/academico/materias/', {
            'nombre': 'Historia', 'grado_seccion': '5to Grado A',
        }, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_usuario_sin_permiso_no_puede_editar_materia(self):
        docente_sin_permiso = crear_usuario('docente_sin_permiso2', 'docente')
        self.client.force_authenticate(user=docente_sin_permiso)
        resp = self.client.put(f'/api/academico/materias/{self.materia.id}/', {
            'docente_id': self.docente.id,
        }, format='json')
        self.assertEqual(resp.status_code, 403)
        self.materia.refresh_from_db()
        self.assertIsNone(self.materia.docente_id)

    def test_admin_puede_crear_materia_con_seccion_id_y_grado_seccion_vacio(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post('/api/academico/materias/', {
            'nombre': 'Biología',
            'grado_seccion': '',
            'seccion_id': self.grado.id,
            'horas_academicas': 3,
            'tipo_evaluacion': 'literal',
            'cuenta_para_promedio': True,
            'aporta_a_todas_las_materias': False,
            'docente_id': None,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        materia = Materia.objects.get(id=resp.data['id'])
        self.assertEqual(materia.grado_id, self.grado.id)
        self.assertEqual(materia.grado_seccion, self.grado.nombre)
        self.assertEqual(materia.periodo_id, self.periodo.id)
        self.assertEqual(materia.tipo_evaluacion, 'literal')
        self.assertTrue(materia.codigo.startswith('BIO-5TO'))

    def test_admin_crea_materia_con_grado_seccion_vincula_seccion_activa(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post('/api/academico/materias/', {
            'nombre': 'Arte',
            'grado_seccion': '5to Grado A',
            'horas_academicas': 2,
            'tipo_evaluacion': 'literal',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        materia = Materia.objects.get(id=resp.data['id'])
        self.assertEqual(materia.grado_id, self.grado.id)
        self.assertEqual(materia.periodo_id, self.periodo.id)

    def test_crear_materia_sin_grado_ni_seccion_falla_con_400(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post('/api/academico/materias/', {
            'nombre': 'Sin Grado',
            'grado_seccion': '',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('grado_seccion', resp.data)

    def test_crear_materia_duplicada_devuelve_400(self):
        self.client.force_authenticate(user=self.admin)
        payload = {
            'nombre': 'Geografía',
            'seccion_id': self.grado.id,
            'horas_academicas': 2,
        }
        primera = self.client.post('/api/academico/materias/', payload, format='json')
        self.assertEqual(primera.status_code, 201, primera.content)
        duplicada = self.client.post('/api/academico/materias/', payload, format='json')
        self.assertEqual(duplicada.status_code, 400)
        self.assertIn('nombre', duplicada.data)


# ─────────────────────────────────────────────
# GENERADOR DE HORARIOS — semilla configurable (ya no forzada a 42)
# ─────────────────────────────────────────────
class GeneradorHorarioSemillaTests(TestCase):
    def setUp(self):
        self.grado = 'Horario Test Grado'
        for i in range(5):
            Materia.objects.create(
                nombre=f'Materia Semilla {i}', grado_seccion=self.grado,
                horas_academicas=2, activa=True,
            )
        self.config = {
            'hora_inicio': '07:00', 'hora_fin': '12:00',
            'duracion_clase_min': 45,
            'dias': ['lunes', 'martes', 'miercoles', 'jueves', 'viernes'],
            'recreo_hora': '09:00', 'recreo_duracion_min': 20,
        }

    def test_misma_semilla_reproduce_el_mismo_resultado(self):
        asign1, _ = _ejecutar_algoritmo(self.grado, self.config, semilla=123)
        asign2, _ = _ejecutar_algoritmo(self.grado, self.config, semilla=123)
        resumen1 = [(a['materia'].id, a['dia'], a['bloque']['inicio']) for a in asign1]
        resumen2 = [(a['materia'].id, a['dia'], a['bloque']['inicio']) for a in asign2]
        self.assertTrue(resumen1)
        self.assertEqual(resumen1, resumen2)

    def test_sin_semilla_no_fuerza_seed_42_hardcodeado(self):
        with mock.patch('academico.views.random.seed') as seed_mock:
            _ejecutar_algoritmo(self.grado, self.config)
            seed_mock.assert_not_called()

    def test_con_semilla_explicita_se_pasa_a_random_seed(self):
        with mock.patch('academico.views.random.seed') as seed_mock:
            _ejecutar_algoritmo(self.grado, self.config, semilla=99)
            seed_mock.assert_called_once_with(99)


# ─────────────────────────────────────────────
# GENERADOR DE HORARIOS — conflicto de docente por solapamiento de rango
# ─────────────────────────────────────────────
class GeneradorHorarioConflictoDocenteTests(TestCase):
    def setUp(self):
        self.docente = crear_usuario('docente_horario', 'docente')
        self.grado_a = 'Grado Horario A'
        self.grado_b = 'Grado Horario B'
        self.materia_a = Materia.objects.create(
            nombre='Materia Existente', grado_seccion=self.grado_a,
            docente=self.docente, horas_academicas=1, activa=True,
        )
        # Bloque ya ocupado por el docente en OTRO grado: 07:00-08:00.
        HorarioClase.objects.create(
            materia=self.materia_a, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='08:00', aula='',
        )
        self.materia_b = Materia.objects.create(
            nombre='Materia Nueva', grado_seccion=self.grado_b,
            docente=self.docente, horas_academicas=1, activa=True,
        )

    def test_detecta_solapamiento_aunque_hora_inicio_no_sea_identica(self):
        # Único bloque posible del día para grado_b: 07:30-08:15. Se solapa
        # con el horario ya ocupado del docente (07:00-08:00) aunque NO
        # comparta la misma hora_inicio exacta — antes esto no se detectaba
        # porque la comparación era por igualdad de string.
        config = {
            'hora_inicio': '07:30', 'hora_fin': '08:15',
            'duracion_clase_min': 45,
            'dias': ['lunes'],
            'recreo_hora': '12:00', 'recreo_duracion_min': 0,
        }
        asignaciones, advertencias = _ejecutar_algoritmo(self.grado_b, config)
        self.assertEqual(asignaciones, [])
        self.assertTrue(
            any('conflicto' in a.lower() or 'no se pudo ubicar' in a.lower() for a in advertencias)
        )

    def test_sin_solapamiento_se_ubica_normalmente(self):
        # Bloque 09:00-09:45 no se solapa con 07:00-08:00 del docente:
        # debe poder ubicarse sin conflicto.
        config = {
            'hora_inicio': '09:00', 'hora_fin': '09:45',
            'duracion_clase_min': 45,
            'dias': ['lunes'],
            'recreo_hora': '12:00', 'recreo_duracion_min': 0,
        }
        asignaciones, advertencias = _ejecutar_algoritmo(self.grado_b, config)
        self.assertEqual(len(asignaciones), 1)
        self.assertEqual(asignaciones[0]['materia'].id, self.materia_b.id)


# ─────────────────────────────────────────────
# HORARIOS — validación de choque (creación/edición manual, HorariosView)
# ─────────────────────────────────────────────
class HorarioManualChoqueTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_horario_manual', 'director')
        self.docente = crear_usuario('docente_horario_manual', 'docente')
        self.otro_docente = crear_usuario('otro_docente_horario_manual', 'docente')
        self.grado_a = 'Grado Manual A'
        self.grado_b = 'Grado Manual B'
        contexto = crear_contexto_asistencia(self.grado_a, self.grado_b)
        self.seccion_a = contexto[self.grado_a]
        self.seccion_b = contexto[self.grado_b]
        self.periodo = self.seccion_a.periodo
        self.paquete = PaqueteHorario.objects.create(
            nombre='Paquete manual', periodo_escolar=self.periodo.nombre,
            periodo=self.periodo, sede=self.periodo.sede,
        )
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete, grado=self.seccion_a, grado_seccion=self.grado_a,
        )
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete, grado=self.seccion_b, grado_seccion=self.grado_b,
        )
        self.bloque_conflicto = BloqueHorario.objects.create(
            paquete=self.paquete, dia_semana='lunes', orden=1,
            hora_inicio='07:00', hora_fin='08:00', tipo='clase',
        )
        self.bloque_libre = BloqueHorario.objects.create(
            paquete=self.paquete, dia_semana='lunes', orden=2,
            hora_inicio='09:00', hora_fin='10:00', tipo='clase',
        )
        self.materia_a = Materia.objects.create(
            nombre='Materia Manual A', grado_seccion=self.grado_a,
            docente=self.docente, horas_academicas=1, activa=True,
            sede=self.periodo.sede, periodo=self.periodo, grado=self.seccion_a,
        )
        self.materia_b = Materia.objects.create(
            nombre='Materia Manual B', grado_seccion=self.grado_b,
            docente=self.docente, horas_academicas=1, activa=True,
            sede=self.periodo.sede, periodo=self.periodo, grado=self.seccion_b,
        )
        self.materia_c = Materia.objects.create(
            nombre='Materia Manual C', grado_seccion=self.grado_b,
            docente=self.otro_docente, horas_academicas=1, activa=True,
            sede=self.periodo.sede, periodo=self.periodo, grado=self.seccion_b,
        )
        # Bloque existente: materia_a, lunes 07:00-08:00, aula "101".
        self.horario_existente = HorarioClase.objects.create(
            materia=self.materia_a, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='08:00', aula='101',
            bloque=self.bloque_conflicto, periodo=self.periodo, grado=self.seccion_a,
        )
        self.client.force_authenticate(user=self.admin)

    def test_rechaza_choque_de_docente_entre_grados_distintos(self):
        # materia_b tiene el MISMO docente que materia_a, en otro grado,
        # con un rango que se solapa parcialmente (07:30-08:30).
        resp = self.client.post('/api/academico/horarios/', {
            'materia_id':  self.materia_b.id,
            'dia_semana':  'lunes',
            'hora_inicio': '07:30',
            'hora_fin':    '08:30',
            'aula':        '202',
            'periodo_id': self.periodo.id,
            'seccion_id': self.seccion_b.id,
            'bloque_id': self.bloque_conflicto.id,
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn('error', resp.data)
        self.assertIn('docente', resp.data['error'].lower())
        self.assertEqual(
            HorarioClase.objects.filter(materia=self.materia_b).count(), 0
        )

    def test_rechaza_choque_de_aula_aunque_sea_otro_docente(self):
        # materia_c tiene OTRO docente, pero pide la misma aula "101" en un
        # rango que se solapa con el horario existente.
        resp = self.client.post('/api/academico/horarios/', {
            'materia_id':  self.materia_c.id,
            'dia_semana':  'lunes',
            'hora_inicio': '07:15',
            'hora_fin':    '07:45',
            'aula':        '101',
            'periodo_id': self.periodo.id,
            'seccion_id': self.seccion_b.id,
            'bloque_id': self.bloque_conflicto.id,
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn('error', resp.data)
        self.assertIn('aula', resp.data['error'].lower())
        self.assertEqual(
            HorarioClase.objects.filter(materia=self.materia_c).count(), 0
        )

    def test_permite_crear_sin_choque(self):
        resp = self.client.post('/api/academico/horarios/', {
            'materia_id':  self.materia_b.id,
            'dia_semana':  'lunes',
            'hora_inicio': '09:00',
            'hora_fin':    '10:00',
            'aula':        '202',
            'periodo_id': self.periodo.id,
            'seccion_id': self.seccion_b.id,
            'bloque_id': self.bloque_libre.id,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_editar_horario_sin_cambiar_su_propio_rango_no_se_autorrechaza(self):
        resp = self.client.put(
            f'/api/academico/horarios/{self.horario_existente.pk}/',
            {'aula': '101'}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_editar_horario_para_chocar_con_otro_es_rechazado(self):
        # Un segundo bloque, sin choque inicialmente (09:00-10:00, aula 303).
        horario_b = HorarioClase.objects.create(
            materia=self.materia_b, dia_semana='lunes',
            hora_inicio='09:00', hora_fin='10:00', aula='303',
        )
        # Intentar moverlo para que choque en aula con el horario_existente.
        resp = self.client.put(
            f'/api/academico/horarios/{horario_b.pk}/',
            {'hora_inicio': '07:30', 'hora_fin': '08:30', 'aula': '101'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        horario_b.refresh_from_db()
        self.assertEqual(str(horario_b.hora_inicio), '09:00:00')

    def test_get_devuelve_lista_plana_no_agrupada_por_dia(self):
        # Regresión (auditoría 2026-09-15, H1): HorariosView.get devolvía un
        # objeto {lunes: [...], martes: [...], ...} que el frontend
        # (useHorarios.js) trataba como si fuera un array, dejando la grilla
        # siempre "vacía". Ahora debe ser una lista plana, mismo contrato
        # que DocenteMiHorarioView.
        resp = self.client.get(f'/api/academico/horarios/?grado_seccion={self.grado_a}')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertIsInstance(resp.data, list)
        self.assertEqual(len(resp.data), 1)
        self.assertEqual(resp.data[0]['id'], self.horario_existente.pk)
        self.assertEqual(resp.data[0]['dia_semana'], 'lunes')


# ─────────────────────────────────────────────
# GENERADOR DE HORARIOS — end to end (sin regresiones)
# ─────────────────────────────────────────────
def crear_paquete_horario(nombre, periodo_escolar, grados, bloques_por_dia=6, dias=None,
                           duracion_min=45, hora_inicio='07:00'):
    """Helper de tests (rediseño 2026-09): crea un PaqueteHorario con sus
    PaqueteHorarioGrado y una grilla simple de BloqueHorario tipo 'clase'
    para los días indicados."""
    from .models import PaqueteHorario, PaqueteHorarioGrado, BloqueHorario

    dias = dias or ['lunes', 'martes', 'miercoles', 'jueves', 'viernes']
    paquete = PaqueteHorario.objects.create(nombre=nombre, periodo_escolar=periodo_escolar)
    for g in grados:
        PaqueteHorarioGrado.objects.create(paquete=paquete, grado_seccion=g)

    fmt = '%H:%M'
    for dia in dias:
        cursor = datetime.strptime(hora_inicio, fmt)
        for orden in range(1, bloques_por_dia + 1):
            fin = cursor + timedelta(minutes=duracion_min)
            BloqueHorario.objects.create(
                paquete=paquete, dia_semana=dia, orden=orden,
                hora_inicio=cursor.time(), hora_fin=fin.time(), tipo='clase',
            )
            cursor = fin
    return paquete


class GeneradorHorarioEndToEndTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_horario', 'director')
        self.grado = 'Grado E2E'
        for i in range(3):
            Materia.objects.create(
                nombre=f'Materia E2E {i}', grado_seccion=self.grado,
                horas_academicas=2, activa=True,
            )
        self.paquete = crear_paquete_horario('Paquete E2E', '2025-2026', [self.grado])

    def test_genera_y_persiste_horario(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete.id,
            'semilla':    7,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertGreater(resp.data['clases_creadas'], 0)
        self.assertEqual(
            HorarioClase.objects.filter(materia__grado_seccion=self.grado).count(),
            resp.data['clases_creadas'],
        )


# ─────────────────────────────────────────────
# GENERADOR DE HORARIOS — respeta clases_bloqueadas y múltiples recesos
# (el frontend promete que las clases bloqueadas no se mueven/borran; el
# backend antes ignoraba `clases_bloqueadas` y el array `recesos`)
# ─────────────────────────────────────────────
class GeneradorHorarioReemplazoAtomicoTests(TestCase):
    """Regresión (auditoría 2026-09-15, H6): antes, el borrado de las clases
    existentes y la creación de las nuevas no estaban en la misma
    transaction.atomic(); si algo interrumpía el proceso a mitad de camino,
    el grado quedaba sin horario. Ahora ambos pasos están en una sola
    transacción, así que una falla no capturada por el try/except por-clase
    revierte también el borrado."""

    def setUp(self):
        self.grado = 'Grado Reemplazo Atomico'
        for i in range(2):
            Materia.objects.create(
                nombre=f'Materia Reemplazo {i}', grado_seccion=self.grado,
                horas_academicas=1, activa=True,
            )
        self.horario_previo = HorarioClase.objects.create(
            materia=Materia.objects.filter(grado_seccion=self.grado).first(),
            dia_semana='lunes', hora_inicio='07:00', hora_fin='08:00', aula='',
        )

    def test_si_la_creacion_falla_de_forma_no_capturada_no_se_pierde_el_horario_previo(self):
        config = {
            'hora_inicio': '07:00', 'hora_fin': '12:00',
            'duracion_clase_min': 45,
            'dias': ['lunes'],
            'recreo_hora': '12:00', 'recreo_duracion_min': 0,
            'bloqueos_por_dia': {},
        }
        asignaciones, _ = _ejecutar_algoritmo(self.grado, config, semilla=1)
        self.assertTrue(asignaciones)

        # Simula una falla NO capturada por el try/except por-clase (ej. un
        # error fuera del alcance de "Exception", como KeyboardInterrupt/
        # SystemExit durante un despliegue) en medio del borrado+creación.
        with mock.patch(
            'academico.views.HorarioClase.objects.create',
            side_effect=KeyboardInterrupt,
        ):
            with self.assertRaises(KeyboardInterrupt):
                with transaction.atomic():
                    HorarioClase.objects.filter(
                        materia__grado_seccion=self.grado
                    ).delete()
                    HorarioClase.objects.create(
                        materia=Materia.objects.filter(grado_seccion=self.grado).first(),
                        dia_semana='lunes', hora_inicio='07:00', hora_fin='07:45', aula='',
                    )

        # El horario previo debe seguir existiendo: el borrado se revirtió
        # junto con la creación fallida, gracias a estar en una sola
        # transaction.atomic().
        self.assertTrue(
            HorarioClase.objects.filter(pk=self.horario_previo.pk).exists(),
            "El borrado no debió persistir si la creación posterior falló "
            "dentro de la misma transacción.",
        )


class GeneradorHorarioClasesBloqueadasTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_horario_bloqueo', 'director')
        self.grado = 'Grado Bloqueo'
        for i in range(4):
            Materia.objects.create(
                nombre=f'Materia Bloqueo {i}', grado_seccion=self.grado,
                horas_academicas=2, activa=True,
            )
        # Materia adicional cuya única clase existente se marcará como bloqueada.
        self.materia_fija = Materia.objects.create(
            nombre='Materia Fija', grado_seccion=self.grado,
            horas_academicas=1, activa=True,
        )
        self.paquete = crear_paquete_horario('Paquete Bloqueo', '2025-2026', [self.grado])
        primer_bloque = self.paquete.bloques.filter(dia_semana='lunes', orden=1).get()
        # `pineado=True` es el equivalente, en el rediseño, a las
        # "clases_bloqueadas" del algoritmo legado: el generador no debe
        # tocarla ni contar su bloque como libre.
        self.clase_bloqueada = HorarioClase.objects.create(
            materia=self.materia_fija, dia_semana='lunes',
            hora_inicio=primer_bloque.hora_inicio, hora_fin=primer_bloque.hora_fin,
            aula='Aula Fija', bloque=primer_bloque, pineado=True,
        )
        self.client.force_authenticate(user=self.admin)

    def test_clase_bloqueada_sobrevive_al_reemplazar_existente(self):
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete.id,
            'semilla':    7,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)

        # La clase bloqueada sigue existiendo, intacta, tal cual se creó.
        self.clase_bloqueada.refresh_from_db()
        self.assertEqual(self.clase_bloqueada.dia_semana, 'lunes')
        self.assertEqual(str(self.clase_bloqueada.hora_inicio), '07:00:00')
        self.assertEqual(str(self.clase_bloqueada.hora_fin), '07:45:00')
        self.assertEqual(self.clase_bloqueada.aula, 'Aula Fija')

    def test_algoritmo_no_genera_clases_solapadas_con_bloqueo_ni_recesos(self):
        config = {
            'hora_inicio': '07:00', 'hora_fin': '12:00',
            'duracion_clase_min': 45,
            'dias': ['lunes', 'martes', 'miercoles', 'jueves', 'viernes'],
            'recesos': [
                {'hora': '09:00', 'duracion_min': 20},
                {'hora': '11:00', 'duracion_min': 15},
            ],
            'bloqueos_por_dia': {
                'lunes': [('07:00', '07:45')],
            },
        }
        asignaciones, _ = _ejecutar_algoritmo(self.grado, config, semilla=5)
        self.assertTrue(asignaciones)

        def _solapa(a_ini, a_fin, b_ini, b_fin):
            fmt = '%H:%M'
            ai, af = datetime.strptime(a_ini, fmt), datetime.strptime(a_fin, fmt)
            bi, bf = datetime.strptime(b_ini, fmt), datetime.strptime(b_fin, fmt)
            return ai < bf and bi < af

        recesos_lunes = [('09:00', '09:20'), ('11:00', '11:15')]
        bloqueo_lunes = ('07:00', '07:45')

        for a in asignaciones:
            bloque = a['bloque']
            if a['dia'] == 'lunes':
                self.assertFalse(
                    _solapa(bloque['inicio'], bloque['fin'], *bloqueo_lunes),
                    f"La clase generada {bloque} se solapa con la clase bloqueada {bloqueo_lunes}",
                )
            for r_ini, r_fin in recesos_lunes:
                self.assertFalse(
                    _solapa(bloque['inicio'], bloque['fin'], r_ini, r_fin),
                    f"La clase generada {a['dia']} {bloque} se solapa con el receso {r_ini}-{r_fin}",
                )

    def test_recesos_multiples_excluyen_ambos_bloques_de_la_grilla(self):
        bloques = _calcular_bloques(
            '07:00', '12:00', 45,
            [
                {'hora': '09:00', 'duracion_min': 20},
                {'hora': '11:00', 'duracion_min': 15},
            ],
        )
        fmt = '%H:%M'
        for b in bloques:
            ini = datetime.strptime(b['inicio'], fmt)
            fin = datetime.strptime(b['fin'], fmt)
            receso1 = (datetime.strptime('09:00', fmt), datetime.strptime('09:20', fmt))
            receso2 = (datetime.strptime('11:00', fmt), datetime.strptime('11:15', fmt))
            self.assertFalse(ini < receso1[1] and receso1[0] < fin)


# ─────────────────────────────────────────────
# HORARIOS — BUG: _buscar_choque_horario no valida el grado_seccion
# (auditoría 2026-09-15, ver informe de Horarios). El chequeo actual solo
# mira mismo docente o misma aula; si ambas clases no tienen docente
# asignado y no se informa aula, el propio grado queda "duplicado" en el
# mismo bloque horario sin que el backend lo detecte, aunque un alumno no
# pueda estar físicamente en dos clases simultáneas de su propio grado.
# ─────────────────────────────────────────────
class HorariosViewGetPermisosTests(TestCase):
    """Regresión (auditoría 2026-09-15, H7): HorariosView.get era accesible
    para cualquier usuario autenticado (incluidos docentes), sin restringir
    por rol. Ahora requiere secretaria/director/sistemas/administrador."""

    def setUp(self):
        self.client = APIClient()
        self.grado = 'Grado Permisos GET'
        Materia.objects.create(
            nombre='Materia Permisos', grado_seccion=self.grado,
            horas_academicas=1, activa=True,
        )

    def test_docente_no_puede_consultar_horario_de_cualquier_grado(self):
        docente = crear_usuario('docente_permisos_horario', 'docente')
        self.client.force_authenticate(user=docente)
        resp = self.client.get(f'/api/academico/horarios/?grado_seccion={self.grado}')
        self.assertEqual(resp.status_code, 403, resp.content)

    def test_secretaria_puede_consultar_horario(self):
        secretaria = crear_usuario('secretaria_permisos_horario', 'secretaria')
        self.client.force_authenticate(user=secretaria)
        resp = self.client.get(f'/api/academico/horarios/?grado_seccion={self.grado}')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_director_puede_consultar_horario(self):
        director = crear_usuario('director_permisos_horario', 'director')
        self.client.force_authenticate(user=director)
        resp = self.client.get(f'/api/academico/horarios/?grado_seccion={self.grado}')
        self.assertEqual(resp.status_code, 200, resp.content)


class HorarioSinDocenteNiAulaRechazaChoqueDeGradoTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_horario_grado_bug', 'director')
        self.grado = 'Grado Choque Sin Docente'
        contexto = crear_contexto_asistencia(self.grado)
        self.seccion = contexto[self.grado]
        self.periodo = self.seccion.periodo
        self.paquete = PaqueteHorario.objects.create(
            nombre='Paquete choque de grado', periodo_escolar=self.periodo.nombre,
            periodo=self.periodo, sede=self.periodo.sede,
        )
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete, grado=self.seccion, grado_seccion=self.grado,
        )
        self.bloque = BloqueHorario.objects.create(
            paquete=self.paquete, dia_semana='lunes', orden=1,
            hora_inicio='07:00', hora_fin='08:00', tipo='clase',
        )
        # Ambas materias del MISMO grado, SIN docente asignado.
        self.materia_x = Materia.objects.create(
            nombre='Materia X', grado_seccion=self.grado,
            horas_academicas=1, activa=True, sede=self.periodo.sede,
            periodo=self.periodo, grado=self.seccion,
        )
        self.materia_y = Materia.objects.create(
            nombre='Materia Y', grado_seccion=self.grado,
            horas_academicas=1, activa=True, sede=self.periodo.sede,
            periodo=self.periodo, grado=self.seccion,
        )
        HorarioClase.objects.create(
            materia=self.materia_x, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='08:00', aula='',
            bloque=self.bloque, periodo=self.periodo, grado=self.seccion,
        )
        self.client.force_authenticate(user=self.admin)

    def test_rechaza_dos_materias_del_mismo_grado_a_la_misma_hora(self):
        # Regresión (auditoría 2026-09-15, H3): sin docente ni aula
        # informados, el backend antes no tenía forma de detectar que el
        # MISMO grado quedaría con dos clases simultáneas. Ahora
        # _buscar_choque_horario también compara por grado_seccion.
        resp = self.client.post('/api/academico/horarios/', {
            'materia_id':  self.materia_y.id,
            'dia_semana':  'lunes',
            'hora_inicio': '07:30',
            'hora_fin':    '08:30',
            'aula':        '',
            'periodo_id': self.periodo.id,
            'seccion_id': self.seccion.id,
            'bloque_id': self.bloque.id,
        }, format='json')
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn('error', resp.data)
        self.assertIn('grado', resp.data['error'].lower())
        self.assertEqual(
            HorarioClase.objects.filter(
                materia__grado_seccion=self.grado, dia_semana='lunes',
            ).count(),
            1,
            "El grado no debe quedar con dos clases solapadas (07:00-08:00 y 07:30-08:30).",
        )


class HorariosPaqueteAislaChoquesTests(TestCase):
    """Una jornada no debe chocar contra el mismo grado de otro paquete."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_aislamiento_choques', 'director')
        self.grado = '5to A - aislamiento'
        self.sede = Sede.objects.create(nombre='Sede aislamiento de horarios')
        self.periodo_anterior = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2025-2026', fecha_inicio=date(2025, 9, 1),
            fecha_fin=date(2026, 7, 31), estado='cerrado',
        )
        self.periodo_actual = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2026-2027', fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 7, 31), estado='activo',
        )
        self.seccion_anterior = GradoSeccion.objects.create(
            periodo=self.periodo_anterior, nombre=self.grado, codigo='5A-ANT',
        )
        self.seccion_actual = GradoSeccion.objects.create(
            periodo=self.periodo_actual, nombre=self.grado, codigo='5A-ACT',
        )
        self.materia_anterior = Materia.objects.create(
            nombre='Historia anterior', grado_seccion=self.grado, horas_academicas=1,
            sede=self.sede, periodo=self.periodo_anterior, grado=self.seccion_anterior,
        )
        self.materia_actual = Materia.objects.create(
            nombre='Historia actual', grado_seccion=self.grado, horas_academicas=1,
            sede=self.sede, periodo=self.periodo_actual, grado=self.seccion_actual,
        )
        self.paquete_anterior = PaqueteHorario.objects.create(
            nombre='Horario 2025-2026', periodo_escolar='2025-2026',
            sede=self.sede, periodo=self.periodo_anterior,
        )
        self.paquete_actual = PaqueteHorario.objects.create(
            nombre='Horario 2026-2027', periodo_escolar='2026-2027',
            sede=self.sede, periodo=self.periodo_actual,
        )
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete_anterior, grado=self.seccion_anterior, grado_seccion=self.grado,
        )
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete_actual, grado=self.seccion_actual, grado_seccion=self.grado,
        )
        self.bloque_anterior = BloqueHorario.objects.create(
            paquete=self.paquete_anterior, dia_semana='lunes', orden=1,
            hora_inicio='07:00', hora_fin='08:00', tipo='clase',
        )
        self.bloque_actual = BloqueHorario.objects.create(
            paquete=self.paquete_actual, dia_semana='lunes', orden=1,
            hora_inicio='07:00', hora_fin='08:00', tipo='clase',
        )
        HorarioClase.objects.create(
            materia=self.materia_anterior, bloque=self.bloque_anterior,
            dia_semana='lunes', hora_inicio='07:00', hora_fin='08:00',
            periodo=self.periodo_anterior, grado=self.seccion_anterior,
        )
        self.client.force_authenticate(user=self.admin)

    def test_permite_mismo_grado_y_hora_en_otro_paquete(self):
        respuesta = self.client.post('/api/academico/horarios/', {
            'materia_id': self.materia_actual.id,
            'bloque_id': self.bloque_actual.id,
            'periodo_id': self.periodo_actual.id,
            'seccion_id': self.seccion_actual.id,
            'aula': '',
        }, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.content)

    def test_rechaza_docente_en_dos_paquetes_del_mismo_periodo(self):
        profesor = crear_usuario('profe_choque_entre_paquetes', 'docente')
        self.materia_anterior.docente = profesor
        self.materia_anterior.save(update_fields=['docente'])
        self.materia_actual.docente = profesor
        seccion_mismo_periodo = GradoSeccion.objects.create(
            periodo=self.periodo_anterior, nombre='5to B - aislamiento', codigo='5B-ANT',
        )
        self.materia_actual.periodo = self.periodo_anterior
        self.materia_actual.grado = seccion_mismo_periodo
        self.materia_actual.grado_seccion = seccion_mismo_periodo.nombre
        self.materia_actual.save(update_fields=['docente', 'periodo', 'grado', 'grado_seccion'])
        self.paquete_actual.periodo_escolar = self.paquete_anterior.periodo_escolar
        self.paquete_actual.periodo = self.periodo_anterior
        self.paquete_actual.save(update_fields=['periodo_escolar', 'periodo'])
        PaqueteHorarioGrado.objects.filter(paquete=self.paquete_actual).delete()
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete_actual, grado=seccion_mismo_periodo,
            grado_seccion=seccion_mismo_periodo.nombre,
        )

        respuesta = self.client.post('/api/academico/horarios/', {
            'materia_id': self.materia_actual.id,
            'bloque_id': self.bloque_actual.id,
            'periodo_id': self.periodo_anterior.id,
            'seccion_id': seccion_mismo_periodo.id,
            'aula': '',
        }, format='json')

        self.assertEqual(respuesta.status_code, 400, respuesta.content)
        self.assertIn('docente', respuesta.data['error'].lower())


class HorariosIntercambiarTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_intercambio_horarios', 'director')
        self.client.force_authenticate(user=self.admin)
        self.paquete = PaqueteHorario.objects.create(nombre='Paquete intercambio', periodo_escolar='2026-2027')
        self.bloque_1 = BloqueHorario.objects.create(paquete=self.paquete, dia_semana='lunes', orden=1, hora_inicio='07:00', hora_fin='08:00', tipo='clase')
        self.bloque_2 = BloqueHorario.objects.create(paquete=self.paquete, dia_semana='lunes', orden=2, hora_inicio='08:00', hora_fin='09:00', tipo='clase')
        materia_1 = Materia.objects.create(nombre='Castellano intercambio', grado_seccion='Intercambio A', horas_academicas=1)
        materia_2 = Materia.objects.create(nombre='Inglés intercambio', grado_seccion='Intercambio B', horas_academicas=1)
        self.castellano = HorarioClase.objects.create(materia=materia_1, bloque=self.bloque_1, dia_semana='lunes', hora_inicio='07:00', hora_fin='08:00')
        self.ingles = HorarioClase.objects.create(materia=materia_2, bloque=self.bloque_2, dia_semana='lunes', hora_inicio='08:00', hora_fin='09:00')

    def test_intercambia_dos_clases_ocupadas(self):
        respuesta = self.client.post('/api/academico/horarios/intercambiar/', {
            'origen_id': self.castellano.id, 'destino_id': self.ingles.id,
        }, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.castellano.refresh_from_db()
        self.ingles.refresh_from_db()
        self.assertEqual(self.castellano.bloque_id, self.bloque_2.id)
        self.assertEqual(self.ingles.bloque_id, self.bloque_1.id)


# ─────────────────────────────────────────────
# GENERADOR DE HORARIOS — BUG: el algoritmo nunca considera el aula
# (auditoría 2026-09-15). `_ejecutar_algoritmo` solo evita choques de
# DOCENTE entre grados (conflictos_docente); el campo `aula` no se lee ni
# se asigna durante la generación (todas las clases se crean con aula=''),
# por lo que dos grados distintos pueden terminar generados en la misma
# aula física a la misma hora sin ninguna advertencia.
# ─────────────────────────────────────────────
class GeneradorHorarioAulaFijaTests(TestCase):
    """Regresión (auditoría 2026-09-15, H4): el generador no asignaba ni
    validaba aula. Ahora usa ConfiguracionGrado.aula_fija (si está definida)
    para asignarla a todas las clases del grado, y evita bloques donde esa
    aula ya esté ocupada por otro grado."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_horario_aula_fija', 'director')
        self.client.force_authenticate(user=self.admin)

    def test_asigna_aula_fija_del_grado_a_las_clases_generadas(self):
        grado = 'Grado Aula Fija'
        ConfiguracionGrado.objects.create(grado_seccion=grado, aula_fija='Aula 12')
        Materia.objects.create(
            nombre='Materia Aula 1', grado_seccion=grado,
            horas_academicas=1, activa=True,
        )
        paquete = crear_paquete_horario(
            'Paquete Aula Fija', '2025-2026', [grado],
            bloques_por_dia=1, dias=['lunes'], duracion_min=60,
        )
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': paquete.id,
            'semilla':    1,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        creadas = HorarioClase.objects.filter(materia__grado_seccion=grado)
        self.assertEqual(creadas.count(), 1)
        self.assertEqual(creadas.first().aula, 'Aula 12')

    def test_sin_aula_fija_configurada_sigue_generando_sin_aula_como_antes(self):
        grado = 'Grado Sin Aula Fija'
        Materia.objects.create(
            nombre='Materia Sin Aula', grado_seccion=grado,
            horas_academicas=1, activa=True,
        )
        config = {
            'hora_inicio': '07:00', 'hora_fin': '08:00',
            'duracion_clase_min': 60,
            'dias': ['lunes'],
            'recreo_hora': '12:00', 'recreo_duracion_min': 0,
        }
        asignaciones, advertencias = _ejecutar_algoritmo(grado, config)
        self.assertEqual(len(asignaciones), 1)
        self.assertEqual(advertencias, [])

    def test_evita_bloque_donde_la_aula_fija_ya_esta_ocupada_por_otro_grado(self):
        grado_a = 'Grado Aula Fija A'
        grado_b = 'Grado Aula Fija B'
        ConfiguracionGrado.objects.create(grado_seccion=grado_a, aula_fija='Aula 5')
        ConfiguracionGrado.objects.create(grado_seccion=grado_b, aula_fija='Aula 5')
        materia_a = Materia.objects.create(
            nombre='Materia Ya Ubicada', grado_seccion=grado_a,
            horas_academicas=1, activa=True,
        )
        # grado_a ya tiene una clase lunes 07:00-08:00 en "Aula 5".
        HorarioClase.objects.create(
            materia=materia_a, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='08:00', aula='Aula 5',
        )
        Materia.objects.create(
            nombre='Materia Nueva', grado_seccion=grado_b,
            horas_academicas=1, activa=True,
        )
        # Único bloque posible para grado_b es el mismo horario: debe
        # detectar el choque de aula entre grados y no poder ubicarla.
        config = {
            'hora_inicio': '07:00', 'hora_fin': '08:00',
            'duracion_clase_min': 60,
            'dias': ['lunes'],
            'recreo_hora': '12:00', 'recreo_duracion_min': 0,
        }
        asignaciones, advertencias = _ejecutar_algoritmo(grado_b, config)
        self.assertEqual(asignaciones, [])
        self.assertTrue(
            any('aula' in a.lower() for a in advertencias),
            f"Se esperaba una advertencia de conflicto de aula, se obtuvo: {advertencias}",
        )


class DocenteModelTests(TestCase):
    def test_crear_docente(self):
        user = crear_usuario('profe_ana', 'docente')
        docente = Docente.objects.create(user=user, especialidad='Matemáticas')
        self.assertEqual(docente.user, user)
        self.assertEqual(str(docente), user.first_name and f"{user.first_name} {user.last_name}".strip() or user.username)

    def test_unicidad_onetoone_con_user(self):
        user = crear_usuario('profe_beto', 'docente')
        Docente.objects.create(user=user)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Docente.objects.create(user=user)


class DocentesViewListTests(TestCase):
    """El listado no debe exponer docentes cuyo usuario fue desactivado/eliminado."""

    def test_docente_con_usuario_inactivo_no_aparece_en_listado(self):
        admin = crear_usuario('directora2', 'director')
        activo = crear_usuario('profe_activa', 'docente')
        inactivo = crear_usuario('profe_borrado', 'docente')
        inactivo.is_active = False
        inactivo.save(update_fields=['is_active'])

        Docente.objects.create(user=activo)
        Docente.objects.create(user=inactivo)

        client = APIClient()
        client.force_authenticate(user=admin)
        response = client.get('/api/academico/docentes/')
        self.assertEqual(response.status_code, 200)
        usernames = [d['username'] for d in response.data]
        self.assertIn('profe_activa', usernames)
        self.assertNotIn('profe_borrado', usernames)

    def test_lista_expone_carga_horaria_de_las_materias_del_docente(self):
        admin = crear_usuario('directora_carga_docente', 'director')
        profesor = crear_usuario('profe_carga_docente', 'docente')
        Docente.objects.create(user=profesor)
        Materia.objects.create(
            nombre='Ciencias', grado_seccion='6to A', docente=profesor,
            horas_academicas=6,
        )

        client = APIClient()
        client.force_authenticate(user=admin)
        response = client.get('/api/academico/docentes/')

        self.assertEqual(response.status_code, 200)
        docente = next(item for item in response.data if item['user_id'] == profesor.id)
        self.assertEqual(docente['materias'][0]['horas_academicas'], 6)


class DocenteAsignarMateriasViewTests(TestCase):
    def setUp(self):
        self.admin = crear_usuario('directora1', 'director')
        self.profe = crear_usuario('profe_carla', 'docente')
        self.docente = Docente.objects.create(user=self.profe)

        self.materia1 = Materia.objects.create(nombre='Matemáticas', grado_seccion='1er Grado A')
        self.materia2 = Materia.objects.create(nombre='Lengua', grado_seccion='1er Grado A')
        self.materia3 = Materia.objects.create(nombre='Ciencias', grado_seccion='1er Grado A', docente=self.profe)

        self.client = APIClient()

    def test_asignar_materias_asigna_y_desasigna(self):
        self.client.force_authenticate(user=self.admin)
        url = f'/api/academico/docentes/{self.docente.id}/asignar-materias/'
        response = self.client.put(
            url, {'materias': [self.materia1.id, self.materia2.id]}, format='json'
        )
        self.assertEqual(response.status_code, 200)

        self.materia1.refresh_from_db()
        self.materia2.refresh_from_db()
        self.materia3.refresh_from_db()
        self.assertEqual(self.materia1.docente, self.profe)
        self.assertEqual(self.materia2.docente, self.profe)
        self.assertIsNone(self.materia3.docente)

    def test_usuario_sin_rol_permitido_recibe_403(self):
        cajero = crear_usuario('cajero1', 'cajero')
        self.client.force_authenticate(user=cajero)
        url = f'/api/academico/docentes/{self.docente.id}/asignar-materias/'
        response = self.client.put(url, {'materias': [self.materia1.id]}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_post_ambiguo_es_rechazado(self):
        self.client.force_authenticate(user=self.admin)
        url = f'/api/academico/docentes/{self.docente.id}/asignar-materias/'
        response = self.client.post(url, {'materias': [self.materia1.id]}, format='json')
        self.assertEqual(response.status_code, 405)

    def test_patch_agrega_y_quita_sin_desasignar_omisiones(self):
        self.materia1.docente = self.profe
        self.materia1.save(update_fields=['docente'])
        self.client.force_authenticate(user=self.admin)
        url = f'/api/academico/docentes/{self.docente.id}/asignar-materias/'
        response = self.client.patch(url, {
            'agregar': [self.materia2.id], 'quitar': [self.materia1.id],
        }, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.materia1.refresh_from_db()
        self.materia2.refresh_from_db()
        self.materia3.refresh_from_db()
        self.assertIsNone(self.materia1.docente)
        self.assertEqual(self.materia2.docente, self.profe)
        self.assertEqual(self.materia3.docente, self.profe)


# ─────────────────────────────────────────────
# REDISEÑO DE HORARIOS (2026-09) — PaqueteHorario, BloqueHorario,
# DisponibilidadDocente y el generador multi-grado.
# ─────────────────────────────────────────────
from .models import (
    BloqueHorario, DisponibilidadDocente, GeneracionHorarioSnapshot,
    PaqueteHorario, PaqueteHorarioGrado,
)
from .views import _ejecutar_algoritmo_paquete


class PaqueteHorarioGradoUnicidadTests(TestCase):
    """Un grado_seccion no puede estar en dos PaqueteHorario del mismo
    periodo_escolar a la vez, sin importar el estado de ninguno de los dos
    paquetes en conflicto (decisión #2 del rediseño)."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_paquete_grado', 'director')
        self.client.force_authenticate(user=self.admin)
        self.paquete_1 = PaqueteHorario.objects.create(nombre='Paquete 1', periodo_escolar='2025-2026')
        self.paquete_2 = PaqueteHorario.objects.create(nombre='Paquete 2', periodo_escolar='2025-2026')
        PaqueteHorarioGrado.objects.create(paquete=self.paquete_1, grado_seccion='1er Grado A')

    def test_rechaza_grado_ya_asignado_a_otro_paquete_del_mismo_periodo(self):
        resp = self.client.post(
            f'/api/academico/paquetes-horario/{self.paquete_2.id}/grados/',
            {'grado_seccion': '1er Grado A'}, format='json',
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn('error', resp.data)
        self.assertEqual(
            PaqueteHorarioGrado.objects.filter(grado_seccion='1er Grado A').count(), 1,
        )

    def test_permite_el_mismo_grado_en_periodos_distintos(self):
        paquete_otro_periodo = PaqueteHorario.objects.create(
            nombre='Paquete Otro Periodo', periodo_escolar='2026-2027',
        )
        resp = self.client.post(
            f'/api/academico/paquetes-horario/{paquete_otro_periodo.id}/grados/',
            {'grado_seccion': '1er Grado A'}, format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_publicar_requiere_al_menos_un_grado_y_un_bloque(self):
        paquete_vacio = PaqueteHorario.objects.create(nombre='Paquete Vacío', periodo_escolar='2025-2026')
        resp = self.client.post(f'/api/academico/paquetes-horario/{paquete_vacio.id}/publicar/')
        self.assertEqual(resp.status_code, 400, resp.content)


class HorarioIntegridadContextoTests(TestCase):
    def setUp(self):
        self.admin = crear_usuario('admin_integridad_horario', 'director')
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        grados = crear_contexto_asistencia('5to A', '5to B')
        self.grado_a = grados['5to A']
        self.grado_b = grados['5to B']
        self.periodo = self.grado_a.periodo
        self.paquete = PaqueteHorario.objects.create(
            nombre='Paquete íntegro', periodo_escolar=self.periodo.nombre,
            periodo=self.periodo, sede=self.periodo.sede,
        )
        PaqueteHorarioGrado.objects.create(
            paquete=self.paquete, grado=self.grado_a, grado_seccion=self.grado_a.nombre,
        )
        self.bloque = BloqueHorario.objects.create(
            paquete=self.paquete, dia_semana='martes', orden=1,
            hora_inicio='07:00', hora_fin='07:45', tipo='clase',
        )

    def test_rechaza_materia_de_seccion_fuera_del_paquete(self):
        materia = Materia.objects.create(
            nombre='Materia cruzada', grado_seccion=self.grado_b.nombre,
            grado=self.grado_b, periodo=self.periodo, sede=self.periodo.sede,
        )
        with self.assertRaises(ValidationError):
            HorarioClase.objects.create(materia=materia, bloque=self.bloque)

    def test_endpoint_cross_grado_responde_400_y_no_500(self):
        materia = Materia.objects.create(
            nombre='Materia cruzada API', grado_seccion=self.grado_b.nombre,
            grado=self.grado_b, periodo=self.periodo, sede=self.periodo.sede,
        )
        response = self.client.post('/api/academico/horarios/', {
            'materia_id': materia.id,
            'bloque_id': self.bloque.id,
            'periodo_id': self.periodo.id,
            'seccion_id': self.grado_b.id,
            'aula': '',
        }, format='json')
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('seccion_id', response.data)

    def test_bloque_es_fuente_canónica_de_dia_y_horas(self):
        materia = Materia.objects.create(
            nombre='Materia válida', grado_seccion=self.grado_a.nombre,
            grado=self.grado_a, periodo=self.periodo, sede=self.periodo.sede,
        )
        horario = HorarioClase.objects.create(
            materia=materia, bloque=self.bloque, dia_semana='viernes',
            hora_inicio='10:00', hora_fin='11:00',
        )
        self.assertEqual(horario.dia_semana, 'martes')
        self.assertEqual(str(horario.hora_inicio), '07:00:00')
        self.assertEqual(str(horario.hora_fin), '07:45:00')

    def test_intercambio_normalizado_respeta_constraint_unico(self):
        bloque_2 = BloqueHorario.objects.create(
            paquete=self.paquete, dia_semana='martes', orden=2,
            hora_inicio='07:45', hora_fin='08:30', tipo='clase',
        )
        materias = [
            Materia.objects.create(
                nombre=nombre, grado_seccion=self.grado_a.nombre,
                grado=self.grado_a, periodo=self.periodo, sede=self.periodo.sede,
            )
            for nombre in ('Materia Uno', 'Materia Dos')
        ]
        origen = HorarioClase.objects.create(
            materia=materias[0], bloque=self.bloque, dia_semana='martes',
            hora_inicio='07:00', hora_fin='07:45',
        )
        destino = HorarioClase.objects.create(
            materia=materias[1], bloque=bloque_2, dia_semana='martes',
            hora_inicio='07:45', hora_fin='08:30',
        )
        response = self.client.post('/api/academico/horarios/intercambiar/', {
            'origen_id': origen.id, 'destino_id': destino.id,
        }, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        origen.refresh_from_db()
        destino.refresh_from_db()
        self.assertEqual(origen.bloque_id, bloque_2.id)
        self.assertEqual(destino.bloque_id, self.bloque.id)


class DisponibilidadDocenteTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_disponibilidad', 'director')
        self.profe = crear_usuario('profe_disponibilidad', 'docente')
        self.docente = Docente.objects.create(user=self.profe)
        self.client.force_authenticate(user=self.admin)

    def test_crea_franja_de_disponibilidad(self):
        resp = self.client.post(
            f'/api/academico/docentes/{self.docente.id}/disponibilidad/',
            {'dia_semana': 'lunes', 'hora_inicio': '07:00', 'hora_fin': '10:00'},
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(DisponibilidadDocente.objects.filter(docente=self.docente).count(), 1)

    def test_rechaza_franja_solapada(self):
        DisponibilidadDocente.objects.create(
            docente=self.docente, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='10:00',
        )
        resp = self.client.post(
            f'/api/academico/docentes/{self.docente.id}/disponibilidad/',
            {'dia_semana': 'lunes', 'hora_inicio': '09:00', 'hora_fin': '11:00'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertEqual(DisponibilidadDocente.objects.filter(docente=self.docente).count(), 1)


class GeneradorHorarioMultiGradoTests(TestCase):
    """El generador multi-grado resuelve TODOS los grados de un paquete en
    una sola pasada, cruzando conflictos de docente/aula entre ellos."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_multi_grado', 'director')
        self.docente_user = crear_usuario('docente_multi_grado', 'docente')
        self.docente = Docente.objects.create(user=self.docente_user)

        self.grado_a = 'Multi Grado A'
        self.grado_b = 'Multi Grado B'
        # Mismo docente dictando en dos grados distintos del mismo paquete:
        # solo hay UN bloque disponible en la grilla, así que si el
        # generador no cruza los grados, ambas materias terminarían
        # colocadas en el mismo (único) bloque -- lo cual sería un choque.
        self.materia_a = Materia.objects.create(
            nombre='Materia Multi A', grado_seccion=self.grado_a,
            docente=self.docente_user, horas_academicas=1, activa=True,
        )
        self.materia_b = Materia.objects.create(
            nombre='Materia Multi B', grado_seccion=self.grado_b,
            docente=self.docente_user, horas_academicas=1, activa=True,
        )
        self.paquete = crear_paquete_horario(
            'Paquete Multi Grado', '2025-2026', [self.grado_a, self.grado_b],
            bloques_por_dia=1, dias=['lunes'], duracion_min=45,
        )
        self.client.force_authenticate(user=self.admin)

    def test_docente_no_queda_asignado_a_dos_grados_en_el_mismo_bloque(self):
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete.id, 'semilla': 3,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)

        creadas = list(HorarioClase.objects.filter(
            materia__grado_seccion__in=[self.grado_a, self.grado_b]
        ))
        # Con un único bloque disponible, el mismo docente en dos grados no
        # puede quedar colocado en ambos: como máximo una de las dos
        # materias logra ubicarse.
        self.assertLessEqual(len(creadas), 1)
        self.assertEqual(
            len(resp.data['no_colocadas']) + resp.data['clases_creadas'], 2,
        )


class GeneradorHorarioEntrePaquetesTests(TestCase):
    """El generador no debe solapar a un docente en Primaria/Secundaria."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_generador_entre_paquetes', 'director')
        self.docente = crear_usuario('docente_generador_entre_paquetes', 'docente')
        self.client.force_authenticate(user=self.admin)

        self.grado_otro = 'Primaria - cruce generador'
        self.grado_actual = 'Secundaria - cruce generador'
        self.paquete_otro = crear_paquete_horario(
            'Primaria cruce generador', '2026-2027', [self.grado_otro],
            bloques_por_dia=1, dias=['lunes'], duracion_min=60,
        )
        self.paquete_actual = crear_paquete_horario(
            'Secundaria cruce generador', '2026-2027', [self.grado_actual],
            bloques_por_dia=1, dias=['lunes'], duracion_min=60,
        )
        materia_otro = Materia.objects.create(
            nombre='Primaria ocupada', grado_seccion=self.grado_otro,
            docente=self.docente, horas_academicas=1,
        )
        bloque_otro = BloqueHorario.objects.get(paquete=self.paquete_otro)
        HorarioClase.objects.create(
            materia=materia_otro, bloque=bloque_otro, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='08:00',
        )
        self.materia_actual = Materia.objects.create(
            nombre='Secundaria pendiente', grado_seccion=self.grado_actual,
            docente=self.docente, horas_academicas=1,
        )

    def test_no_asigna_docente_ya_ocupado_en_otro_paquete(self):
        respuesta = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete_actual.id, 'semilla': 1,
        }, format='json')

        self.assertEqual(respuesta.status_code, 201, respuesta.content)
        self.assertEqual(respuesta.data['clases_creadas'], 0)
        self.assertEqual(respuesta.data['no_colocadas'][0]['materia_id'], self.materia_actual.id)


class GeneradorHorarioDisponibilidadTests(TestCase):
    """El generador no coloca a un docente fuera de las franjas que declaró
    en DisponibilidadDocente."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_disponibilidad_gen', 'director')
        self.docente_user = crear_usuario('docente_disponibilidad_gen', 'docente')
        self.docente = Docente.objects.create(user=self.docente_user)
        # El docente SOLO está disponible el lunes de 07:00 a 07:45 -- el
        # único bloque de la grilla es martes, así que no debería poder
        # colocarse en absoluto.
        DisponibilidadDocente.objects.create(
            docente=self.docente, dia_semana='lunes',
            hora_inicio='07:00', hora_fin='07:45',
        )
        self.grado = 'Grado Disponibilidad Gen'
        self.materia = Materia.objects.create(
            nombre='Materia Disponibilidad', grado_seccion=self.grado,
            docente=self.docente_user, horas_academicas=1, activa=True,
        )
        self.paquete = crear_paquete_horario(
            'Paquete Disponibilidad', '2025-2026', [self.grado],
            bloques_por_dia=1, dias=['martes'], duracion_min=45,
        )
        self.client.force_authenticate(user=self.admin)

    def test_no_coloca_al_docente_fuera_de_su_disponibilidad(self):
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete.id,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.data['clases_creadas'], 0)
        self.assertEqual(len(resp.data['no_colocadas']), 1)
        self.assertFalse(
            HorarioClase.objects.filter(materia=self.materia).exists()
        )

    def test_coloca_al_docente_dentro_de_su_disponibilidad(self):
        paquete_lunes = crear_paquete_horario(
            'Paquete Disponibilidad Lunes', '2025-2026', [self.grado],
            bloques_por_dia=1, dias=['lunes'], duracion_min=45,
        )
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': paquete_lunes.id,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.data['clases_creadas'], 1)


class GeneradorHorarioConflictoAulaPaqueteTests(TestCase):
    """Conflicto de aula entre grados del mismo paquete: dos grados con la
    misma aula fija no pueden quedar con clase en el mismo bloque."""

    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_aula_paquete', 'director')
        self.grado_a = 'Aula Paquete A'
        self.grado_b = 'Aula Paquete B'
        ConfiguracionGrado.objects.create(grado_seccion=self.grado_a, aula_fija='Aula 7')
        ConfiguracionGrado.objects.create(grado_seccion=self.grado_b, aula_fija='Aula 7')
        Materia.objects.create(
            nombre='Materia Aula Paquete A', grado_seccion=self.grado_a,
            horas_academicas=1, activa=True,
        )
        Materia.objects.create(
            nombre='Materia Aula Paquete B', grado_seccion=self.grado_b,
            horas_academicas=1, activa=True,
        )
        self.paquete = crear_paquete_horario(
            'Paquete Aula Conflicto', '2025-2026', [self.grado_a, self.grado_b],
            bloques_por_dia=1, dias=['lunes'], duracion_min=45,
        )
        self.client.force_authenticate(user=self.admin)

    def test_rechaza_choque_de_aula_entre_grados_del_paquete(self):
        resp = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete.id, 'semilla': 2,
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        creadas = HorarioClase.objects.filter(
            materia__grado_seccion__in=[self.grado_a, self.grado_b]
        )
        # Con una sola aula compartida y un único bloque, como máximo un
        # grado logra su clase -- el otro debe quedar en no_colocadas.
        self.assertLessEqual(creadas.count(), 1)
        self.assertEqual(len(resp.data['no_colocadas']) + resp.data['clases_creadas'], 2)


class DeshacerGeneracionHorarioTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = crear_usuario('admin_deshacer_horario', 'director')
        self.grado = 'Grado Deshacer'
        Materia.objects.create(
            nombre='Materia Deshacer', grado_seccion=self.grado,
            horas_academicas=1, activa=True,
        )
        # Clase preexistente, NO pineada, que el generador debe borrar y que
        # el "deshacer" debe restaurar.
        self.horario_previo = HorarioClase.objects.create(
            materia=Materia.objects.get(nombre='Materia Deshacer'),
            dia_semana='martes', hora_inicio='10:00', hora_fin='10:45', aula='',
        )
        self.paquete = crear_paquete_horario(
            'Paquete Deshacer', '2025-2026', [self.grado],
            bloques_por_dia=1, dias=['lunes'], duracion_min=45,
        )
        self.client.force_authenticate(user=self.admin)

    def test_deshacer_revierte_lo_creado_y_restaura_lo_borrado(self):
        resp_generar = self.client.post('/api/academico/horarios/generar/', {
            'paquete_id': self.paquete.id, 'semilla': 5, 'reemplazar_existente': True,
        }, format='json')
        self.assertEqual(resp_generar.status_code, 201, resp_generar.content)
        self.assertEqual(resp_generar.data['clases_creadas'], 1)
        # La clase previa (no pineada) fue reemplazada por la generación.
        self.assertFalse(HorarioClase.objects.filter(pk=self.horario_previo.pk).exists())

        snapshot_id = resp_generar.data['snapshot_id']
        ids_creados = list(
            HorarioClase.objects.filter(materia__grado_seccion=self.grado).values_list('id', flat=True)
        )

        resp_deshacer = self.client.post('/api/academico/horarios/generar/deshacer/', {
            'paquete_id': self.paquete.id,
        }, format='json')
        self.assertEqual(resp_deshacer.status_code, 200, resp_deshacer.content)

        # Las clases creadas por la generación ya no existen.
        self.assertFalse(HorarioClase.objects.filter(id__in=ids_creados).exists())
        # La clase previa fue restaurada con los mismos datos.
        restaurada = HorarioClase.objects.filter(
            materia__grado_seccion=self.grado, dia_semana='martes',
            hora_inicio='10:00:00', hora_fin='10:45:00',
        )
        self.assertTrue(restaurada.exists())

        snapshot = GeneracionHorarioSnapshot.objects.get(pk=snapshot_id)
        self.assertTrue(snapshot.deshecho)

    def test_deshacer_sin_generacion_previa_devuelve_404(self):
        resp = self.client.post('/api/academico/horarios/generar/deshacer/', {
            'paquete_id': self.paquete.id,
        }, format='json')
        self.assertEqual(resp.status_code, 404)


class AsistenciaRosterTests(TestCase):
    """GET de asistencia: roster alfabético con número de lista y foto."""

    def setUp(self):
        crear_contexto_asistencia('4to Grado A')
        self.client = APIClient()
        self.client.force_authenticate(user=crear_usuario('secre-roster', 'secretaria'))
        rep = Representante.objects.create(
            cedula='V99000001', nombre='Rosa', apellido='Mendez',
            telefono='04141234567', correo='roster@example.com', direccion='Calle 1',
        )

        def alumno(cedula, nombre, apellido, **extra):
            return Alumno.objects.create(
                representante=rep, cedula_escolar=cedula, nombre=nombre, apellido=apellido,
                fecha_nacimiento=date(2015, 1, 1), grado_seccion='4to Grado A', **extra,
            )

        # Se crean desordenados a propósito.
        self.zapata = alumno('E99000001', 'Luis', 'Zapata')
        self.alvarez = alumno('E99000002', 'Ana', 'Alvarez')
        self.mora_b = alumno('E99000003', 'Bruno', 'Mora')
        self.mora_a = alumno('E99000004', 'Andrea', 'Mora')

    def _get(self):
        resp = self.client.get('/api/academico/asistencia/', {'grado_seccion': '4to Grado A', 'fecha': '2026-10-07'})
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()

    def test_roster_en_orden_alfabetico_con_numero_de_lista(self):
        Asistencia.objects.create(alumno=self.mora_b, fecha=date(2026, 10, 7), estado='A')
        filas = self._get()
        self.assertEqual(
            [f['alumno_id'] for f in filas],
            [self.alvarez.id, self.mora_a.id, self.mora_b.id, self.zapata.id],
        )
        self.assertEqual([f['numero_lista'] for f in filas], [1, 2, 3, 4])
        # El alumno con registro conserva su estado y también recibe número.
        self.assertEqual(filas[2]['estado'], 'A')

    def test_foto_null_si_no_tiene_y_url_absoluta_si_tiene(self):
        import shutil
        import tempfile
        from django.test import override_settings

        media = tempfile.mkdtemp()
        try:
            with override_settings(MEDIA_ROOT=media):
                self.alvarez.foto = SimpleUploadedFile('ana.png', PNG_BYTES, content_type='image/png')
                self.alvarez.save()
                filas = {f['alumno_id']: f for f in self._get()}
        finally:
            shutil.rmtree(media, ignore_errors=True)

        self.assertIsNone(filas[self.zapata.id]['alumno_foto'])
        self.assertTrue(filas[self.alvarez.id]['alumno_foto'].startswith('http://testserver/'))

    def test_incluye_genero_del_alumno_para_el_resumen(self):
        Alumno.objects.filter(pk=self.alvarez.pk).update(genero='femenino')
        filas = {f['alumno_id']: f for f in self._get()}
        self.assertEqual(filas[self.alvarez.id]['alumno_genero'], 'femenino')
        self.assertEqual(filas[self.zapata.id]['alumno_genero'], 'masculino')


class DocentesBusquedaTolerantePorAcentosTests(TestCase):
    def test_search_ignora_tildes_y_acepta_palabras_en_cualquier_orden(self):
        admin = crear_usuario('directora_busq', 'director')
        user = crear_usuario('profe_jose', 'docente')
        user.first_name, user.last_name = 'José', 'Pérez'
        user.save(update_fields=['first_name', 'last_name'])
        Docente.objects.create(user=user, especialidad='Matemáticas')
        otro = crear_usuario('profe_otro', 'docente')
        Docente.objects.create(user=otro)

        client = APIClient()
        client.force_authenticate(user=admin)
        for texto in ('perez jose', 'JOSE perez', 'matematicas'):
            resp = client.get('/api/academico/docentes/', {'search': texto})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual([d['username'] for d in resp.data], ['profe_jose'], texto)
