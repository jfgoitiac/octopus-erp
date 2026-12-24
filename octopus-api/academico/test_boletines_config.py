"""Pruebas de Fase 1 — Configuración de Boletines de Media General.

Cubre:
- Permisos por rol (positivos, negativos, anónimos y CanAprobarPublicarBoletines).
- Aislamiento multi-sede fail-closed.
- Configuración global y firmante (defaults, persistencia, validaciones, 409 concurrencia).
- Orden de materias por grado/período (FK + legacy, visibilidad, normalización 1..N,
  cuenta_para_promedio solo lectura, Materia.Meta.ordering intacto, rechazos 400/403).
- Profesores guía por sección (principal + adicionales, actualización atómica,
  validaciones negativas y aislamiento por sede).
"""
from datetime import date
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from multisede.models import PermisoSede, Sede

from .models import (
    ConfiguracionBoletin,
    Docente,
    GradoSeccion,
    Materia,
    OrdenMateriaBoletin,
    PeriodoEscolar,
    ProfesorGuiaSeccion,
)
from .permissions import CanAprobarPublicarBoletines


User = get_user_model()


def _crear_usuario(username, rol, first_name='', last_name='', is_superuser=False):
    user = User.objects.create_user(
        username=username,
        password='clave-segura-123',
        first_name=first_name or username.capitalize(),
        last_name=last_name or 'Test',
        is_superuser=is_superuser,
    )
    user.perfil.rol = rol
    user.perfil.save(update_fields=['rol'])
    return user


class BoletinesFase1BaseTestCase(TestCase):
    URL_CONFIG = '/api/academico/boletines/configuracion/'
    URL_ORDEN = '/api/academico/boletines/orden-materias/'
    URL_GUIAS = '/api/academico/boletines/profesores-guia/'

    def setUp(self):
        self.sede_a = Sede.objects.create(nombre='Sede Media A')
        self.sede_b = Sede.objects.create(nombre='Sede Media B')

        self.periodo_a = PeriodoEscolar.objects.create(
            sede=self.sede_a,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 7, 31),
            estado='activo',
        )
        self.periodo_b = PeriodoEscolar.objects.create(
            sede=self.sede_b,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 7, 31),
            estado='activo',
        )

        self.grado_a1 = GradoSeccion.objects.create(
            periodo=self.periodo_a, nombre='1er Año A', codigo='1A',
        )
        self.grado_a2 = GradoSeccion.objects.create(
            periodo=self.periodo_a, nombre='2do Año A', codigo='2A',
        )
        self.grado_b1 = GradoSeccion.objects.create(
            periodo=self.periodo_b, nombre='1er Año A', codigo='1A',
        )

        self.director_a = _crear_usuario('director_a', 'director', 'Carlos', 'Mendoza')
        self._conceder(self.director_a, self.sede_a, 'director')

        self.client = APIClient()
        self.client.force_authenticate(user=self.director_a)

    def _conceder(self, user, sede, rol=None):
        return PermisoSede.objects.create(
            user=user,
            sede=sede,
            rol=rol or user.perfil.rol,
            activo=True,
        )

    def _crear_docente(self, username, sede, first_name, last_name, activo=True, especialidad='General'):
        user = _crear_usuario(username, 'docente', first_name, last_name)
        return Docente.objects.create(
            user=user,
            sede=sede,
            activo=activo,
            especialidad=especialidad,
        )


class PermisosBoletinesFase1Tests(BoletinesFase1BaseTestCase):
    def test_roles_gestion_autorizados_acceden_a_los_tres_endpoints(self):
        roles_permitidos = (
            'director',
            'directivo_red',
            'sistemas',
            'administrador',
            'coordinador',
            'secretaria',
        )
        for rol in roles_permitidos:
            user = _crear_usuario(f'usr_{rol}', rol)
            if rol != 'directivo_red':
                self._conceder(user, self.sede_a, rol)
            self.client.force_authenticate(user=user)

            with self.subTest(rol=rol, endpoint='configuracion'):
                resp = self.client.get(self.URL_CONFIG, {'sede': self.sede_a.id, 'nivel': 'media_general'})
                self.assertEqual(resp.status_code, 200, resp.content)

            with self.subTest(rol=rol, endpoint='orden-materias'):
                resp = self.client.get(
                    self.URL_ORDEN,
                    {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
                )
                self.assertEqual(resp.status_code, 200, resp.content)

            with self.subTest(rol=rol, endpoint='profesores-guia'):
                resp = self.client.get(
                    self.URL_GUIAS,
                    {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
                )
                self.assertEqual(resp.status_code, 200, resp.content)

    def test_roles_no_autorizados_reciben_403_y_anonimo_401(self):
        # Anónimo -> 401
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.URL_CONFIG).status_code, 401)
        self.assertEqual(
            self.client.get(
                self.URL_ORDEN,
                {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.get(
                self.URL_GUIAS,
                {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
            ).status_code,
            401,
        )

        # Docente, cajero, cobranza -> 403
        for rol in ('docente', 'cajero', 'cobranza'):
            user = _crear_usuario(f'neg_{rol}', rol)
            self._conceder(user, self.sede_a, rol)
            self.client.force_authenticate(user=user)

            with self.subTest(rol=rol):
                self.assertEqual(
                    self.client.get(self.URL_CONFIG, {'sede': self.sede_a.id}).status_code, 403
                )
                self.assertEqual(
                    self.client.patch(
                        self.URL_CONFIG,
                        {'sede_id': self.sede_a.id, 'titulo_encabezado': 'Intento'},
                        format='json',
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(
                        self.URL_ORDEN,
                        {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.put(
                        self.URL_ORDEN,
                        {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id, 'materias': []},
                        format='json',
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(
                        self.URL_GUIAS,
                        {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.put(
                        self.URL_GUIAS,
                        {
                            'periodo_id': self.periodo_a.id,
                            'grado_id': self.grado_a1.id,
                            'principal_docente_id': None,
                            'adicionales_docente_ids': [],
                        },
                        format='json',
                    ).status_code,
                    403,
                )

    def test_can_aprobar_publicar_boletines_exclusivo_director_o_superuser(self):
        perm = CanAprobarPublicarBoletines()
        super_u = _crear_usuario('super_bol', 'sistemas', is_superuser=True)
        self.assertTrue(perm.has_permission(SimpleNamespace(user=super_u), None))
        self.assertTrue(perm.has_permission(SimpleNamespace(user=self.director_a), None))

        for rol in (
            'secretaria',
            'coordinador',
            'administrador',
            'sistemas',
            'directivo_red',
            'docente',
            'cajero',
            'cobranza',
        ):
            user = _crear_usuario(f'no_aprob_{rol}', rol)
            with self.subTest(rol=rol):
                self.assertFalse(perm.has_permission(SimpleNamespace(user=user), None))

    def test_multisede_fail_closed_sin_permiso_y_sede_ajena(self):
        # Usuario staff sin PermisoSede -> 403
        secretaria_sin_sede = _crear_usuario('sec_sin_sede', 'secretaria')
        self.client.force_authenticate(user=secretaria_sin_sede)
        self.assertEqual(self.client.get(self.URL_CONFIG).status_code, 403)
        self.assertEqual(
            self.client.get(self.URL_CONFIG, {'sede': self.sede_a.id}).status_code, 403
        )

        # Director de sede A intentando leer/escribir sede B -> 403
        self.client.force_authenticate(user=self.director_a)
        self.assertEqual(
            self.client.get(self.URL_CONFIG, {'sede': self.sede_b.id}).status_code, 403
        )
        self.assertEqual(
            self.client.patch(
                self.URL_CONFIG,
                {'sede_id': self.sede_b.id, 'titulo_encabezado': 'Hack'},
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                self.URL_ORDEN,
                {'periodo_id': self.periodo_b.id, 'grado_id': self.grado_b1.id},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                self.URL_GUIAS,
                {'periodo_id': self.periodo_b.id, 'grado_id': self.grado_b1.id},
            ).status_code,
            403,
        )


class ConfiguracionBoletinTests(BoletinesFase1BaseTestCase):
    def test_get_inicial_retorna_defaults_sin_persistir(self):
        resp = self.client.get(self.URL_CONFIG, {'sede': self.sede_a.id, 'nivel': 'media_general'})
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertIsNone(data['id'])
        self.assertFalse(data['persistida'])
        self.assertEqual(data['sede_id'], self.sede_a.id)
        self.assertEqual(data['nivel'], 'media_general')
        self.assertEqual(data['firmante']['cargo'], 'Director(a)')
        self.assertTrue(data['indicadores']['mostrar_inasistencias'])
        self.assertFalse(data['indicadores']['mostrar_retardos'])
        self.assertFalse(ConfiguracionBoletin.objects.exists())

    def test_patch_persiste_actualiza_parcialmente_y_registra_historial(self):
        resp = self.client.patch(
            self.URL_CONFIG,
            {
                'sede_id': self.sede_a.id,
                'nivel': 'media_general',
                'titulo_encabezado': 'BOLETÍN DE CALIFICACIONES',
                'subtitulo_encabezado': 'Media General',
                'pie_pagina': 'Emitido por Control de Estudios.',
                'firmante': {
                    'cargo': 'Director',
                    'nombres': 'Carlos',
                    'apellidos': 'Mendoza',
                    'cedula': 'V-10.111.222',
                },
                'indicadores': {
                    'mostrar_inasistencias': True,
                    'mostrar_retardos': True,
                },
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertTrue(data['persistida'])
        self.assertIsNotNone(data['id'])
        self.assertEqual(data['titulo_encabezado'], 'BOLETÍN DE CALIFICACIONES')
        self.assertEqual(data['firmante']['nombres'], 'Carlos')
        self.assertTrue(data['indicadores']['mostrar_retardos'])
        self.assertTrue(data['indicadores']['mostrar_observaciones'])
        self.assertEqual(data['actualizado_por_nombre'], 'Carlos Mendoza')
        self.assertIsNotNone(data['actualizado_en'])
        self.assertEqual(data['version_timestamp'], data['actualizado_en'])

        # Actualización parcial preserva campos previos
        resp2 = self.client.patch(
            self.URL_CONFIG,
            {
                'sede_id': self.sede_a.id,
                'pie_pagina': 'Documento oficial actualizado.',
                'actualizado_en_esperado': data['actualizado_en'],
            },
            format='json',
        )
        self.assertEqual(resp2.status_code, 200, resp2.content)
        data2 = resp2.json()
        self.assertEqual(data2['titulo_encabezado'], 'BOLETÍN DE CALIFICACIONES')
        self.assertEqual(data2['pie_pagina'], 'Documento oficial actualizado.')
        self.assertEqual(ConfiguracionBoletin.history.count(), 2)

    def test_patch_no_hace_outer_join_en_select_for_update_postgresql(self):
        """Evita regresión en PostgreSQL: FOR UPDATE falla con LEFT OUTER JOIN."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.patch(
                self.URL_CONFIG,
                {
                    'sede_id': self.sede_a.id,
                    'nivel': 'media_general',
                    'firmante': {
                        'cargo': 'Directora',
                        'nombres': 'Elena',
                        'apellidos': 'Rojas',
                        'cedula': 'V-14.555.666',
                    },
                },
                format='json',
            )
        self.assertEqual(resp.status_code, 200, resp.content)
        for query in ctx.captured_queries:
            sql = query['sql'].upper()
            if 'ACADEMICO_CONFIGURACIONBOLETIN' in sql and 'SELECT ' in sql:
                self.assertNotIn(
                    'LEFT OUTER JOIN',
                    sql,
                    f'select_for_update con LEFT OUTER JOIN falla en PostgreSQL: {query["sql"]}',
                )

    def test_validaciones_nivel_firmante_y_concurrencia_409(self):
        # Nivel primaria rechazado
        resp_primaria = self.client.patch(
            self.URL_CONFIG,
            {'sede_id': self.sede_a.id, 'nivel': 'primaria'},
            format='json',
        )
        self.assertEqual(resp_primaria.status_code, 400, resp_primaria.content)
        self.assertIn('nivel', resp_primaria.json()['campos'])

        resp_get_primaria = self.client.get(
            self.URL_CONFIG, {'sede': self.sede_a.id, 'nivel': 'primaria'}
        )
        self.assertEqual(resp_get_primaria.status_code, 400)

        # Firmante con nombres pero cargo vacío -> 400
        resp_cargo = self.client.patch(
            self.URL_CONFIG,
            {
                'sede_id': self.sede_a.id,
                'firmante': {'cargo': '   ', 'nombres': 'María', 'apellidos': 'Pérez'},
            },
            format='json',
        )
        self.assertEqual(resp_cargo.status_code, 400, resp_cargo.content)
        self.assertIn('firmante.cargo', resp_cargo.json()['campos'])

        # Concurrencia 409
        creado = self.client.patch(
            self.URL_CONFIG,
            {'sede_id': self.sede_a.id, 'titulo_encabezado': 'Versión 1'},
            format='json',
        ).json()

        # Otro cambio actualiza el timestamp
        self.client.patch(
            self.URL_CONFIG,
            {'sede_id': self.sede_a.id, 'titulo_encabezado': 'Versión 2'},
            format='json',
        )

        # Guardar con timestamp viejo -> 409
        conflicto = self.client.patch(
            self.URL_CONFIG,
            {
                'sede_id': self.sede_a.id,
                'titulo_encabezado': 'Versión pisada',
                'actualizado_en_esperado': creado['actualizado_en'],
            },
            format='json',
        )
        self.assertEqual(conflicto.status_code, 409, conflicto.content)
        self.assertEqual(conflicto.json()['codigo'], 'VERSION_CONFLICT')

        # Guardar con actualizado_en_esperado=None cuando ya existe -> 409
        conflicto_none = self.client.patch(
            self.URL_CONFIG,
            {
                'sede_id': self.sede_a.id,
                'titulo_encabezado': 'Otra',
                'actualizado_en_esperado': None,
            },
            format='json',
        )
        self.assertEqual(conflicto_none.status_code, 409, conflicto_none.content)


class OrdenMateriasBoletinTests(BoletinesFase1BaseTestCase):
    def setUp(self):
        super().setUp()
        self.doc_user = _crear_usuario('prof_mat', 'docente', 'Ana', 'Ruiz')
        # Materia normalizada por FK grado
        self.mat_matematica = Materia.objects.create(
            nombre='Matemática',
            grado=self.grado_a1,
            docente=self.doc_user,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
        )
        self.mat_orientacion = Materia.objects.create(
            nombre='Orientación y Convivencia',
            grado=self.grado_a1,
            tipo_evaluacion='literal',
            cuenta_para_promedio=False,
        )
        # Materia legacy (grado=None, grado_seccion igual a grado_a1.nombre, misma sede/periodo)
        self.mat_castellano_legacy = Materia.objects.create(
            nombre='Castellano',
            grado_seccion=self.grado_a1.nombre,
            sede=self.sede_a,
            periodo=self.periodo_a,
            cuenta_para_promedio=True,
        )
        # Materia inactiva (no debe aparecer)
        self.mat_inactiva = Materia.objects.create(
            nombre='Dibujo Inactivo',
            grado=self.grado_a1,
            activa=False,
        )
        # Materia de otro grado y materia de otra sede
        self.mat_otro_grado = Materia.objects.create(
            nombre='Física 2do',
            grado=self.grado_a2,
        )
        self.mat_otra_sede = Materia.objects.create(
            nombre='Química Sede B',
            grado=self.grado_b1,
        )

    def test_get_combina_fk_y_legacy_y_expone_cuenta_para_promedio(self):
        resp = self.client.get(
            self.URL_ORDEN,
            {'periodo_id': self.periodo_a.id, 'grado_id': self.grado_a1.id},
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertEqual(data['grado_nombre'], '1er Año A')
        ids = [m['materia_id'] for m in data['materias']]
        self.assertEqual(
            ids,
            [self.mat_castellano_legacy.id, self.mat_matematica.id, self.mat_orientacion.id],
        )
        por_id = {m['materia_id']: m for m in data['materias']}
        self.assertTrue(por_id[self.mat_matematica.id]['cuenta_para_promedio'])
        self.assertFalse(por_id[self.mat_orientacion.id]['cuenta_para_promedio'])
        self.assertEqual(por_id[self.mat_matematica.id]['docente_nombre'], 'Ana Ruiz')
        self.assertFalse(por_id[self.mat_matematica.id]['configurada'])

    def test_reordenamientos_visibilidad_normalizacion_y_inmutabilidad_materia(self):
        self.assertEqual(Materia._meta.ordering, ['grado_seccion', 'nombre'])

        # Primer guardado con órdenes arbitrarios (10, 5, 20) + visibilidad mixta
        resp1 = self.client.put(
            self.URL_ORDEN,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'materias': [
                    {
                        'materia_id': self.mat_matematica.id,
                        'orden': 10,
                        'visible': True,
                        'cuenta_para_promedio': False,  # debe ignorarse
                    },
                    {
                        'materia_id': self.mat_castellano_legacy.id,
                        'orden': 5,
                        'visible': True,
                    },
                    {
                        'materia_id': self.mat_orientacion.id,
                        'orden': 20,
                        'visible': False,
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp1.status_code, 200, resp1.content)
        materias1 = resp1.json()['materias']
        self.assertEqual(
            [(m['materia_id'], m['orden'], m['visible']) for m in materias1],
            [
                (self.mat_castellano_legacy.id, 1, True),
                (self.mat_matematica.id, 2, True),
                (self.mat_orientacion.id, 3, False),
            ],
        )

        # Segundo reordenamiento consecutivo
        resp2 = self.client.put(
            self.URL_ORDEN,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'materias': [
                    {'materia_id': self.mat_orientacion.id, 'orden': 1, 'visible': True},
                    {'materia_id': self.mat_matematica.id, 'orden': 2, 'visible': True},
                    {'materia_id': self.mat_castellano_legacy.id, 'orden': 3, 'visible': False},
                ],
            },
            format='json',
        )
        self.assertEqual(resp2.status_code, 200, resp2.content)
        materias2 = resp2.json()['materias']
        self.assertEqual(
            [(m['materia_id'], m['orden'], m['visible'], m['configurada']) for m in materias2],
            [
                (self.mat_orientacion.id, 1, True, True),
                (self.mat_matematica.id, 2, True, True),
                (self.mat_castellano_legacy.id, 3, False, True),
            ],
        )

        # cuenta_para_promedio y Materia.Meta.ordering intactos
        self.mat_matematica.refresh_from_db()
        self.assertTrue(self.mat_matematica.cuenta_para_promedio)
        self.assertEqual(Materia._meta.ordering, ['grado_seccion', 'nombre'])
        self.assertEqual(OrdenMateriaBoletin.objects.count(), 3)

    def test_rechaza_duplicados_materia_otro_grado_y_otra_sede(self):
        # Duplicados -> 400
        resp_dup = self.client.put(
            self.URL_ORDEN,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'materias': [
                    {'materia_id': self.mat_matematica.id, 'orden': 1, 'visible': True},
                    {'materia_id': self.mat_matematica.id, 'orden': 2, 'visible': True},
                ],
            },
            format='json',
        )
        self.assertEqual(resp_dup.status_code, 400, resp_dup.content)

        # Materia de otro grado -> 400
        resp_otro_grado = self.client.put(
            self.URL_ORDEN,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'materias': [
                    {'materia_id': self.mat_otro_grado.id, 'orden': 1, 'visible': True},
                ],
            },
            format='json',
        )
        self.assertEqual(resp_otro_grado.status_code, 400, resp_otro_grado.content)

        # Materia de otra sede no permitida -> 403
        resp_otra_sede = self.client.put(
            self.URL_ORDEN,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'materias': [
                    {'materia_id': self.mat_otra_sede.id, 'orden': 1, 'visible': True},
                ],
            },
            format='json',
        )
        self.assertEqual(resp_otra_sede.status_code, 403, resp_otra_sede.content)


class ProfesoresGuiaBoletinTests(BoletinesFase1BaseTestCase):
    def setUp(self):
        super().setUp()
        self.doc_a1 = self._crear_docente('doc_a1', self.sede_a, 'Ana', 'Ruiz', especialidad='Matemática')
        self.doc_a2 = self._crear_docente('doc_a2', self.sede_a, 'Luis', 'Soto', especialidad='Orientación')
        self.doc_a3 = self._crear_docente('doc_a3', self.sede_a, 'Elena', 'Díaz', especialidad='Biología')
        self.doc_inactivo = self._crear_docente(
            'doc_inact', self.sede_a, 'Pedro', 'Inactivo', activo=False
        )
        self.doc_sede_b = self._crear_docente('doc_b1', self.sede_b, 'Mario', 'SedeB')

    def test_guardar_y_actualizar_atomico_principal_y_adicionales(self):
        # Asignación inicial: doc_a1 principal, doc_a2 adicional
        resp = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_a1.id,
                'adicionales_docente_ids': [self.doc_a2.id],
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        guias = resp.json()['guias']
        self.assertEqual(len(guias), 2)
        self.assertEqual(guias[0]['docente_id'], self.doc_a1.id)
        self.assertTrue(guias[0]['es_principal'])
        self.assertEqual(guias[1]['docente_id'], self.doc_a2.id)
        self.assertFalse(guias[1]['es_principal'])

        # Intercambiar principal (doc_a2 pasa a principal, doc_a1 a adicional, se suma doc_a3)
        resp_swap = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_a2.id,
                'adicionales_docente_ids': [self.doc_a1.id, self.doc_a3.id],
            },
            format='json',
        )
        self.assertEqual(resp_swap.status_code, 200, resp_swap.content)
        guias_swap = resp_swap.json()['guias']
        self.assertEqual(len(guias_swap), 3)
        principales = [g for g in guias_swap if g['es_principal']]
        self.assertEqual(len(principales), 1)
        self.assertEqual(principales[0]['docente_id'], self.doc_a2.id)

        # GET sin grado_id devuelve todos los guías del período
        resp_all = self.client.get(self.URL_GUIAS, {'periodo_id': self.periodo_a.id})
        self.assertEqual(resp_all.status_code, 200, resp_all.content)
        self.assertIsNone(resp_all.json()['grado_id'])
        self.assertEqual(len(resp_all.json()['guias']), 3)

        # Limpiar guías de la sección (principal=None, adicionales=[])
        resp_clear = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': None,
                'adicionales_docente_ids': [],
            },
            format='json',
        )
        self.assertEqual(resp_clear.status_code, 200, resp_clear.content)
        self.assertEqual(resp_clear.json()['guias'], [])
        self.assertEqual(
            ProfesorGuiaSeccion.objects.filter(
                periodo=self.periodo_a, grado=self.grado_a1, activo=True
            ).count(),
            0,
        )

    def test_validaciones_negativas_y_aislamiento_por_sede(self):
        # Adicionales sin principal -> 400
        resp_sin_prin = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': None,
                'adicionales_docente_ids': [self.doc_a1.id],
            },
            format='json',
        )
        self.assertEqual(resp_sin_prin.status_code, 400, resp_sin_prin.content)

        # Principal repetido en adicionales -> 400
        resp_rep = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_a1.id,
                'adicionales_docente_ids': [self.doc_a1.id],
            },
            format='json',
        )
        self.assertEqual(resp_rep.status_code, 400, resp_rep.content)

        # Duplicados en adicionales -> 400
        resp_dup = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_a1.id,
                'adicionales_docente_ids': [self.doc_a2.id, self.doc_a2.id],
            },
            format='json',
        )
        self.assertEqual(resp_dup.status_code, 400, resp_dup.content)

        # Docente inactivo -> 400
        resp_inact = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_inactivo.id,
                'adicionales_docente_ids': [],
            },
            format='json',
        )
        self.assertEqual(resp_inact.status_code, 400, resp_inact.content)

        # Docente inexistente -> 400
        resp_no_existe = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': 999999,
                'adicionales_docente_ids': [],
            },
            format='json',
        )
        self.assertEqual(resp_no_existe.status_code, 400, resp_no_existe.content)

        # Docente de otra sede para director de sede A -> 403
        resp_sede_b = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_sede_b.id,
                'adicionales_docente_ids': [],
            },
            format='json',
        )
        self.assertEqual(resp_sede_b.status_code, 403, resp_sede_b.content)

        # Docente de otra sede para directivo_red (con acceso a ambas sedes) -> 400 por mismatch de sede
        directivo = _crear_usuario('dir_red_guias', 'directivo_red')
        self.client.force_authenticate(user=directivo)
        resp_mismatch = self.client.put(
            self.URL_GUIAS,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'principal_docente_id': self.doc_sede_b.id,
                'adicionales_docente_ids': [],
            },
            format='json',
        )
        self.assertEqual(resp_mismatch.status_code, 400, resp_mismatch.content)
