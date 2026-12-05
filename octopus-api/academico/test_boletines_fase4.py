"""Pruebas de Fase 4 — Ciclo de Vida Editorial, Snapshots Inmutables y Auditoría.

Cubre:
- Matriz completa de permisos: Director aprueba/publica/reabre (200);
  Secretaría, Coordinador, Administrador, Sistemas, Docente y Cajero reciben 403;
  Director/Secretaría/Coordinador pueden consultar versiones, datos-pdf y
  registrar descarga interna (200/201); aislamiento multi-sede (403).
- Transiciones válidas e inválidas (409 LOTE_INCOMPLETO / ESTADO_INVALIDO,
  400 motivo obligatorio en reapertura).
- Inmutabilidad del snapshot: modificar Nota y ConfiguracionBoletin en BD tras
  aprobar v1 NO altera ``GET datos-pdf/`` ni ``GET datos-pdf/?version=1``.
- Reapertura corta publicación inmediatamente: ``v1.publicada=False``,
  ``suspendida_en != None``, ``motivo_reapertura`` registrado.
- Nueva aprobación crea v2 sin sobrescribir historial: v1 y v2 coexisten en
  ``/versiones/`` y ``datos-pdf/?version=1`` vs ``?version=2`` devuelven sus
  respectivos snapshots inmutables.
- Auditoría completa (``creado``, ``estudiantes_actualizados``, ``aprobado``,
  ``publicado``, ``reabierto``, ``descarga_interna``) con usuario, acción,
  fecha y motivo.
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from multisede.models import PermisoSede, Sede
from secretaria.models import (
    Alumno,
    ConfiguracionGrado,
    ConfiguracionSistema,
    Inscripcion,
    Representante,
)

from .models import (
    AuditoriaLoteBoletin,
    ConfiguracionBoletin,
    ConfiguracionCalificacion,
    GradoSeccion,
    Lapso,
    LoteBoletin,
    Materia,
    Nota,
    ObservacionBoletin,
    PeriodoEscolar,
    VersionLoteBoletin,
)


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


class BoletinesFase4BaseTestCase(TestCase):
    URL_LOTES = '/api/academico/boletines/lotes/'

    def setUp(self):
        self.config_sede_a = ConfiguracionSistema.objects.create(
            nombre_colegio='U.E. Colegio Bolívar Sede A',
            rif='J-12345678-9',
            direccion_colegio='Av. Principal #10',
            telefono_colegio='0212-5550000',
            correo_colegio='info@colegioa.edu.ve',
            municipio='Chacao',
            estado_colegio='Miranda',
            fecha_inicio_inscripciones=date(2026, 7, 1),
            fecha_fin_inscripciones=date(2026, 9, 15),
            fecha_inicio_ano_escolar=date(2026, 9, 1),
            fecha_fin_ano_escolar=date(2027, 7, 31),
            periodo_escolar_activo='2026-2027',
        )
        self.sede_a = Sede.objects.create(
            nombre='Sede Media A',
            configuracion=self.config_sede_a,
        )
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
        ConfiguracionGrado.objects.create(
            grado=self.grado_a1, grado_seccion=self.grado_a1.nombre, cupos_maximos=30,
        )

        self.lapso_1 = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2026-2027',
            periodo=self.periodo_a,
            fecha_inicio=date(2026, 9, 15),
            fecha_fin=date(2026, 12, 15),
            activo=True,
        )
        self.lapso_2 = Lapso.objects.create(
            nombre='2do Lapso',
            periodo_escolar='2026-2027',
            periodo=self.periodo_a,
            fecha_inicio=date(2027, 1, 10),
            fecha_fin=date(2027, 3, 30),
            activo=False,
        )
        self.lapso_3 = Lapso.objects.create(
            nombre='3er Lapso',
            periodo_escolar='2026-2027',
            periodo=self.periodo_a,
            fecha_inicio=date(2027, 4, 10),
            fecha_fin=date(2027, 7, 15),
            activo=False,
        )

        # Usuarios de todos los roles relevantes
        self.director_a = _crear_usuario('director_a', 'director', 'Carlos', 'Mendoza')
        self._conceder(self.director_a, self.sede_a, 'director')

        self.secretaria_a = _crear_usuario('secretaria_a', 'secretaria', 'Elena', 'Rojas')
        self._conceder(self.secretaria_a, self.sede_a, 'secretaria')

        self.coordinador_a = _crear_usuario('coord_a', 'coordinador', 'Luis', 'Vega')
        self._conceder(self.coordinador_a, self.sede_a, 'secretaria')

        self.admin_a = _crear_usuario('admin_a', 'administrador', 'Sofia', 'Admin')
        self._conceder(self.admin_a, self.sede_a, 'administrador')

        self.sistemas_a = _crear_usuario('sistemas_a', 'sistemas', 'Diego', 'Sistemas')
        self._conceder(self.sistemas_a, self.sede_a, 'sistemas')

        self.docente_a = _crear_usuario('docente_a', 'docente', 'Ana', 'Ruiz')
        self._conceder(self.docente_a, self.sede_a, 'secretaria')

        self.cajero_a = _crear_usuario('cajero_a', 'cajero', 'Pedro', 'Caja')
        self._conceder(self.cajero_a, self.sede_a, 'cajero')

        self.director_b = _crear_usuario('director_b', 'director', 'Marta', 'Brito')
        self._conceder(self.director_b, self.sede_b, 'director')

        self.superuser = _crear_usuario(
            'super_boletin', 'sistemas', 'Super', 'User', is_superuser=True
        )

        self.config_boletin = ConfiguracionBoletin.objects.create(
            sede=self.sede_a,
            nivel='media_general',
            titulo_encabezado='BOLETÍN OFICIAL VERSIÓN ORIGINAL',
            subtitulo_encabezado='Educación Media General',
            firmante_cargo='Director',
            firmante_nombres='Carlos',
            firmante_apellidos='Mendoza',
            firmante_cedula='V-10.000.001',
        )

        self.mat_matematica = Materia.objects.create(
            nombre='Matemática',
            codigo='MAT-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            docente=self.docente_a,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
            activa=True,
        )
        self.mat_historia = Materia.objects.create(
            nombre='Historia',
            codigo='HIS-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            docente=self.docente_a,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
            activa=True,
        )

        self.rep = Representante.objects.create(
            nombre='María',
            apellido='Pérez',
            cedula='V-12345678',
            telefono='04141112233',
            correo='maria@example.com',
            direccion='Av. Principal',
        )
        self.alumno_1 = self._crear_alumno('Andrés', 'Alvarez', 'CE-2026-001')
        self.alumno_2 = self._crear_alumno('Beatriz', 'Benítez', 'CE-2026-002')

    def _conceder(self, user, sede, rol):
        PermisoSede.objects.create(user=user, sede=sede, rol=rol, activo=True)

    def _crear_alumno(self, nombre, apellido, cedula_escolar):
        alumno = Alumno.objects.create(
            nombre=nombre,
            apellido=apellido,
            cedula_escolar=cedula_escolar,
            fecha_nacimiento=date(2012, 5, 10),
            grado_seccion=self.grado_a1.nombre,
            representante=self.rep,
            sede=self.sede_a,
            activo=True,
        )
        Inscripcion.objects.create(
            alumno=alumno,
            periodo_escolar=self.periodo_a.nombre,
            periodo=self.periodo_a,
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            sede=self.sede_a,
            tipo_ingreso='regular',
            usuario_registro=self.director_a,
        )
        return alumno

    def _client(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _cargar_nota(self, alumno, materia, lapso, valor):
        ConfiguracionCalificacion.objects.update_or_create(
            materia=materia,
            lapso=lapso,
            defaults={'motor': 'legacy', 'evaluaciones_esperadas': 1},
        )
        nota, _ = Nota.objects.update_or_create(
            alumno=alumno,
            materia=materia,
            lapso=lapso,
            defaults={'evaluacion_1': Decimal(str(valor))},
        )
        return nota

    def _cargar_notas_y_observaciones_completas(self):
        self.nota_a1_mat = self._cargar_nota(
            self.alumno_1, self.mat_matematica, self.lapso_1, '18.00'
        )
        self.nota_a1_his = self._cargar_nota(
            self.alumno_1, self.mat_historia, self.lapso_1, '16.00'
        )
        self.nota_a2_mat = self._cargar_nota(
            self.alumno_2, self.mat_matematica, self.lapso_1, '14.00'
        )
        self.nota_a2_his = self._cargar_nota(
            self.alumno_2, self.mat_historia, self.lapso_1, '15.00'
        )
        ObservacionBoletin.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            lapso=self.lapso_1,
            alumno=self.alumno_1,
            texto='Excelente desempeño en el lapso.',
            estado='listo',
            actualizado_por=self.docente_a,
        )
        ObservacionBoletin.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            lapso=self.lapso_1,
            alumno=self.alumno_2,
            texto='Buen avance general.',
            estado='listo',
            actualizado_por=self.docente_a,
        )

    def _crear_lote_via_api(self, user=None):
        resp = self._client(user or self.secretaria_a).post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        return resp.data['id']


class BoletinesFase4PermisosTests(BoletinesFase4BaseTestCase):
    def test_matriz_permisos_aprobar_publicar_reabrir_versiones_y_descarga(self):
        self._cargar_notas_y_observaciones_completas()
        lote_id = self._crear_lote_via_api(self.secretaria_a)

        url_aprobar = f'{self.URL_LOTES}{lote_id}/aprobar/'
        url_publicar = f'{self.URL_LOTES}{lote_id}/publicar/'
        url_reabrir = f'{self.URL_LOTES}{lote_id}/reabrir/'
        url_versiones = f'{self.URL_LOTES}{lote_id}/versiones/'
        url_descarga = f'{self.URL_LOTES}{lote_id}/registrar-descarga/'
        url_pdf = f'{self.URL_LOTES}{lote_id}/datos-pdf/'

        # Ningún rol distinto de Director/superuser puede aprobar, publicar ni reabrir
        for rol_user in (
            self.secretaria_a,
            self.coordinador_a,
            self.admin_a,
            self.sistemas_a,
            self.docente_a,
            self.cajero_a,
            self.director_b,  # Director de otra sede -> 403
        ):
            self.assertEqual(
                self._client(rol_user).post(url_aprobar, {}, format='json').status_code,
                403,
                f'aprobar debería retornar 403 para {rol_user.username}',
            )
            self.assertEqual(
                self._client(rol_user).post(url_publicar, {}, format='json').status_code,
                403,
                f'publicar debería retornar 403 para {rol_user.username}',
            )
            self.assertEqual(
                self._client(rol_user).post(
                    url_reabrir, {'motivo': 'Corrección solicitada'}, format='json'
                ).status_code,
                403,
                f'reabrir debería retornar 403 para {rol_user.username}',
            )

        # Director de la sede sí puede aprobar, publicar y reabrir
        r_aprobar = self._client(self.director_a).post(url_aprobar, {}, format='json')
        self.assertEqual(r_aprobar.status_code, 200, r_aprobar.data)
        self.assertEqual(r_aprobar.data['estado'], 'aprobado')

        r_publicar = self._client(self.director_a).post(url_publicar, {}, format='json')
        self.assertEqual(r_publicar.status_code, 200, r_publicar.data)
        self.assertEqual(r_publicar.data['estado'], 'publicado')

        r_reabrir = self._client(self.director_a).post(
            url_reabrir, {'motivo': 'Corrección de nota en Matemática'}, format='json'
        )
        self.assertEqual(r_reabrir.status_code, 200, r_reabrir.data)
        self.assertEqual(r_reabrir.data['estado'], 'reabierto')

        # Director, Secretaría y Coordinador sí pueden consultar versiones, datos-pdf y registrar descarga
        for staff_user in (self.director_a, self.secretaria_a, self.coordinador_a):
            self.assertEqual(
                self._client(staff_user).get(url_versiones).status_code,
                200,
                f'versiones debería retornar 200 para {staff_user.username}',
            )
            self.assertEqual(
                self._client(staff_user).get(url_pdf).status_code,
                200,
                f'datos-pdf debería retornar 200 para {staff_user.username}',
            )
            self.assertEqual(
                self._client(staff_user).post(
                    url_descarga, {'origen': 'vista_previa'}, format='json'
                ).status_code,
                201,
                f'registrar-descarga debería retornar 201 para {staff_user.username}',
            )

        # Docente, Cajero y Director de otra sede no tienen acceso a versiones ni registrar descarga
        for no_permitido in (self.docente_a, self.cajero_a, self.director_b):
            self.assertEqual(
                self._client(no_permitido).get(url_versiones).status_code, 403
            )
            self.assertEqual(
                self._client(no_permitido).post(url_descarga, {}, format='json').status_code,
                403,
            )


class BoletinesFase4TransicionesTests(BoletinesFase4BaseTestCase):
    def test_no_se_puede_aprobar_lote_incompleto(self):
        # Sin notas ni observaciones -> estado incompleto
        lote_id = self._crear_lote_via_api(self.director_a)
        resp = self._client(self.director_a).post(
            f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json'
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data['codigo'], 'LOTE_INCOMPLETO')
        self.assertIn('checklist', resp.data)
        self.assertFalse(resp.data['checklist']['listo_para_boletin'])
        self.assertEqual(VersionLoteBoletin.objects.filter(lote_id=lote_id).count(), 0)

    def test_no_se_puede_aprobar_con_cero_incluidos(self):
        self._cargar_notas_y_observaciones_completas()
        lote_id = self._crear_lote_via_api(self.director_a)
        # Excluir a ambos estudiantes
        patch_resp = self._client(self.director_a).patch(
            f'{self.URL_LOTES}{lote_id}/estudiantes/',
            {
                'estudiantes': [
                    {
                        'alumno_id': self.alumno_1.id,
                        'incluido': False,
                        'motivo_exclusion': 'Retiro temporal del colegio',
                    },
                    {
                        'alumno_id': self.alumno_2.id,
                        'incluido': False,
                        'motivo_exclusion': 'Traslado pendiente de acta',
                    },
                ]
            },
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)

        resp = self._client(self.director_a).post(
            f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json'
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data['codigo'], 'LOTE_INCOMPLETO')

    def test_transiciones_invalidas_publicar_reabrir_y_doble_aprobacion(self):
        self._cargar_notas_y_observaciones_completas()
        lote_id = self._crear_lote_via_api(self.director_a)
        client = self._client(self.director_a)

        # Lote listo: no se puede publicar ni reabrir antes de aprobar
        r_pub_listo = client.post(f'{self.URL_LOTES}{lote_id}/publicar/', {}, format='json')
        self.assertEqual(r_pub_listo.status_code, 409)
        self.assertEqual(r_pub_listo.data['codigo'], 'ESTADO_INVALIDO')

        r_reab_listo = client.post(
            f'{self.URL_LOTES}{lote_id}/reabrir/',
            {'motivo': 'Intento inválido sobre lote listo'},
            format='json',
        )
        self.assertEqual(r_reab_listo.status_code, 409)
        self.assertEqual(r_reab_listo.data['codigo'], 'ESTADO_INVALIDO')

        # Aprobar -> 200
        r_aprobar = client.post(f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json')
        self.assertEqual(r_aprobar.status_code, 200)
        self.assertEqual(r_aprobar.data['version_actual'], 1)
        self.assertEqual(r_aprobar.data['aprobado_por_nombre'], 'Carlos Mendoza')
        self.assertIsNotNone(r_aprobar.data['aprobado_en'])

        # Volver a aprobar un lote ya aprobado -> 409 ESTADO_INVALIDO
        r_aprobar_dup = client.post(f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json')
        self.assertEqual(r_aprobar_dup.status_code, 409)
        self.assertEqual(r_aprobar_dup.data['codigo'], 'ESTADO_INVALIDO')

        # Reabrir sin motivo o motivo muy corto -> 400
        r_sin_motivo = client.post(f'{self.URL_LOTES}{lote_id}/reabrir/', {}, format='json')
        self.assertEqual(r_sin_motivo.status_code, 400)
        r_corto = client.post(
            f'{self.URL_LOTES}{lote_id}/reabrir/', {'motivo': 'abc'}, format='json'
        )
        self.assertEqual(r_corto.status_code, 400)

        # Reabrir desde aprobado -> 200
        r_reab = client.post(
            f'{self.URL_LOTES}{lote_id}/reabrir/',
            {'motivo': 'Revisión adicional antes de publicar'},
            format='json',
        )
        self.assertEqual(r_reab.status_code, 200)
        self.assertEqual(r_reab.data['estado'], 'reabierto')

        # En estado reabierto no se puede publicar sin aprobar primero
        r_pub_reab = client.post(f'{self.URL_LOTES}{lote_id}/publicar/', {}, format='json')
        self.assertEqual(r_pub_reab.status_code, 409)
        self.assertEqual(r_pub_reab.data['codigo'], 'ESTADO_INVALIDO')


class BoletinesFase4SnapshotInmutabilidadYVersionesTests(BoletinesFase4BaseTestCase):
    def _buscar_nota_mat(self, payload, alumno_id):
        est = next(e for e in payload['estudiantes'] if e['alumno_id'] == alumno_id)
        mat = next(m for m in est['materias'] if m['materia_id'] == self.mat_matematica.id)
        return mat['lapso_1'], est['promedio_estudiante']

    def test_snapshot_inmutable_reapertura_corta_publicacion_y_v2_no_sobrescribe_v1(self):
        self._cargar_notas_y_observaciones_completas()
        lote_id = self._crear_lote_via_api(self.secretaria_a)
        director = self._client(self.director_a)
        secretaria = self._client(self.secretaria_a)

        # 1. Aprobar v1
        r_ap1 = director.post(f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json')
        self.assertEqual(r_ap1.status_code, 200, r_ap1.data)
        self.assertEqual(r_ap1.data['version_actual'], 1)
        self.assertEqual(r_ap1.data['version_creada']['numero_version'], 1)
        self.assertEqual(r_ap1.data['version_creada']['total_estudiantes'], 2)

        # Verificar snapshot v1
        r_pdf_v1_antes = secretaria.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/')
        self.assertEqual(r_pdf_v1_antes.status_code, 200)
        self.assertEqual(r_pdf_v1_antes.data['lote']['estado'], 'aprobado')
        self.assertEqual(r_pdf_v1_antes.data['lote']['version_actual'], 1)
        self.assertEqual(
            r_pdf_v1_antes.data['configuracion']['titulo_encabezado'],
            'BOLETÍN OFICIAL VERSIÓN ORIGINAL',
        )
        nota_mat_v1, prom_v1 = self._buscar_nota_mat(r_pdf_v1_antes.data, self.alumno_1.id)
        self.assertEqual(nota_mat_v1, '18')
        self.assertEqual(prom_v1, '17.00')

        # 2. Modificar Nota y ConfiguracionBoletin en vivo en BD
        self.nota_a1_mat.evaluacion_1 = Decimal('10.00')
        self.nota_a1_mat.save(update_fields=['evaluacion_1'])
        self.config_boletin.titulo_encabezado = 'BOLETÍN MODIFICADO EN VIVO'
        self.config_boletin.save(update_fields=['titulo_encabezado'])

        # 3. GET datos-pdf/ y GET datos-pdf/?version=1 siguen devolviendo v1 congelada!
        for url in (
            f'{self.URL_LOTES}{lote_id}/datos-pdf/',
            f'{self.URL_LOTES}{lote_id}/datos-pdf/?version=1',
        ):
            r_inmutable = secretaria.get(url)
            self.assertEqual(r_inmutable.status_code, 200)
            self.assertEqual(
                r_inmutable.data['configuracion']['titulo_encabezado'],
                'BOLETÍN OFICIAL VERSIÓN ORIGINAL',
            )
            nota_mat, prom = self._buscar_nota_mat(r_inmutable.data, self.alumno_1.id)
            self.assertEqual(nota_mat, '18')
            self.assertEqual(prom, '17.00')

        # Versión inexistente -> 404; no numérica -> 400
        self.assertEqual(
            secretaria.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/?version=99').status_code,
            404,
        )
        self.assertEqual(
            secretaria.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/?version=abc').status_code,
            400,
        )

        # 4. Publicar v1
        r_pub1 = director.post(f'{self.URL_LOTES}{lote_id}/publicar/', {}, format='json')
        self.assertEqual(r_pub1.status_code, 200)
        self.assertEqual(r_pub1.data['estado'], 'publicado')
        self.assertEqual(r_pub1.data['publicado_por_nombre'], 'Carlos Mendoza')
        self.assertIsNotNone(r_pub1.data['publicado_en'])

        v1 = VersionLoteBoletin.objects.get(lote_id=lote_id, numero_version=1)
        self.assertTrue(v1.publicada)
        self.assertEqual(v1.publicada_por_id, self.director_a.id)
        self.assertIsNotNone(v1.publicada_en)

        # 5. Reabrir corta publicación inmediatamente
        motivo_reapertura = 'Se detectó error de transcripción en Matemática de Andrés'
        r_reab = director.post(
            f'{self.URL_LOTES}{lote_id}/reabrir/',
            {'motivo': motivo_reapertura},
            format='json',
        )
        self.assertEqual(r_reab.status_code, 200)
        self.assertEqual(r_reab.data['estado'], 'reabierto')

        v1.refresh_from_db()
        self.assertFalse(v1.publicada)
        self.assertIsNotNone(v1.suspendida_en)
        self.assertEqual(v1.suspendida_por_id, self.director_a.id)
        self.assertEqual(v1.motivo_reapertura, motivo_reapertura)

        # En estado reabierto, datos-pdf sin ?version muestra datos vivos actualizados
        r_vivo = secretaria.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/')
        self.assertEqual(r_vivo.status_code, 200)
        self.assertEqual(
            r_vivo.data['configuracion']['titulo_encabezado'],
            'BOLETÍN MODIFICADO EN VIVO',
        )
        nota_viva, prom_vivo = self._buscar_nota_mat(r_vivo.data, self.alumno_1.id)
        self.assertEqual(nota_viva, '10')
        self.assertEqual(prom_vivo, '13.00')

        # 6. Volver a aprobar crea v2 sin sobrescribir v1
        r_ap2 = director.post(f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json')
        self.assertEqual(r_ap2.status_code, 200)
        self.assertEqual(r_ap2.data['version_actual'], 2)
        self.assertEqual(r_ap2.data['version_creada']['numero_version'], 2)

        r_pub2 = director.post(f'{self.URL_LOTES}{lote_id}/publicar/', {}, format='json')
        self.assertEqual(r_pub2.status_code, 200)

        # Registrar descarga interna
        r_desc = secretaria.post(
            f'{self.URL_LOTES}{lote_id}/registrar-descarga/',
            {'origen': 'pdf_lote_completo'},
            format='json',
        )
        self.assertEqual(r_desc.status_code, 201)
        self.assertEqual(r_desc.data['accion'], 'descarga_interna')
        self.assertEqual(r_desc.data['usuario_nombre'], 'Elena Rojas')
        self.assertEqual(r_desc.data['version_numero'], 2)
        self.assertEqual(r_desc.data['detalle']['origen'], 'pdf_lote_completo')

        # 7. Comparar ?version=1 vs ?version=2
        r_v1 = secretaria.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/?version=1')
        r_v2 = secretaria.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/?version=2')
        self.assertEqual(r_v1.status_code, 200)
        self.assertEqual(r_v2.status_code, 200)

        nota_1, prom_1 = self._buscar_nota_mat(r_v1.data, self.alumno_1.id)
        nota_2, prom_2 = self._buscar_nota_mat(r_v2.data, self.alumno_1.id)
        self.assertEqual((nota_1, prom_1), ('18', '17.00'))
        self.assertEqual((nota_2, prom_2), ('10', '13.00'))
        self.assertEqual(
            r_v1.data['configuracion']['titulo_encabezado'],
            'BOLETÍN OFICIAL VERSIÓN ORIGINAL',
        )
        self.assertEqual(
            r_v2.data['configuracion']['titulo_encabezado'],
            'BOLETÍN MODIFICADO EN VIVO',
        )

        # 8. Consultar /versiones/ y verificar historial completo y auditoría
        r_vers = secretaria.get(f'{self.URL_LOTES}{lote_id}/versiones/')
        self.assertEqual(r_vers.status_code, 200)
        self.assertEqual(r_vers.data['lote_id'], lote_id)
        self.assertEqual(r_vers.data['estado'], 'publicado')
        self.assertEqual(r_vers.data['version_actual'], 2)

        versiones = r_vers.data['versiones']
        self.assertEqual([v['numero_version'] for v in versiones], [2, 1])
        self.assertTrue(versiones[0]['publicada'])
        self.assertFalse(versiones[1]['publicada'])
        self.assertEqual(versiones[1]['motivo_reapertura'], motivo_reapertura)
        self.assertIsNotNone(versiones[1]['suspendida_en'])
        self.assertEqual(versiones[1]['suspendida_por_nombre'], 'Carlos Mendoza')

        auditoria = r_vers.data['auditoria']
        acciones = [ev['accion'] for ev in auditoria]
        self.assertIn('creado', acciones)
        self.assertIn('aprobado', acciones)
        self.assertIn('publicado', acciones)
        self.assertIn('reabierto', acciones)
        self.assertIn('descarga_interna', acciones)

        ev_reabierto = next(ev for ev in auditoria if ev['accion'] == 'reabierto')
        self.assertEqual(ev_reabierto['usuario_nombre'], 'Carlos Mendoza')
        self.assertEqual(ev_reabierto['motivo'], motivo_reapertura)
        self.assertEqual(ev_reabierto['version_numero'], 1)
        self.assertIsNotNone(ev_reabierto['creado_en'])

        ev_creado = next(ev for ev in auditoria if ev['accion'] == 'creado')
        self.assertEqual(ev_creado['usuario_nombre'], 'Elena Rojas')

        # Verificar que también se audita estudiantes_actualizados
        self.assertEqual(
            AuditoriaLoteBoletin.objects.filter(lote_id=lote_id, accion='aprobado').count(),
            2,
        )

    def test_auditoria_estudiantes_actualizados(self):
        self._cargar_notas_y_observaciones_completas()
        lote_id = self._crear_lote_via_api(self.secretaria_a)

        patch_resp = self._client(self.coordinador_a).patch(
            f'{self.URL_LOTES}{lote_id}/estudiantes/',
            {
                'estudiantes': [
                    {
                        'alumno_id': self.alumno_2.id,
                        'incluido': False,
                        'motivo_exclusion': 'Retiro médico justificado',
                    }
                ]
            },
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)

        r_vers = self._client(self.secretaria_a).get(
            f'{self.URL_LOTES}{lote_id}/versiones/'
        )
        self.assertEqual(r_vers.status_code, 200)
        ev_est = next(
            (ev for ev in r_vers.data['auditoria'] if ev['accion'] == 'estudiantes_actualizados'),
            None,
        )
        self.assertIsNotNone(ev_est)
        self.assertEqual(ev_est['usuario_nombre'], 'Luis Vega')
        self.assertEqual(ev_est['detalle']['excluidos_en_accion'], 1)

    def test_detalle_lote_aprobado_y_publicado_devuelve_checklist_congelado(self):
        """GET /lotes/<pk>/ en lote aprobado/publicado debe leer el checklist
        congelado del snapshot sin recalcular en vivo ni mutar el lote."""
        self._cargar_notas_y_observaciones_completas()
        lote_id = self._crear_lote_via_api(self.secretaria_a)
        director = self._client(self.director_a)

        r_ap = director.post(f'{self.URL_LOTES}{lote_id}/aprobar/', {}, format='json')
        self.assertEqual(r_ap.status_code, 200, r_ap.data)

        # Alterar datos vivos en BD (eliminar observaciones y notas, e inscribir un nuevo alumno)
        ObservacionBoletin.objects.filter(
            periodo=self.periodo_a, grado=self.grado_a1, lapso=self.lapso_1
        ).delete()
        Nota.objects.filter(lapso=self.lapso_1).delete()
        self._crear_alumno('Carlos', 'Cardenas', 'CE-2026-099')

        # En estado aprobado, GET detalle conserva el checklist congelado de v1
        r_det_ap = director.get(f'{self.URL_LOTES}{lote_id}/')
        self.assertEqual(r_det_ap.status_code, 200)
        self.assertEqual(r_det_ap.data['estado'], 'aprobado')
        self.assertTrue(r_det_ap.data['checklist']['listo_para_boletin'])
        self.assertEqual(r_det_ap.data['checklist']['total_estudiantes'], 2)
        self.assertEqual(r_det_ap.data['checklist']['notas']['faltantes_count'], 0)
        self.assertEqual(r_det_ap.data['checklist']['observaciones']['faltantes_count'], 0)
        # Tampoco sincroniza al alumno nuevo dentro del lote aprobado
        self.assertEqual(r_det_ap.data['total_incluidos'], 2)

        # Publicar y verificar igualmente checklist congelado en estado publicado
        r_pub = director.post(f'{self.URL_LOTES}{lote_id}/publicar/', {}, format='json')
        self.assertEqual(r_pub.status_code, 200)

        r_det_pub = director.get(f'{self.URL_LOTES}{lote_id}/')
        self.assertEqual(r_det_pub.status_code, 200)
        self.assertEqual(r_det_pub.data['estado'], 'publicado')
        self.assertTrue(r_det_pub.data['checklist']['listo_para_boletin'])
        self.assertEqual(r_det_pub.data['checklist']['total_estudiantes'], 2)
        self.assertEqual(r_det_pub.data['checklist']['notas']['faltantes_count'], 0)
        self.assertEqual(r_det_pub.data['checklist']['observaciones']['faltantes_count'], 0)
