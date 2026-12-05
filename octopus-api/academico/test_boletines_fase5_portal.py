"""Pruebas de Fase 5 — Portal de Representantes para Boletines de Media General.

Cubre:
- Representante sin boletines publicados (con y sin hijos activos) ->
  `tiene_boletines=False`, `boletines=[]`.
- Boletín aprobado pero NO publicado -> ausente en listado y 404 en detalle.
- Boletín publicado -> presente en listado con metadatos completos y detalle
  200 con SOLO el recorte del hijo del representante (nunca compañeros).
- Aislamiento estricto entre representantes: Representante B pidiendo
  `version_id` publicada + `alumno_id` de Representante A recibe 404 y no lo
  ve en su listado.
- Estudiante excluido del lote publicado -> ausente en listado y 404 en detalle.
- Reapertura corta acceso inmediatamente -> listado queda vacío y detalle
  devuelve 404; al publicar v2, solo v2 es accesible (v1 sigue 404).
- Múltiples hijos en distintas secciones/lotes publicados -> ambos aparecen y
  se descargan individualmente sin mezclar estudiantes.
- Separación JWT: token administrativo/staff (`RefreshToken` normal) es
  rechazado con 401/403 por `PortalJWTAuthentication`; anónimo recibe 401.
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from multisede.models import PermisoSede, Sede
from portal.models import RepresentanteUser, asignar_rol_portal
from secretaria.models import (
    Alumno,
    ConfiguracionGrado,
    ConfiguracionSistema,
    Inscripcion,
    Representante,
)

from .models import (
    ConfiguracionBoletin,
    ConfiguracionCalificacion,
    GradoSeccion,
    Lapso,
    Materia,
    Nota,
    ObservacionBoletin,
    PeriodoEscolar,
    VersionLoteBoletin,
)


User = get_user_model()


def _crear_usuario_staff(username, rol, first_name='', last_name=''):
    user = User.objects.create_user(
        username=username,
        password='clave-segura-123',
        first_name=first_name or username.capitalize(),
        last_name=last_name or 'Test',
    )
    user.perfil.rol = rol
    user.perfil.save(update_fields=['rol'])
    return user


def _crear_usuario_portal(representante, username):
    user = User.objects.create_user(
        username=username,
        password='clave-portal-123',
        first_name=representante.nombre,
        last_name=representante.apellido,
    )
    asignar_rol_portal(user)
    rep_user = RepresentanteUser.objects.create(
        representante=representante,
        user=user,
        esta_activo=True,
        debe_cambiar_password=False,
    )
    return user, rep_user


class BoletinesFase5PortalTests(TestCase):
    URL_LOTES = '/api/academico/boletines/lotes/'
    URL_PORTAL_LIST = '/api/portal/academico/boletines/'

    def setUp(self):
        self.config_colegio = ConfiguracionSistema.objects.create(
            nombre_colegio='U.E. Colegio Bolívar',
            rif='J-12345678-9',
            direccion_colegio='Av. Principal #10',
            telefono_colegio='0212-5550000',
            correo_colegio='info@colegio.edu.ve',
            municipio='Chacao',
            estado_colegio='Miranda',
            fecha_inicio_inscripciones=date(2026, 7, 1),
            fecha_fin_inscripciones=date(2026, 9, 15),
            fecha_inicio_ano_escolar=date(2026, 9, 1),
            fecha_fin_ano_escolar=date(2027, 7, 31),
            periodo_escolar_activo='2026-2027',
        )
        self.sede = Sede.objects.create(
            nombre='Sede Media General',
            configuracion=self.config_colegio,
        )
        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 7, 31),
            estado='activo',
        )
        self.grado_1a = GradoSeccion.objects.create(
            periodo=self.periodo, nombre='1er Año A', codigo='1A',
        )
        self.grado_2b = GradoSeccion.objects.create(
            periodo=self.periodo, nombre='2do Año B', codigo='2B',
        )
        ConfiguracionGrado.objects.create(
            grado=self.grado_1a, grado_seccion=self.grado_1a.nombre, cupos_maximos=30,
        )
        ConfiguracionGrado.objects.create(
            grado=self.grado_2b, grado_seccion=self.grado_2b.nombre, cupos_maximos=30,
        )

        self.lapso_1 = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2026-2027',
            periodo=self.periodo,
            fecha_inicio=date(2026, 9, 15),
            fecha_fin=date(2026, 12, 15),
            activo=True,
        )

        self.director = _crear_usuario_staff('director_f5', 'director', 'Carlos', 'Mendoza')
        PermisoSede.objects.create(user=self.director, sede=self.sede, rol='director', activo=True)

        self.docente = _crear_usuario_staff('docente_f5', 'docente', 'Ana', 'Ruiz')
        PermisoSede.objects.create(user=self.docente, sede=self.sede, rol='secretaria', activo=True)

        ConfiguracionBoletin.objects.create(
            sede=self.sede,
            nivel='media_general',
            titulo_encabezado='BOLETÍN OFICIAL MEDIA GENERAL',
            subtitulo_encabezado='Educación Media General',
            firmante_cargo='Director',
            firmante_nombres='Carlos',
            firmante_apellidos='Mendoza',
            firmante_cedula='V-10.000.001',
        )

        self.mat_1a = Materia.objects.create(
            nombre='Matemática',
            codigo='MAT-1A',
            grado_seccion=self.grado_1a.nombre,
            grado=self.grado_1a,
            periodo=self.periodo,
            sede=self.sede,
            docente=self.docente,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
            activa=True,
        )
        self.mat_2b = Materia.objects.create(
            nombre='Física',
            codigo='FIS-2B',
            grado_seccion=self.grado_2b.nombre,
            grado=self.grado_2b,
            periodo=self.periodo,
            sede=self.sede,
            docente=self.docente,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
            activa=True,
        )

        # Representante A (2 hijos: uno en 1er Año A y otro en 2do Año B)
        self.rep_a = Representante.objects.create(
            nombre='María',
            apellido='Pérez',
            cedula='V-12345678',
            telefono='04141112233',
            correo='maria@example.com',
            direccion='Av. Principal',
        )
        self.user_rep_a, _ = _crear_usuario_portal(self.rep_a, 'rep_maria')

        # Representante B (1 hijo en 1er Año A, compañero del hijo de A)
        self.rep_b = Representante.objects.create(
            nombre='José',
            apellido='Gómez',
            cedula='V-87654321',
            telefono='04149998877',
            correo='jose@example.com',
            direccion='Calle Secundaria',
        )
        self.user_rep_b, _ = _crear_usuario_portal(self.rep_b, 'rep_jose')

        # Representante C sin hijos activos
        self.rep_c = Representante.objects.create(
            nombre='Lucía',
            apellido='Torres',
            cedula='V-22334455',
            telefono='04123334455',
            correo='lucia@example.com',
            direccion='Calle Tercera',
        )
        self.user_rep_c, _ = _crear_usuario_portal(self.rep_c, 'rep_lucia')

        self.alumno_a1 = self._crear_alumno('Andrés', 'Pérez', 'CE-2026-101', self.rep_a, self.grado_1a)
        self.alumno_a2 = self._crear_alumno('Sofía', 'Pérez', 'CE-2026-102', self.rep_a, self.grado_2b)
        self.alumno_b1 = self._crear_alumno('Bruno', 'Gómez', 'CE-2026-201', self.rep_b, self.grado_1a)

    def _crear_alumno(self, nombre, apellido, cedula_escolar, representante, grado):
        alumno = Alumno.objects.create(
            nombre=nombre,
            apellido=apellido,
            cedula_escolar=cedula_escolar,
            fecha_nacimiento=date(2012, 5, 10),
            grado_seccion=grado.nombre,
            representante=representante,
            sede=self.sede,
            activo=True,
        )
        Inscripcion.objects.create(
            alumno=alumno,
            periodo_escolar=self.periodo.nombre,
            periodo=self.periodo,
            grado_seccion=grado.nombre,
            grado=grado,
            sede=self.sede,
            tipo_ingreso='regular',
            usuario_registro=self.director,
        )
        return alumno

    def _client_jwt(self, user):
        token = str(RefreshToken.for_user(user).access_token)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        return client

    def _url_detalle(self, version_id, alumno_id):
        return f'{self.URL_PORTAL_LIST}{version_id}/alumno/{alumno_id}/'

    def _cargar_nota_y_obs(self, alumno, materia, grado, valor, obs='Excelente rendimiento.'):
        ConfiguracionCalificacion.objects.update_or_create(
            materia=materia,
            lapso=self.lapso_1,
            defaults={'motor': 'legacy', 'evaluaciones_esperadas': 1},
        )
        Nota.objects.update_or_create(
            alumno=alumno,
            materia=materia,
            lapso=self.lapso_1,
            defaults={'evaluacion_1': Decimal(str(valor))},
        )
        ObservacionBoletin.objects.update_or_create(
            sede=self.sede,
            periodo=self.periodo,
            grado=grado,
            lapso=self.lapso_1,
            alumno=alumno,
            defaults={
                'texto': obs,
                'estado': 'listo',
                'actualizado_por': self.docente,
            },
        )

    def _crear_lote(self, grado):
        resp = self._client_jwt(self.director).post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo.id,
                'grado_id': grado.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        return resp.data['id']

    def _aprobar_lote(self, lote_id):
        resp = self._client_jwt(self.director).post(
            f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        return VersionLoteBoletin.objects.get(
            lote_id=lote_id, numero_version=resp.data['version_actual']
        )

    def _publicar_lote(self, lote_id):
        resp = self._client_jwt(self.director).post(
            f'{self.URL_LOTES}{lote_id}/publicar/', {}, format='json'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp

    def _reabrir_lote(self, lote_id, motivo='Corrección solicitada por dirección'):
        resp = self._client_jwt(self.director).post(
            f'{self.URL_LOTES}{lote_id}/reabrir/', {'motivo': motivo}, format='json'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp

    def test_representante_sin_boletines_publicados(self):
        # Representante con hijos pero sin boletines publicados
        r_a = self._client_jwt(self.user_rep_a).get(self.URL_PORTAL_LIST)
        self.assertEqual(r_a.status_code, 200)
        self.assertEqual(r_a.data, {'tiene_boletines': False, 'boletines': []})

        # Representante sin hijos activos
        r_c = self._client_jwt(self.user_rep_c).get(self.URL_PORTAL_LIST)
        self.assertEqual(r_c.status_code, 200)
        self.assertEqual(r_c.data, {'tiene_boletines': False, 'boletines': []})

    def test_boletin_aprobado_no_publicado_no_es_visible_ni_descargable(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '18.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '15.00')

        lote_id = self._crear_lote(self.grado_1a)
        version = self._aprobar_lote(lote_id)

        client_a = self._client_jwt(self.user_rep_a)
        r_list = client_a.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(r_list.data, {'tiene_boletines': False, 'boletines': []})

        r_det = client_a.get(self._url_detalle(version.id, self.alumno_a1.id))
        self.assertEqual(r_det.status_code, 404)
        self.assertEqual(r_det.data, {'error': 'Boletín no disponible.'})

    def test_boletin_publicado_devuelve_listado_y_detalle_solo_del_hijo(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '19.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '14.00')

        lote_id = self._crear_lote(self.grado_1a)
        version = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        client_a = self._client_jwt(self.user_rep_a)
        r_list = client_a.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_list.status_code, 200)
        self.assertTrue(r_list.data['tiene_boletines'])
        self.assertEqual(len(r_list.data['boletines']), 1)

        item = r_list.data['boletines'][0]
        self.assertEqual(item['version_id'], version.id)
        self.assertEqual(item['numero_version'], 1)
        self.assertEqual(item['lote_id'], lote_id)
        self.assertEqual(item['alumno_id'], self.alumno_a1.id)
        self.assertIn('Andrés', item['alumno_nombre'])
        self.assertEqual(item['grado_nombre'], '1er Año A')
        self.assertEqual(item['periodo_nombre'], '2026-2027')
        self.assertEqual(item['lapso_id'], self.lapso_1.id)
        self.assertEqual(item['lapso_nombre'], '1er Lapso')
        self.assertEqual(item['promedio_estudiante'], '19.00')
        self.assertEqual(item['estado'], 'publicado')
        self.assertIsNotNone(item['publicada_en'])

        r_det = client_a.get(self._url_detalle(version.id, self.alumno_a1.id))
        self.assertEqual(r_det.status_code, 200)
        self.assertEqual(r_det.data['lote']['version_id'], version.id)
        self.assertEqual(r_det.data['lote']['numero_version'], 1)
        self.assertIsNotNone(r_det.data['lote']['publicada_en'])
        self.assertIn('colegio', r_det.data)
        self.assertIn('configuracion', r_det.data)
        self.assertIn('lapsos', r_det.data)
        self.assertIn('resumen_seccion', r_det.data)

        # CRÍTICO: solo debe contener al hijo de Representante A, nunca al compañero Bruno
        estudiantes = r_det.data['estudiantes']
        self.assertEqual(len(estudiantes), 1)
        self.assertEqual(estudiantes[0]['alumno_id'], self.alumno_a1.id)
        self.assertNotIn(self.alumno_b1.id, [e['alumno_id'] for e in estudiantes])

    def test_aislamiento_estricto_entre_representantes(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '18.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '16.00')

        lote_id = self._crear_lote(self.grado_1a)
        version = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        client_b = self._client_jwt(self.user_rep_b)

        # En su listado, Representante B solo ve a su hijo Bruno, jamás a Andrés
        r_list_b = client_b.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_list_b.status_code, 200)
        self.assertTrue(r_list_b.data['tiene_boletines'])
        ids_listados = [b['alumno_id'] for b in r_list_b.data['boletines']]
        self.assertEqual(ids_listados, [self.alumno_b1.id])

        # Intentar pedir el detalle del hijo de A usando version_id publicada -> 404
        r_cross = client_b.get(self._url_detalle(version.id, self.alumno_a1.id))
        self.assertEqual(r_cross.status_code, 404)
        self.assertEqual(r_cross.data, {'error': 'Boletín no disponible.'})

        # Representante C (sin hijos) tampoco puede acceder
        r_c = self._client_jwt(self.user_rep_c).get(
            self._url_detalle(version.id, self.alumno_a1.id)
        )
        self.assertEqual(r_c.status_code, 404)

    def test_estudiante_excluido_no_ve_ni_descarga_boletin_publicado(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '18.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '15.00')

        lote_id = self._crear_lote(self.grado_1a)

        # Excluir a alumno_b1 antes de aprobar y publicar
        r_patch = self._client_jwt(self.director).patch(
            f'{self.URL_LOTES}{lote_id}/estudiantes/',
            {
                'estudiantes': [
                    {
                        'alumno_id': self.alumno_b1.id,
                        'incluido': False,
                        'motivo_exclusion': 'Retiro administrativo del lapso',
                    }
                ]
            },
            format='json',
        )
        self.assertEqual(r_patch.status_code, 200, r_patch.data)

        version = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        # Representante A sí ve a su hijo incluido
        r_a = self._client_jwt(self.user_rep_a).get(self.URL_PORTAL_LIST)
        self.assertEqual(r_a.status_code, 200)
        self.assertTrue(r_a.data['tiene_boletines'])
        self.assertEqual([b['alumno_id'] for b in r_a.data['boletines']], [self.alumno_a1.id])

        # Representante B (hijo excluido) NO lo ve en listado y recibe 404 en detalle
        client_b = self._client_jwt(self.user_rep_b)
        r_b_list = client_b.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_b_list.status_code, 200)
        self.assertEqual(r_b_list.data, {'tiene_boletines': False, 'boletines': []})

        r_b_det = client_b.get(self._url_detalle(version.id, self.alumno_b1.id))
        self.assertEqual(r_b_det.status_code, 404)
        self.assertEqual(r_b_det.data, {'error': 'Boletín no disponible.'})

    def test_reapertura_corta_acceso_inmediatamente_y_v2_reemplaza(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '17.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '15.00')

        lote_id = self._crear_lote(self.grado_1a)
        v1 = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        client_a = self._client_jwt(self.user_rep_a)
        self.assertEqual(
            client_a.get(self._url_detalle(v1.id, self.alumno_a1.id)).status_code, 200
        )

        # Reabrir lote publicado corta acceso inmediatamente
        self._reabrir_lote(lote_id, motivo='Ajuste de calificación en Matemática')

        r_list_reab = client_a.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_list_reab.status_code, 200)
        self.assertEqual(r_list_reab.data, {'tiene_boletines': False, 'boletines': []})

        r_det_reab = client_a.get(self._url_detalle(v1.id, self.alumno_a1.id))
        self.assertEqual(r_det_reab.status_code, 404)
        self.assertEqual(r_det_reab.data, {'error': 'Boletín no disponible.'})

        # Tras corregir, aprobar y publicar v2 -> solo v2 es accesible; v1 sigue 404
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '20.00')
        v2 = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        r_list_v2 = client_a.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_list_v2.status_code, 200)
        self.assertEqual(len(r_list_v2.data['boletines']), 1)
        self.assertEqual(r_list_v2.data['boletines'][0]['version_id'], v2.id)
        self.assertEqual(r_list_v2.data['boletines'][0]['numero_version'], 2)
        self.assertEqual(r_list_v2.data['boletines'][0]['promedio_estudiante'], '20.00')

        self.assertEqual(
            client_a.get(self._url_detalle(v1.id, self.alumno_a1.id)).status_code, 404
        )
        r_det_v2 = client_a.get(self._url_detalle(v2.id, self.alumno_a1.id))
        self.assertEqual(r_det_v2.status_code, 200)
        self.assertEqual(r_det_v2.data['lote']['numero_version'], 2)
        self.assertEqual(r_det_v2.data['estudiantes'][0]['promedio_estudiante'], '20.00')

    def test_multiples_hijos_en_distintas_secciones_y_lotes_publicados(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '18.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '14.00')
        self._cargar_nota_y_obs(self.alumno_a2, self.mat_2b, self.grado_2b, '19.50')

        lote_1a = self._crear_lote(self.grado_1a)
        v_1a = self._aprobar_lote(lote_1a)
        self._publicar_lote(lote_1a)

        lote_2b = self._crear_lote(self.grado_2b)
        v_2b = self._aprobar_lote(lote_2b)
        self._publicar_lote(lote_2b)

        client_a = self._client_jwt(self.user_rep_a)
        r_list = client_a.get(self.URL_PORTAL_LIST)
        self.assertEqual(r_list.status_code, 200)
        self.assertTrue(r_list.data['tiene_boletines'])
        self.assertEqual(len(r_list.data['boletines']), 2)

        por_alumno = {item['alumno_id']: item for item in r_list.data['boletines']}
        self.assertIn(self.alumno_a1.id, por_alumno)
        self.assertIn(self.alumno_a2.id, por_alumno)
        self.assertEqual(por_alumno[self.alumno_a1.id]['grado_nombre'], '1er Año A')
        self.assertEqual(por_alumno[self.alumno_a2.id]['grado_nombre'], '2do Año B')

        r_det_1 = client_a.get(self._url_detalle(v_1a.id, self.alumno_a1.id))
        r_det_2 = client_a.get(self._url_detalle(v_2b.id, self.alumno_a2.id))
        self.assertEqual(r_det_1.status_code, 200)
        self.assertEqual(r_det_2.status_code, 200)
        self.assertEqual(
            [e['alumno_id'] for e in r_det_1.data['estudiantes']], [self.alumno_a1.id]
        )
        self.assertEqual(
            [e['alumno_id'] for e in r_det_2.data['estudiantes']], [self.alumno_a2.id]
        )

    def test_separacion_jwt_staff_y_anonimo_rechazados(self):
        self._cargar_nota_y_obs(self.alumno_a1, self.mat_1a, self.grado_1a, '18.00')
        self._cargar_nota_y_obs(self.alumno_b1, self.mat_1a, self.grado_1a, '15.00')

        lote_id = self._crear_lote(self.grado_1a)
        version = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        # Anónimo -> 401
        anon = APIClient()
        self.assertEqual(anon.get(self.URL_PORTAL_LIST).status_code, 401)
        self.assertEqual(
            anon.get(self._url_detalle(version.id, self.alumno_a1.id)).status_code, 401
        )

        # JWT de staff/director (sin RepresentanteUser) -> rechazado 401/403
        staff_client = self._client_jwt(self.director)
        r_staff_list = staff_client.get(self.URL_PORTAL_LIST)
        self.assertIn(r_staff_list.status_code, (401, 403))

        r_staff_det = staff_client.get(self._url_detalle(version.id, self.alumno_a1.id))
        self.assertIn(r_staff_det.status_code, (401, 403))

    def test_sanitizacion_indicadores_ocultos_y_estado_publicado_en_detalle(self):
        """BoletinPortalDetailView debe fijar lote.estado='publicado' y sanitizar
        en el payload los indicadores configurados en False sin mutar el snapshot."""
        from .models import Asistencia

        ConfiguracionBoletin.objects.filter(
            sede=self.sede, nivel='media_general'
        ).update(
            mostrar_posicion_seccion=False,
            mostrar_promedio_seccion=False,
            mostrar_observaciones=False,
            mostrar_inasistencias=False,
            mostrar_retardos=False,
        )

        self._cargar_nota_y_obs(
            self.alumno_a1, self.mat_1a, self.grado_1a, '19.00', obs='Observación confidencial.'
        )
        self._cargar_nota_y_obs(
            self.alumno_b1, self.mat_1a, self.grado_1a, '15.00', obs='Otra observación.'
        )
        Asistencia.objects.create(
            alumno=self.alumno_a1, fecha=date(2026, 10, 2), presente=False, estado='A'
        )
        Asistencia.objects.create(
            alumno=self.alumno_a1, fecha=date(2026, 10, 3), presente=True, estado='R'
        )

        lote_id = self._crear_lote(self.grado_1a)
        version = self._aprobar_lote(lote_id)
        self._publicar_lote(lote_id)

        client_a = self._client_jwt(self.user_rep_a)
        r_det = client_a.get(self._url_detalle(version.id, self.alumno_a1.id))
        self.assertEqual(r_det.status_code, 200)

        self.assertEqual(r_det.data['lote']['estado'], 'publicado')
        self.assertIsNone(r_det.data['resumen_seccion']['promedio_seccion'])

        est = r_det.data['estudiantes'][0]
        self.assertIsNone(est['posicion'])
        self.assertEqual(est['observacion'], '')
        self.assertIsNone(est['asistencia']['inasistencias'])
        self.assertIsNone(est['asistencia']['retardos'])

        # El snapshot en BD permanece intacto para uso administrativo
        version.refresh_from_db()
        est_bd = next(
            e for e in version.snapshot['estudiantes'] if e['alumno_id'] == self.alumno_a1.id
        )
        self.assertEqual(est_bd['posicion'], 1)
        self.assertEqual(est_bd['observacion'], 'Observación confidencial.')
        self.assertEqual(est_bd['asistencia']['inasistencias'], 1)
        self.assertEqual(est_bd['asistencia']['retardos'], 1)
        self.assertIsNotNone(version.snapshot['resumen_seccion']['promedio_seccion'])
