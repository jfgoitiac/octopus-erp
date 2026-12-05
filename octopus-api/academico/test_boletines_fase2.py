"""Pruebas de Fase 2 — Observaciones del Profesor Guía, Excepciones N/E y Checklist.

Cubre:
- Permisos de observaciones: docente no guía (403 lectura y escritura),
  staff de gestión (lectura con puede_editar=False, 403 en PUT si no es guía),
  cajero/cobranza (403) y anónimo (401).
- Colaboración concurrente de dos profesores guía en la misma sección:
  detección de conflictos de versión (409 VERSION_CONFLICT) atómica sin
  sobrescribir cambios previos, y guardado exitoso tras recargar versión.
- Regla ``marcar_listo``: rechazo 400 con observaciones vacías, éxito con texto
  y reflejo inmediato en checklist.
- Excepciones ``N/E`` (individual y de sección): permisos exclusivos de
  ``CanGestionBoletines`` (docente y cajero -> 403), desbloqueo granular en
  checklist, revocación con auditoría que re-expone el faltante, y
  ``calcular_promedio_con_ne`` demostrando que ``N/E`` jamás se vuelve ``0``.
- ``mis-secciones-guia`` devolviendo únicamente las secciones activas del guía.
"""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from multisede.models import PermisoSede, Sede
from secretaria.models import Alumno, Representante

from .boletines_services import (
    calcular_promedio_con_ne,
    evaluar_completitud_seccion,
    tiene_excepcion_ne,
)
from .models import (
    ConfiguracionCalificacion,
    Docente,
    ExcepcionNoEvaluado,
    GradoSeccion,
    Lapso,
    Materia,
    Nota,
    ObservacionBoletin,
    OrdenMateriaBoletin,
    PeriodoEscolar,
    ProfesorGuiaSeccion,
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


class BoletinesFase2BaseTestCase(TestCase):
    URL_MIS_SECCIONES = '/api/academico/boletines/mis-secciones-guia/'
    URL_OBSERVACIONES = '/api/academico/boletines/observaciones/'
    URL_EXCEPCIONES = '/api/academico/boletines/excepciones-ne/'
    URL_CHECKLIST = '/api/academico/boletines/checklist/'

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

        self.director_a = _crear_usuario('director_a', 'director', 'Carlos', 'Mendoza')
        self._conceder(self.director_a, self.sede_a, 'director')

        self.secretaria_a = _crear_usuario('secretaria_a', 'secretaria', 'Elena', 'Rojas')
        self._conceder(self.secretaria_a, self.sede_a, 'secretaria')

        self.coordinador_a = _crear_usuario('coordinador_a', 'coordinador', 'Pedro', 'Silva')
        self._conceder(self.coordinador_a, self.sede_a, 'coordinador')

        self.cajero_a = _crear_usuario('cajero_a', 'cajero', 'Mario', 'Caja')
        self._conceder(self.cajero_a, self.sede_a, 'cajero')

        self.doc_guia_a = self._crear_docente('guia_a', self.sede_a, 'Ana', 'Ruiz')
        self.doc_guia_b = self._crear_docente('guia_b', self.sede_a, 'Luis', 'Soto')
        self.doc_otro = self._crear_docente('doc_otro', self.sede_a, 'Rosa', 'Diaz')

        ProfesorGuiaSeccion.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            docente=self.doc_guia_a,
            es_principal=True,
            activo=True,
        )
        ProfesorGuiaSeccion.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            docente=self.doc_guia_b,
            es_principal=False,
            activo=True,
        )
        ProfesorGuiaSeccion.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a2,
            docente=self.doc_otro,
            es_principal=True,
            activo=True,
        )

        self.rep = Representante.objects.create(
            cedula='V-12345678',
            nombre='Jorge',
            apellido='Perez',
            telefono='04141234567',
            correo='jorge@example.com',
            direccion='Av. Principal',
        )
        self.alumno_1 = Alumno.objects.create(
            cedula_escolar='CE-001',
            nombre='Mateo',
            apellido='Acosta',
            grado_seccion=self.grado_a1.nombre,
            representante=self.rep,
            sede=self.sede_a,
            activo=True,
        )
        self.alumno_2 = Alumno.objects.create(
            cedula_escolar='CE-002',
            nombre='Sofia',
            apellido='Blanco',
            grado_seccion=self.grado_a1.nombre,
            representante=self.rep,
            sede=self.sede_a,
            activo=True,
        )
        self.alumno_otro_grado = Alumno.objects.create(
            cedula_escolar='CE-003',
            nombre='Lucas',
            apellido='Castro',
            grado_seccion=self.grado_a2.nombre,
            representante=self.rep,
            sede=self.sede_a,
            activo=True,
        )

        self.mat_matematica = Materia.objects.create(
            nombre='Matemática',
            codigo='MAT-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            docente=self.doc_guia_a.user,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
        )
        self.mat_historia = Materia.objects.create(
            nombre='Historia',
            codigo='HIS-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            docente=self.doc_guia_b.user,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
        )

        self.client = APIClient()

    def _conceder(self, user, sede, rol=None):
        return PermisoSede.objects.create(
            user=user,
            sede=sede,
            rol=rol or user.perfil.rol,
            activo=True,
        )

    def _crear_docente(self, username, sede, first_name, last_name, activo=True):
        user = _crear_usuario(username, 'docente', first_name, last_name)
        self._conceder(user, sede, 'docente')
        return Docente.objects.create(
            user=user,
            sede=sede,
            activo=activo,
            especialidad='General',
        )

    def _cargar_nota_legacy_completa(self, alumno, materia, lapso, valor=Decimal('16')):
        ConfiguracionCalificacion.objects.update_or_create(
            materia=materia,
            lapso=lapso,
            defaults={'motor': 'legacy', 'evaluaciones_esperadas': 2},
        )
        Nota.objects.update_or_create(
            alumno=alumno,
            materia=materia,
            lapso=lapso,
            defaults={
                'evaluacion_1': valor,
                'evaluacion_2': valor,
            },
        )


class ObservacionesBoletinTests(BoletinesFase2BaseTestCase):
    def _params(self, grado=None):
        return {
            'periodo_id': self.periodo_a.id,
            'grado_id': (grado or self.grado_a1).id,
            'lapso_id': self.lapso_1.id,
        }

    def test_docente_no_guia_recibe_403_al_leer_y_escribir_observaciones(self):
        self.client.force_authenticate(user=self.doc_otro.user)

        resp_get = self.client.get(self.URL_OBSERVACIONES, self._params(self.grado_a1))
        self.assertEqual(resp_get.status_code, 403)

        resp_put = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(self.grado_a1),
                'marcar_listo': False,
                'observaciones': [
                    {'alumno_id': self.alumno_1.id, 'texto': 'Intento no autorizado', 'version': 0}
                ],
            },
            format='json',
        )
        self.assertEqual(resp_put.status_code, 403)
        self.assertEqual(ObservacionBoletin.objects.count(), 0)

    def test_anonimo_401_y_cajero_403_en_observaciones(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.URL_OBSERVACIONES, self._params()).status_code, 401)

        self.client.force_authenticate(user=self.cajero_a)
        self.assertEqual(self.client.get(self.URL_OBSERVACIONES, self._params()).status_code, 403)
        self.assertEqual(
            self.client.put(
                self.URL_OBSERVACIONES,
                {**self._params(), 'marcar_listo': False, 'observaciones': []},
                format='json',
            ).status_code,
            403,
        )

    def test_staff_puede_leer_con_puede_editar_false_pero_recibe_403_en_put(self):
        for usuario in (self.secretaria_a, self.coordinador_a, self.director_a):
            self.client.force_authenticate(user=usuario)
            with self.subTest(rol=usuario.perfil.rol):
                resp_get = self.client.get(self.URL_OBSERVACIONES, self._params())
                self.assertEqual(resp_get.status_code, 200, resp_get.content)
                self.assertFalse(resp_get.data['puede_editar'])
                self.assertEqual(resp_get.data['resumen']['total_estudiantes'], 2)

                resp_put = self.client.put(
                    self.URL_OBSERVACIONES,
                    {
                        **self._params(),
                        'marcar_listo': False,
                        'observaciones': [
                            {
                                'alumno_id': self.alumno_1.id,
                                'texto': 'Staff editando',
                                'estado': 'borrador',
                                'version': 0,
                            }
                        ],
                    },
                    format='json',
                )
                self.assertEqual(resp_put.status_code, 403)

    def test_dos_profesores_guia_colaboran_con_deteccion_de_conflicto_409_atomico(self):
        # Guía A lee inicialmente (version 0)
        self.client.force_authenticate(user=self.doc_guia_a.user)
        resp_init = self.client.get(self.URL_OBSERVACIONES, self._params())
        self.assertEqual(resp_init.status_code, 200)
        self.assertTrue(resp_init.data['puede_editar'])
        self.assertEqual(resp_init.data['observaciones'][0]['version'], 0)

        # Guía A guarda para alumno_1 (version 0 -> 1)
        resp_a = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(),
                'marcar_listo': False,
                'observaciones': [
                    {
                        'alumno_id': self.alumno_1.id,
                        'texto': 'Excelente desempeño en clase.',
                        'estado': 'borrador',
                        'version': 0,
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp_a.status_code, 200, resp_a.content)
        obs_map_a = {o['alumno_id']: o for o in resp_a.data['observaciones']}
        self.assertEqual(obs_map_a[self.alumno_1.id]['version'], 1)
        self.assertEqual(obs_map_a[self.alumno_2.id]['version'], 0)

        # Guía B intenta guardar con version 0 para alumno_1 (desactualizada) y alumno_2
        self.client.force_authenticate(user=self.doc_guia_b.user)
        resp_conflict = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(),
                'marcar_listo': False,
                'observaciones': [
                    {
                        'alumno_id': self.alumno_1.id,
                        'texto': 'Texto de Guía B que no debe sobrescribir.',
                        'estado': 'borrador',
                        'version': 0,
                    },
                    {
                        'alumno_id': self.alumno_2.id,
                        'texto': 'Tampoco debe guardarse por atomicidad.',
                        'estado': 'borrador',
                        'version': 0,
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp_conflict.status_code, 409, resp_conflict.content)
        self.assertEqual(resp_conflict.data['codigo'], 'VERSION_CONFLICT')
        self.assertEqual(len(resp_conflict.data['conflictos']), 1)
        conflicto = resp_conflict.data['conflictos'][0]
        self.assertEqual(conflicto['alumno_id'], self.alumno_1.id)
        self.assertEqual(conflicto['version_enviada'], 0)
        self.assertEqual(conflicto['version_actual'], 1)
        self.assertEqual(conflicto['texto_actual'], 'Excelente desempeño en clase.')

        # Confirmar que NO sobrescribió alumno_1 ni creó alumno_2 (atómico)
        obs_1 = ObservacionBoletin.objects.get(alumno=self.alumno_1, lapso=self.lapso_1)
        self.assertEqual(obs_1.texto, 'Excelente desempeño en clase.')
        self.assertEqual(obs_1.version, 1)
        self.assertFalse(
            ObservacionBoletin.objects.filter(alumno=self.alumno_2, lapso=self.lapso_1).exists()
        )

        # Guía B recarga (version 1) y guarda exitosamente (version 1 -> 2)
        resp_reload = self.client.get(self.URL_OBSERVACIONES, self._params())
        self.assertEqual(resp_reload.status_code, 200)
        obs_map_reload = {o['alumno_id']: o for o in resp_reload.data['observaciones']}
        self.assertEqual(obs_map_reload[self.alumno_1.id]['version'], 1)

        resp_b_ok = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(),
                'marcar_listo': False,
                'observaciones': [
                    {
                        'alumno_id': self.alumno_1.id,
                        'texto': 'Excelente desempeño en clase y gran participación.',
                        'estado': 'borrador',
                        'version': 1,
                    },
                    {
                        'alumno_id': self.alumno_2.id,
                        'texto': 'Muy dedicada y constante.',
                        'estado': 'borrador',
                        'version': 0,
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp_b_ok.status_code, 200, resp_b_ok.content)
        obs_map_b = {o['alumno_id']: o for o in resp_b_ok.data['observaciones']}
        self.assertEqual(obs_map_b[self.alumno_1.id]['version'], 2)
        self.assertEqual(obs_map_b[self.alumno_2.id]['version'], 1)
        self.assertEqual(obs_map_b[self.alumno_1.id]['actualizado_por_nombre'], 'Luis Soto')

        # Re-enviar exactamente lo mismo NO incrementa la versión
        resp_noop = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(),
                'marcar_listo': False,
                'observaciones': [
                    {
                        'alumno_id': self.alumno_1.id,
                        'texto': 'Excelente desempeño en clase y gran participación.',
                        'estado': 'borrador',
                        'version': 2,
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(resp_noop.status_code, 200)
        obs_map_noop = {o['alumno_id']: o for o in resp_noop.data['observaciones']}
        self.assertEqual(obs_map_noop[self.alumno_1.id]['version'], 2)

    def test_marcar_listo_falla_con_400_si_vacia_y_actualiza_checklist_con_texto(self):
        self.client.force_authenticate(user=self.doc_guia_a.user)

        # Vacío con marcar_listo=True -> 400
        resp_bad = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(),
                'marcar_listo': True,
                'observaciones': [
                    {'alumno_id': self.alumno_1.id, 'texto': 'Buen rendimiento.', 'version': 0},
                    {'alumno_id': self.alumno_2.id, 'texto': '   ', 'version': 0},
                ],
            },
            format='json',
        )
        self.assertEqual(resp_bad.status_code, 400)
        self.assertEqual(ObservacionBoletin.objects.count(), 0)

        # Con texto válido y marcar_listo=True -> 200
        resp_ok = self.client.put(
            self.URL_OBSERVACIONES,
            {
                **self._params(),
                'marcar_listo': True,
                'observaciones': [
                    {'alumno_id': self.alumno_1.id, 'texto': 'Buen rendimiento.', 'version': 0},
                    {'alumno_id': self.alumno_2.id, 'texto': 'Muy responsable.', 'version': 0},
                ],
            },
            format='json',
        )
        self.assertEqual(resp_ok.status_code, 200, resp_ok.content)
        self.assertEqual(resp_ok.data['resumen']['listas'], 2)
        self.assertEqual(resp_ok.data['resumen']['faltantes'], 0)
        self.assertEqual(resp_ok.data['resumen']['porcentaje_listo'], 100.0)

        # Checklist refleja observaciones completas
        self.client.force_authenticate(user=self.director_a)
        resp_chk = self.client.get(self.URL_CHECKLIST, self._params())
        self.assertEqual(resp_chk.status_code, 200, resp_chk.content)
        self.assertEqual(resp_chk.data['observaciones']['listas'], 2)
        self.assertEqual(resp_chk.data['observaciones']['faltantes_count'], 0)
        # Todavía faltan notas, por lo tanto listo_para_boletin es False
        self.assertFalse(resp_chk.data['listo_para_boletin'])


class ExcepcionesNEAndChecklistTests(BoletinesFase2BaseTestCase):
    def _params(self):
        return {
            'periodo_id': self.periodo_a.id,
            'grado_id': self.grado_a1.id,
            'lapso_id': self.lapso_1.id,
        }

    def test_permisos_excepciones_ne_solo_gestion_boletines(self):
        payload = {
            **self._params(),
            'materia_id': self.mat_matematica.id,
            'alumno_id': self.alumno_1.id,
            'motivo': 'Reposo médico justificado durante el lapso.',
        }

        for usuario in (self.doc_guia_a.user, self.cajero_a):
            self.client.force_authenticate(user=usuario)
            with self.subTest(rol=usuario.perfil.rol):
                self.assertEqual(
                    self.client.get(self.URL_EXCEPCIONES, self._params()).status_code, 403
                )
                self.assertEqual(
                    self.client.post(self.URL_EXCEPCIONES, payload, format='json').status_code, 403
                )
                self.assertEqual(
                    self.client.get(self.URL_CHECKLIST, self._params()).status_code, 403
                )

        # Director crea excepción y docente/cajero no pueden revocarla
        self.client.force_authenticate(user=self.director_a)
        resp_create = self.client.post(self.URL_EXCEPCIONES, payload, format='json')
        self.assertEqual(resp_create.status_code, 201, resp_create.content)
        exc_id = resp_create.data['id']

        for usuario in (self.doc_guia_a.user, self.cajero_a):
            self.client.force_authenticate(user=usuario)
            self.assertEqual(
                self.client.delete(f'{self.URL_EXCEPCIONES}{exc_id}/').status_code, 403
            )

    def test_excepcion_ne_individual_y_seccion_desbloquean_unicamente_correspondientes_y_revocacion_restaura(self):
        # Cargamos notas completas solo para alumno_1 y alumno_2 en Historia;
        # Matemática queda sin notas para ambos (2 faltantes iniciales en notas).
        self._cargar_nota_legacy_completa(self.alumno_1, self.mat_historia, self.lapso_1, Decimal('17'))
        self._cargar_nota_legacy_completa(self.alumno_2, self.mat_historia, self.lapso_1, Decimal('15'))

        # Observaciones listas para ambos
        ObservacionBoletin.objects.create(
            sede=self.sede_a, periodo=self.periodo_a, grado=self.grado_a1,
            lapso=self.lapso_1, alumno=self.alumno_1, texto='Excelente.', estado='listo', version=1,
        )
        ObservacionBoletin.objects.create(
            sede=self.sede_a, periodo=self.periodo_a, grado=self.grado_a1,
            lapso=self.lapso_1, alumno=self.alumno_2, texto='Muy bien.', estado='listo', version=1,
        )

        self.client.force_authenticate(user=self.coordinador_a)

        # Estado inicial: 2 faltantes (alumno_1 y alumno_2 en Matemática)
        chk0 = self.client.get(self.URL_CHECKLIST, self._params()).data
        self.assertEqual(chk0['notas']['total_esperadas'], 4)
        self.assertEqual(chk0['notas']['completas'], 2)
        self.assertEqual(chk0['notas']['con_excepcion_ne'], 0)
        self.assertEqual(chk0['notas']['faltantes_count'], 2)
        self.assertFalse(chk0['listo_para_boletin'])

        # Validación motivo corto -> 400
        resp_motivo = self.client.post(
            self.URL_EXCEPCIONES,
            {
                **self._params(),
                'materia_id': self.mat_matematica.id,
                'alumno_id': self.alumno_1.id,
                'motivo': 'abc',
            },
            format='json',
        )
        self.assertEqual(resp_motivo.status_code, 400)

        # Crear excepción N/E INDIVIDUAL para alumno_1 en Matemática
        resp_ind = self.client.post(
            self.URL_EXCEPCIONES,
            {
                **self._params(),
                'materia_id': self.mat_matematica.id,
                'alumno_id': self.alumno_1.id,
                'motivo': 'Traslado tardío sin evaluaciones en este lapso.',
            },
            format='json',
        )
        self.assertEqual(resp_ind.status_code, 201, resp_ind.content)
        self.assertEqual(resp_ind.data['alcance'], 'alumno')
        exc_ind_id = resp_ind.data['id']

        # Duplicada activa -> 409
        resp_dup = self.client.post(
            self.URL_EXCEPCIONES,
            {
                **self._params(),
                'materia_id': self.mat_matematica.id,
                'alumno_id': self.alumno_1.id,
                'motivo': 'Intento duplicado.',
            },
            format='json',
        )
        self.assertEqual(resp_dup.status_code, 409)

        # Checklist: solo desbloqueó a alumno_1; alumno_2 sigue faltando
        chk1 = self.client.get(self.URL_CHECKLIST, self._params()).data
        self.assertEqual(chk1['notas']['con_excepcion_ne'], 1)
        self.assertEqual(chk1['notas']['faltantes_count'], 1)
        self.assertEqual(chk1['notas']['faltantes'][0]['alumno_id'], self.alumno_2.id)
        self.assertEqual(chk1['notas']['faltantes'][0]['materia_id'], self.mat_matematica.id)
        self.assertFalse(chk1['listo_para_boletin'])

        # Revocar excepción individual -> vuelve a aparecer el faltante de alumno_1
        resp_rev = self.client.delete(
            f'{self.URL_EXCEPCIONES}{exc_ind_id}/',
            {'motivo_revocacion': 'El docente cargó las evaluaciones pendientes.'},
            format='json',
        )
        self.assertEqual(resp_rev.status_code, 200, resp_rev.content)
        self.assertFalse(resp_rev.data['activa'])
        self.assertEqual(
            resp_rev.data['motivo_revocacion'],
            'El docente cargó las evaluaciones pendientes.',
        )
        self.assertIsNotNone(resp_rev.data['revocado_en'])

        chk2 = self.client.get(self.URL_CHECKLIST, self._params()).data
        self.assertEqual(chk2['notas']['con_excepcion_ne'], 0)
        self.assertEqual(chk2['notas']['faltantes_count'], 2)

        # Crear excepción N/E DE SECCIÓN (alumno_id=None) para Matemática -> desbloquea ambos
        resp_sec = self.client.post(
            self.URL_EXCEPCIONES,
            {
                **self._params(),
                'materia_id': self.mat_matematica.id,
                'alumno_id': None,
                'motivo': 'Docente de reposo médico todo el lapso.',
            },
            format='json',
        )
        self.assertEqual(resp_sec.status_code, 201, resp_sec.content)
        self.assertEqual(resp_sec.data['alcance'], 'seccion')

        chk3 = self.client.get(self.URL_CHECKLIST, self._params()).data
        self.assertEqual(chk3['notas']['completas'], 2)
        self.assertEqual(chk3['notas']['con_excepcion_ne'], 2)
        self.assertEqual(chk3['notas']['faltantes_count'], 0)
        self.assertTrue(chk3['listo_para_boletin'])

        # GET solo_activas=true vs false
        resp_activas = self.client.get(
            self.URL_EXCEPCIONES, {**self._params(), 'solo_activas': 'true'}
        )
        self.assertEqual(len(resp_activas.data['excepciones']), 1)

        resp_todas = self.client.get(
            self.URL_EXCEPCIONES, {**self._params(), 'solo_activas': 'false'}
        )
        self.assertEqual(len(resp_todas.data['excepciones']), 2)

    def test_materia_oculta_en_orden_boletin_no_bloquea_checklist(self):
        self._cargar_nota_legacy_completa(self.alumno_1, self.mat_historia, self.lapso_1, Decimal('18'))
        self._cargar_nota_legacy_completa(self.alumno_2, self.mat_historia, self.lapso_1, Decimal('16'))
        OrdenMateriaBoletin.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            materia=self.mat_matematica,
            orden=2,
            visible=False,
        )
        chk = evaluar_completitud_seccion(self.periodo_a, self.grado_a1, self.lapso_1)
        self.assertEqual(chk['total_materias_visibles'], 1)
        self.assertEqual(chk['notas']['total_esperadas'], 2)
        self.assertEqual(chk['notas']['faltantes_count'], 0)

    def test_calcular_promedio_con_ne_nunca_transforma_ne_en_cero(self):
        resultados = [
            {
                'tipo': 'numerica',
                'definitiva': Decimal('18.00'),
                'valor_provisional': Decimal('18.00'),
                'cuenta_para_promedio': True,
                'es_no_evaluado': False,
            },
            {
                'tipo': 'numerica',
                'definitiva': Decimal('15.00'),
                'valor_provisional': Decimal('15.00'),
                'cuenta_para_promedio': True,
                'es_no_evaluado': False,
            },
            # Materia N/E (incluso si tuviera un valor residual, debe excluirse)
            {
                'tipo': 'numerica',
                'definitiva': None,
                'valor_provisional': Decimal('0.00'),
                'cuenta_para_promedio': True,
                'es_no_evaluado': True,
            },
            # Materia que no cuenta para promedio
            {
                'tipo': 'numerica',
                'definitiva': Decimal('20.00'),
                'cuenta_para_promedio': False,
                'es_no_evaluado': False,
            },
            # Materia literal
            {
                'tipo': 'literal',
                'definitiva_literal': 'A',
                'cuenta_para_promedio': True,
                'es_no_evaluado': False,
            },
        ]
        # (18 + 15) / 2 = 16.50 — NO (18 + 15 + 0) / 3 = 11.00
        self.assertEqual(calcular_promedio_con_ne(resultados), Decimal('16.50'))

        # Si todas son N/E -> None (nunca 0.00)
        solo_ne = [
            {'tipo': 'numerica', 'definitiva': None, 'cuenta_para_promedio': True, 'es_no_evaluado': True},
        ]
        self.assertIsNone(calcular_promedio_con_ne(solo_ne))

        # Una nota real de 0.00 (NO N/E) sí entra en el promedio
        con_cero_real = [
            {'tipo': 'numerica', 'definitiva': Decimal('10.00'), 'cuenta_para_promedio': True, 'es_no_evaluado': False},
            {'tipo': 'numerica', 'definitiva': Decimal('0.00'), 'cuenta_para_promedio': True, 'es_no_evaluado': False},
        ]
        self.assertEqual(calcular_promedio_con_ne(con_cero_real), Decimal('5.00'))

    def test_tiene_excepcion_ne_individual_y_seccion(self):
        exc_ind = ExcepcionNoEvaluado(materia_id=10, alumno_id=100, activa=True)
        exc_sec = ExcepcionNoEvaluado(materia_id=20, alumno_id=None, activa=True)
        exc_rev = ExcepcionNoEvaluado(materia_id=30, alumno_id=None, activa=False)
        lista = [exc_ind, exc_sec, exc_rev]

        self.assertTrue(tiene_excepcion_ne(lista, 10, 100))
        self.assertFalse(tiene_excepcion_ne(lista, 10, 200))
        self.assertTrue(tiene_excepcion_ne(lista, 20, 100))
        self.assertTrue(tiene_excepcion_ne(lista, 20, 999))
        self.assertFalse(tiene_excepcion_ne(lista, 30, 100))


class MisSeccionesGuiaTests(BoletinesFase2BaseTestCase):
    def test_mis_secciones_guia_devuelve_unicamente_secciones_activas_del_docente(self):
        # Asignación inactiva en grado_a2 para doc_guia_a no debe aparecer
        ProfesorGuiaSeccion.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a2,
            docente=self.doc_guia_a,
            es_principal=False,
            activo=False,
        )

        self.client.force_authenticate(user=self.doc_guia_a.user)
        resp = self.client.get(self.URL_MIS_SECCIONES)
        self.assertEqual(resp.status_code, 200, resp.content)
        secciones = resp.data['secciones']
        self.assertEqual(len(secciones), 1)
        sec = secciones[0]
        self.assertEqual(sec['periodo_id'], self.periodo_a.id)
        self.assertEqual(sec['periodo_nombre'], '2026-2027')
        self.assertEqual(sec['grado_id'], self.grado_a1.id)
        self.assertEqual(sec['grado_nombre'], '1er Año A')
        self.assertTrue(sec['es_principal'])
        self.assertEqual(len(sec['lapsos']), 2)
        self.assertEqual(sec['lapsos'][0]['id'], self.lapso_1.id)
        self.assertTrue(sec['lapsos'][0]['activo'])

        # Otro docente ve únicamente su sección (grado_a2)
        self.client.force_authenticate(user=self.doc_otro.user)
        resp_otro = self.client.get(self.URL_MIS_SECCIONES)
        self.assertEqual(resp_otro.status_code, 200)
        self.assertEqual(len(resp_otro.data['secciones']), 1)
        self.assertEqual(resp_otro.data['secciones'][0]['grado_id'], self.grado_a2.id)

        # Director sin ser guía recibe lista vacía
        self.client.force_authenticate(user=self.director_a)
        resp_dir = self.client.get(self.URL_MIS_SECCIONES)
        self.assertEqual(resp_dir.status_code, 200)
        self.assertEqual(resp_dir.data['secciones'], [])
