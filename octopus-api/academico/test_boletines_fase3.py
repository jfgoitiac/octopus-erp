"""Pruebas de Fase 3 — Lotes de Boletines, Exclusión Auditada y Datos Canónicos PDF.

Cubre:
- Redondeo HALF_UP en bordes: 18.49 -> 18, 18.50 -> 19, 19.99 -> 20.
- Promedio con materias ``cuenta_para_promedio=False`` y excepciones ``N/E``
  (jamás cero, jamás entra al promedio).
- Posición competitiva con empates (``1, 1, 3``) y estudiante sin promedio
  numérico (``posicion=None``).
- Materias literales (``A``, ``B``, ``C``) conservan su letra y no entran al promedio.
- Lapsos futuros con celda vacía ``""`` en 1er y 2do lapso.
- Creación de lote preseleccionando todos los activos; exclusión exige motivo (>=5 chars),
  registra autor y fecha, desbloquea faltantes en checklist, no toca ``Alumno.activo``
  ni ``Inscripcion``, y rechaza ``409`` si el lote está aprobado o publicado.
- Transición automática ``incompleto`` -> ``listo`` al completar notas y observaciones.
- Permisos ``CanGestionBoletines`` (director/secretaria/coordinador OK; docente/cajero 403)
  y aislamiento multi-sede.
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

from .boletines_services import (
    calcular_posiciones_competitivas,
    redondear_entero_half_up,
)
from .models import (
    Asistencia,
    BloqueEvaluacion,
    ConfiguracionBoletin,
    ConfiguracionCalificacion,
    ExcepcionNoEvaluado,
    GradoSeccion,
    ItemEvaluacion,
    Lapso,
    LoteBoletin,
    LoteBoletinEstudiante,
    Materia,
    Nota,
    NotaItemEvaluacion,
    ObservacionBoletin,
    OrdenMateriaBoletin,
    PeriodoEscolar,
    PlanEvaluacion,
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


class BoletinesFase3UnitServicesTests(TestCase):
    def test_redondear_entero_half_up_bordes(self):
        self.assertEqual(redondear_entero_half_up(Decimal('18.49')), 18)
        self.assertEqual(redondear_entero_half_up(Decimal('18.50')), 19)
        self.assertEqual(redondear_entero_half_up(Decimal('19.99')), 20)
        self.assertEqual(redondear_entero_half_up(Decimal('9.50')), 10)
        self.assertEqual(redondear_entero_half_up(Decimal('9.49')), 9)

    def test_calcular_posiciones_competitivas_empates_y_none(self):
        promedios = {
            10: Decimal('19.00'),
            20: Decimal('19.00'),
            30: Decimal('17.50'),
            40: None,
            50: Decimal('17.50'),
            60: Decimal('15.00'),
        }
        posiciones = calcular_posiciones_competitivas(promedios)
        self.assertEqual(posiciones[10], 1)
        self.assertEqual(posiciones[20], 1)
        self.assertEqual(posiciones[30], 3)
        self.assertEqual(posiciones[50], 3)
        self.assertEqual(posiciones[60], 5)
        self.assertIsNone(posiciones[40])


class BoletinesFase3BaseTestCase(TestCase):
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
        self.lapso_3 = Lapso.objects.create(
            nombre='3er Lapso',
            periodo_escolar='2026-2027',
            periodo=self.periodo_a,
            fecha_inicio=date(2027, 4, 10),
            fecha_fin=date(2027, 7, 15),
            activo=False,
        )
        self.lapso_b1 = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2026-2027',
            periodo=self.periodo_b,
            fecha_inicio=date(2026, 9, 15),
            fecha_fin=date(2026, 12, 15),
            activo=True,
        )

        self.director_a = _crear_usuario('director_a', 'director', 'Carlos', 'Mendoza')
        self._conceder(self.director_a, self.sede_a, 'director')

        self.secretaria_a = _crear_usuario('secretaria_a', 'secretaria', 'Elena', 'Rojas')
        self._conceder(self.secretaria_a, self.sede_a, 'secretaria')

        self.coordinador_a = _crear_usuario('coord_a', 'coordinador', 'Luis', 'Vega')
        self._conceder(self.coordinador_a, self.sede_a, 'secretaria')

        self.docente_a = _crear_usuario('docente_a', 'docente', 'Ana', 'Ruiz')
        self._conceder(self.docente_a, self.sede_a, 'secretaria')

        self.cajero_a = _crear_usuario('cajero_a', 'cajero', 'Pedro', 'Caja')
        self._conceder(self.cajero_a, self.sede_a, 'cajero')

        self.director_b = _crear_usuario('director_b', 'director', 'Marta', 'Brito')
        self._conceder(self.director_b, self.sede_b, 'director')

        self.rep = Representante.objects.create(
            cedula='V-12000111',
            nombre='Carmen',
            apellido='Suárez',
            telefono='04141112233',
            correo='carmen@example.com',
            direccion='Av. Principal',
        )
        self.alumno_1 = self._crear_alumno(
            'Alicia', 'Alvarado', 'CE-001', self.sede_a, self.periodo_a, self.grado_a1
        )
        self.alumno_2 = self._crear_alumno(
            'Bruno', 'Brito', 'CE-002', self.sede_a, self.periodo_a, self.grado_a1
        )
        self.alumno_3 = self._crear_alumno(
            'Camila', 'Castro', 'CE-003', self.sede_a, self.periodo_a, self.grado_a1
        )
        self.alumno_inactivo = Alumno.objects.create(
            nombre='Diego',
            apellido='Díaz',
            fecha_nacimiento=date(2012, 5, 10),
            grado_seccion=self.grado_a1.nombre,
            cedula_escolar='CE-004',
            representante=self.rep,
            sede=self.sede_a,
            activo=False,
        )

        self.mat_matematica = Materia.objects.create(
            nombre='Matemática',
            codigo='MAT-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
        )
        self.mat_castellano = Materia.objects.create(
            nombre='Castellano',
            codigo='CAS-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=True,
        )
        self.mat_deporte = Materia.objects.create(
            nombre='Educación Física',
            codigo='EDF-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            tipo_evaluacion='numerica',
            cuenta_para_promedio=False,
        )
        self.mat_orientacion = Materia.objects.create(
            nombre='Orientación y Convivencia',
            codigo='ORI-1A',
            grado_seccion=self.grado_a1.nombre,
            grado=self.grado_a1,
            periodo=self.periodo_a,
            sede=self.sede_a,
            tipo_evaluacion='literal',
            cuenta_para_promedio=False,
        )

        # Configurar orden de materias en boletín
        OrdenMateriaBoletin.objects.create(
            sede=self.sede_a, periodo=self.periodo_a, grado=self.grado_a1,
            materia=self.mat_matematica, orden=1, visible=True,
        )
        OrdenMateriaBoletin.objects.create(
            sede=self.sede_a, periodo=self.periodo_a, grado=self.grado_a1,
            materia=self.mat_castellano, orden=2, visible=True,
        )
        OrdenMateriaBoletin.objects.create(
            sede=self.sede_a, periodo=self.periodo_a, grado=self.grado_a1,
            materia=self.mat_deporte, orden=3, visible=True,
        )
        OrdenMateriaBoletin.objects.create(
            sede=self.sede_a, periodo=self.periodo_a, grado=self.grado_a1,
            materia=self.mat_orientacion, orden=4, visible=True,
        )

    def _conceder(self, user, sede, rol):
        PermisoSede.objects.create(user=user, sede=sede, rol=rol, activo=True)

    def _crear_alumno(self, nombre, apellido, cedula_escolar, sede, periodo, grado):
        alumno = Alumno.objects.create(
            nombre=nombre,
            apellido=apellido,
            fecha_nacimiento=date(2012, 3, 15),
            grado_seccion=grado.nombre,
            cedula_escolar=cedula_escolar,
            representante=self.rep,
            sede=sede,
            activo=True,
        )
        Inscripcion.objects.create(
            alumno=alumno,
            periodo=periodo,
            grado=grado,
            periodo_escolar=periodo.nombre,
            grado_seccion=grado.nombre,
            sede=sede,
            tipo_ingreso='regular',
            usuario_registro=self.director_a,
        )
        return alumno

    def _client(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def _cargar_nota_legacy(self, alumno, materia, lapso, valor):
        ConfiguracionCalificacion.objects.update_or_create(
            materia=materia,
            lapso=lapso,
            defaults={'motor': 'legacy', 'evaluaciones_esperadas': 1},
        )
        Nota.objects.update_or_create(
            alumno=alumno,
            materia=materia,
            lapso=lapso,
            defaults={'evaluacion_1': Decimal(str(valor))},
        )

    def _cargar_nota_literal(self, alumno, materia, lapso, letra):
        ConfiguracionCalificacion.objects.update_or_create(
            materia=materia,
            lapso=lapso,
            defaults={'motor': 'plan'},
        )
        plan, _ = PlanEvaluacion.objects.get_or_create(
            materia=materia,
            lapso=lapso,
        )
        bloque, _ = BloqueEvaluacion.objects.get_or_create(
            plan=plan,
            nombre='Único',
            defaults={'orden': 1, 'modo': 'promedio'},
        )
        item, _ = ItemEvaluacion.objects.get_or_create(
            bloque=bloque,
            nombre='Evaluación 1',
            defaults={'orden': 1},
        )
        NotaItemEvaluacion.objects.update_or_create(
            item=item,
            alumno=alumno,
            defaults={'valor_letra': letra, 'valor_numerico': None},
        )

    def _cargar_observacion_lista(self, alumno, lapso, texto='Excelente desempeño.'):
        ObservacionBoletin.objects.update_or_create(
            periodo=self.periodo_a,
            grado=self.grado_a1,
            lapso=lapso,
            alumno=alumno,
            defaults={'sede': self.sede_a, 'texto': texto, 'estado': 'listo', 'version': 1},
        )


class LotesGestionYExclusionTests(BoletinesFase3BaseTestCase):
    def test_crear_lote_preselecciona_activos_y_transiciona_incompleto_a_listo(self):
        client = self._client(self.secretaria_a)

        # Sin notas ni observaciones -> lote nace incompleto
        res = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()
        lote_id = data['id']
        self.assertEqual(data['estado'], 'incompleto')
        self.assertEqual(data['total_incluidos'], 3)
        self.assertEqual(data['total_excluidos'], 0)
        # Alumno inactivo no se incluye
        ids_en_lote = {e['alumno_id'] for e in data['estudiantes']}
        self.assertEqual(
            ids_en_lote,
            {self.alumno_1.id, self.alumno_2.id, self.alumno_3.id},
        )
        self.assertNotIn(self.alumno_inactivo.id, ids_en_lote)
        self.assertFalse(data['checklist']['listo_para_boletin'])

        # Duplicado retorna 409
        res_dup = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res_dup.status_code, 409)
        self.assertEqual(res_dup.json()['codigo'], 'DUPLICATE_LOTE')

        # Completar notas y observaciones de todos los incluidos
        for alu in (self.alumno_1, self.alumno_2, self.alumno_3):
            self._cargar_nota_legacy(alu, self.mat_matematica, self.lapso_1, '18.50')
            self._cargar_nota_legacy(alu, self.mat_castellano, self.lapso_1, '17.00')
            self._cargar_nota_legacy(alu, self.mat_deporte, self.lapso_1, '19.00')
            self._cargar_nota_literal(alu, self.mat_orientacion, self.lapso_1, 'A')
            self._cargar_observacion_lista(alu, self.lapso_1, 'Muy bien.')

        # Al consultar detalle, recalcula y pasa a estado='listo'
        res_det = client.get(f'{self.URL_LOTES}{lote_id}/')
        self.assertEqual(res_det.status_code, 200)
        det = res_det.json()
        self.assertEqual(det['estado'], 'listo')
        self.assertTrue(det['checklist']['listo_para_boletin'])
        self.assertEqual(LoteBoletin.objects.get(pk=lote_id).estado, 'listo')

    def test_excluir_estudiante_exige_motivo_desbloquea_checklist_y_no_toca_alumno(self):
        # Completar notas/observaciones solo para alumno_1 y alumno_2; alumno_3 queda incompleto
        for alu in (self.alumno_1, self.alumno_2):
            self._cargar_nota_legacy(alu, self.mat_matematica, self.lapso_1, '18.00')
            self._cargar_nota_legacy(alu, self.mat_castellano, self.lapso_1, '16.00')
            self._cargar_nota_legacy(alu, self.mat_deporte, self.lapso_1, '20.00')
            self._cargar_nota_literal(alu, self.mat_orientacion, self.lapso_1, 'A')
            self._cargar_observacion_lista(alu, self.lapso_1, 'Buen rendimiento.')

        client = self._client(self.director_a)
        res = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        lote_id = res.json()['id']
        self.assertEqual(res.json()['estado'], 'incompleto')

        # Excluir sin motivo -> 400
        res_sin_motivo = client.patch(
            f'{self.URL_LOTES}{lote_id}/estudiantes/',
            {
                'estudiantes': [
                    {'alumno_id': self.alumno_3.id, 'incluido': False, 'motivo_exclusion': ''}
                ]
            },
            format='json',
        )
        self.assertEqual(res_sin_motivo.status_code, 400)
        self.assertIn('motivo_exclusion', res_sin_motivo.json()['campos'])

        # Excluir con motivo corto (<5 chars) -> 400
        res_corto = client.patch(
            f'{self.URL_LOTES}{lote_id}/estudiantes/',
            {
                'estudiantes': [
                    {'alumno_id': self.alumno_3.id, 'incluido': False, 'motivo_exclusion': 'abc'}
                ]
            },
            format='json',
        )
        self.assertEqual(res_corto.status_code, 400)

        inscripciones_antes = Inscripcion.objects.filter(alumno=self.alumno_3).count()

        # Excluir con motivo válido -> 200, registra auditoría, desbloquea checklist -> listo
        res_ok = client.patch(
            f'{self.URL_LOTES}{lote_id}/estudiantes/',
            {
                'estudiantes': [
                    {
                        'alumno_id': self.alumno_3.id,
                        'incluido': False,
                        'motivo_exclusion': 'Retiro temporal pendiente de recaudos.',
                    }
                ]
            },
            format='json',
        )
        self.assertEqual(res_ok.status_code, 200)
        body = res_ok.json()
        self.assertEqual(body['estado'], 'listo')
        self.assertEqual(body['total_incluidos'], 2)
        self.assertEqual(body['total_excluidos'], 1)
        self.assertTrue(body['checklist']['listo_para_boletin'])
        self.assertEqual(body['checklist']['total_estudiantes'], 2)

        est_3 = LoteBoletinEstudiante.objects.get(lote_id=lote_id, alumno=self.alumno_3)
        self.assertFalse(est_3.incluido)
        self.assertEqual(est_3.motivo_exclusion, 'Retiro temporal pendiente de recaudos.')
        self.assertEqual(est_3.excluido_por_id, self.director_a.id)
        self.assertIsNotNone(est_3.excluido_en)

        # Jamás modifica Alumno.activo ni Inscripcion
        self.alumno_3.refresh_from_db()
        self.assertTrue(self.alumno_3.activo)
        self.assertEqual(
            Inscripcion.objects.filter(alumno=self.alumno_3).count(),
            inscripciones_antes,
        )

    def test_rechaza_409_al_editar_estudiantes_en_lote_aprobado_o_publicado(self):
        client = self._client(self.director_a)
        res = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        lote = LoteBoletin.objects.get(pk=res.json()['id'])

        for estado_bloqueado in ('aprobado', 'publicado'):
            lote.estado = estado_bloqueado
            lote.save(update_fields=['estado'])
            res_patch = client.patch(
                f'{self.URL_LOTES}{lote.id}/estudiantes/',
                {
                    'estudiantes': [
                        {
                            'alumno_id': self.alumno_1.id,
                            'incluido': False,
                            'motivo_exclusion': 'Motivo de prueba suficiente.',
                        }
                    ]
                },
                format='json',
            )
            self.assertEqual(res_patch.status_code, 409)
            self.assertEqual(res_patch.json()['codigo'], 'ESTADO_INVALIDO')

    def test_sincronizacion_automatica_matricula_en_lote_editable(self):
        """Al inscribir un nuevo alumno o retirar uno existente en un lote editable,
        el lote sincroniza automáticamente la matrícula y el checklist."""
        for alu in (self.alumno_1, self.alumno_2, self.alumno_3):
            self._cargar_nota_legacy(alu, self.mat_matematica, self.lapso_1, '18.00')
            self._cargar_nota_legacy(alu, self.mat_castellano, self.lapso_1, '17.00')
            self._cargar_nota_legacy(alu, self.mat_deporte, self.lapso_1, '19.00')
            self._cargar_nota_literal(alu, self.mat_orientacion, self.lapso_1, 'A')
            self._cargar_observacion_lista(alu, self.lapso_1, 'Muy bien.')

        client = self._client(self.director_a)
        res = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        lote_id = res.json()['id']
        self.assertEqual(res.json()['estado'], 'listo')
        self.assertEqual(res.json()['total_incluidos'], 3)

        # 1. Inscribir un nuevo estudiante en la sección tras crear el lote
        alumno_nuevo = self._crear_alumno(
            'Esteban', 'Escalona', 'CE-009', self.sede_a, self.periodo_a, self.grado_a1
        )
        # 2. Retirar (activo=False) a alumno_3
        self.alumno_3.activo = False
        self.alumno_3.save(update_fields=['activo'])

        # Al consultar detalle del lote editable, se sincroniza automáticamente
        res_det = client.get(f'{self.URL_LOTES}{lote_id}/')
        self.assertEqual(res_det.status_code, 200)
        det = res_det.json()

        # alumno_nuevo fue incorporado con incluido=True y sin notas -> lote vuelve a incompleto
        self.assertEqual(det['estado'], 'incompleto')
        self.assertFalse(det['checklist']['listo_para_boletin'])
        self.assertEqual(det['total_incluidos'], 3)  # alumno_1, alumno_2, alumno_nuevo
        self.assertEqual(det['total_excluidos'], 1)  # alumno_3 retirado

        est_por_id = {e['alumno_id']: e for e in det['estudiantes']}
        self.assertIn(alumno_nuevo.id, est_por_id)
        self.assertTrue(est_por_id[alumno_nuevo.id]['incluido'])

        self.assertFalse(est_por_id[self.alumno_3.id]['incluido'])
        self.assertEqual(
            est_por_id[self.alumno_3.id]['motivo_exclusion'],
            'Estudiante retirado del plantel.',
        )
        self.assertIsNotNone(est_por_id[self.alumno_3.id]['excluido_en'])

        # Completar notas y observación del alumno nuevo -> lote vuelve a listo
        self._cargar_nota_legacy(alumno_nuevo, self.mat_matematica, self.lapso_1, '16.00')
        self._cargar_nota_legacy(alumno_nuevo, self.mat_castellano, self.lapso_1, '15.00')
        self._cargar_nota_legacy(alumno_nuevo, self.mat_deporte, self.lapso_1, '18.00')
        self._cargar_nota_literal(alumno_nuevo, self.mat_orientacion, self.lapso_1, 'A')
        self._cargar_observacion_lista(alumno_nuevo, self.lapso_1, 'Excelente ingreso.')

        res_listo = client.get(f'{self.URL_LOTES}{lote_id}/')
        self.assertEqual(res_listo.status_code, 200)
        self.assertEqual(res_listo.json()['estado'], 'listo')
        self.assertTrue(res_listo.json()['checklist']['listo_para_boletin'])

    def test_cero_materias_visibles_impide_listo_para_boletin(self):
        """Si todas las materias del grado se ocultan, listo_para_boletin debe ser False."""
        for alu in (self.alumno_1, self.alumno_2, self.alumno_3):
            self._cargar_observacion_lista(alu, self.lapso_1, 'Observación lista.')

        OrdenMateriaBoletin.objects.filter(
            periodo=self.periodo_a, grado=self.grado_a1
        ).update(visible=False)

        client = self._client(self.director_a)
        res = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body['checklist']['total_materias_visibles'], 0)
        self.assertFalse(body['checklist']['listo_para_boletin'])
        self.assertEqual(body['estado'], 'incompleto')


class DatosPdfCalculosYReglasTests(BoletinesFase3BaseTestCase):
    def test_datos_pdf_redondeo_ne_literales_empates_lapsos_futuros_y_asistencia(self):
        ConfiguracionBoletin.objects.create(
            sede=self.sede_a,
            nivel='media_general',
            titulo_encabezado='BOLETÍN OFICIAL MEDIA GENERAL',
            firmante_cargo='Director',
            firmante_nombres='Carlos',
            firmante_apellidos='Mendoza',
            firmante_cedula='V-10.111.222',
            mostrar_retardos=True,
        )

        # Alumno 1:
        # Matemática (cuenta=True): 18.49 -> 18
        # Castellano (cuenta=True): 18.50 -> 19
        # Ed. Física (cuenta=False): 19.99 -> 20 (NO entra al promedio)
        # Orientación (literal): 'B' (NO entra al promedio)
        # Promedio esperado: (18 + 19) / 2 = 18.50
        self._cargar_nota_legacy(self.alumno_1, self.mat_matematica, self.lapso_1, '18.49')
        self._cargar_nota_legacy(self.alumno_1, self.mat_castellano, self.lapso_1, '18.50')
        self._cargar_nota_legacy(self.alumno_1, self.mat_deporte, self.lapso_1, '19.99')
        self._cargar_nota_literal(self.alumno_1, self.mat_orientacion, self.lapso_1, 'B')
        self._cargar_observacion_lista(self.alumno_1, self.lapso_1, 'Sobresaliente en ciencias.')

        # Alumno 2 (empata con Alumno 1 en 18.50, pero con N/E en Castellano? No, hagamos 19 y 18 -> 18.50, y N/E en Ed. Física):
        self._cargar_nota_legacy(self.alumno_2, self.mat_matematica, self.lapso_1, '19.00')
        self._cargar_nota_legacy(self.alumno_2, self.mat_castellano, self.lapso_1, '18.00')
        ExcepcionNoEvaluado.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            lapso=self.lapso_1,
            materia=self.mat_deporte,
            alumno=self.alumno_2,
            motivo='Reposo médico deportivo certificado.',
            autorizado_por=self.director_a,
            activa=True,
        )
        self._cargar_nota_literal(self.alumno_2, self.mat_orientacion, self.lapso_1, 'A')
        self._cargar_observacion_lista(self.alumno_2, self.lapso_1, 'Excelente participación.')

        # Alumno 3: todas sus materias con cuenta_para_promedio=True tienen N/E -> promedio None, posicion None
        for mat in (self.mat_matematica, self.mat_castellano):
            ExcepcionNoEvaluado.objects.create(
                sede=self.sede_a,
                periodo=self.periodo_a,
                grado=self.grado_a1,
                lapso=self.lapso_1,
                materia=mat,
                alumno=self.alumno_3,
                motivo='Ingreso tardío autorizado por dirección.',
                autorizado_por=self.director_a,
                activa=True,
            )
        self._cargar_nota_legacy(self.alumno_3, self.mat_deporte, self.lapso_1, '15.00')
        self._cargar_nota_literal(self.alumno_3, self.mat_orientacion, self.lapso_1, 'C')
        self._cargar_observacion_lista(self.alumno_3, self.lapso_1, 'En proceso de adaptación.')

        # Agregar un 4to estudiante para verificar ranking 1, 1, 3
        alumno_4 = self._crear_alumno(
            'Daniela', 'Domínguez', 'CE-005', self.sede_a, self.periodo_a, self.grado_a1
        )
        self._cargar_nota_legacy(alumno_4, self.mat_matematica, self.lapso_1, '15.00')
        self._cargar_nota_legacy(alumno_4, self.mat_castellano, self.lapso_1, '17.00')
        self._cargar_nota_legacy(alumno_4, self.mat_deporte, self.lapso_1, '18.00')
        self._cargar_nota_literal(alumno_4, self.mat_orientacion, self.lapso_1, 'A')
        self._cargar_observacion_lista(alumno_4, self.lapso_1, 'Buen progreso.')

        # Asistencia para Alumno 1 en 1er Lapso
        Asistencia.objects.create(
            alumno=self.alumno_1, fecha=date(2026, 10, 1), presente=True, estado='P'
        )
        Asistencia.objects.create(
            alumno=self.alumno_1, fecha=date(2026, 10, 2), presente=False, estado='A'
        )
        Asistencia.objects.create(
            alumno=self.alumno_1, fecha=date(2026, 10, 3), presente=False, justificada=True, estado='J'
        )
        Asistencia.objects.create(
            alumno=self.alumno_1, fecha=date(2026, 10, 4), presente=True, estado='R'
        )

        client = self._client(self.coordinador_a)
        res_create = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, 201)
        lote_id = res_create.json()['id']
        self.assertEqual(res_create.json()['estado'], 'listo')

        res_pdf = client.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/')
        self.assertEqual(res_pdf.status_code, 200)
        payload = res_pdf.json()

        # Colegio y configuración
        self.assertEqual(payload['colegio']['nombre_colegio'], 'U.E. Colegio Bolívar Sede A')
        self.assertEqual(payload['configuracion']['titulo_encabezado'], 'BOLETÍN OFICIAL MEDIA GENERAL')
        self.assertTrue(payload['configuracion']['indicadores']['mostrar_retardos'])

        # Lapsos: 1er lapso cursado, 2do y 3er lapso futuros
        self.assertEqual(payload['lote']['lapso_numero'], 1)
        self.assertFalse(payload['lapsos'][0]['futuro'])
        self.assertTrue(payload['lapsos'][1]['futuro'])
        self.assertTrue(payload['lapsos'][2]['futuro'])

        est_by_id = {e['alumno_id']: e for e in payload['estudiantes']}

        # Verificar Alumno 1
        e1 = est_by_id[self.alumno_1.id]
        mat_e1 = {m['materia_id']: m for m in e1['materias']}
        self.assertEqual(mat_e1[self.mat_matematica.id]['lapso_1'], '18')
        self.assertEqual(mat_e1[self.mat_matematica.id]['lapso_2'], '')
        self.assertEqual(mat_e1[self.mat_matematica.id]['lapso_3'], '')
        self.assertEqual(mat_e1[self.mat_matematica.id]['definitiva'], '18')
        self.assertEqual(mat_e1[self.mat_castellano.id]['definitiva'], '19')
        self.assertEqual(mat_e1[self.mat_deporte.id]['definitiva'], '20')
        self.assertEqual(mat_e1[self.mat_orientacion.id]['lapso_1'], 'B')
        self.assertEqual(mat_e1[self.mat_orientacion.id]['definitiva'], 'B')
        self.assertEqual(e1['promedio_estudiante'], '18.50')
        self.assertEqual(e1['posicion'], 1)
        self.assertEqual(e1['observacion'], 'Sobresaliente en ciencias.')
        self.assertEqual(
            e1['asistencia'],
            {'inasistencias': 2, 'retardos': 1, 'dias_presentes': 2, 'total_dias': 4},
        )

        # Verificar Alumno 2 (empate en 1er lugar y N/E en deporte)
        e2 = est_by_id[self.alumno_2.id]
        mat_e2 = {m['materia_id']: m for m in e2['materias']}
        self.assertEqual(mat_e2[self.mat_deporte.id]['lapso_1'], 'N/E')
        self.assertEqual(mat_e2[self.mat_deporte.id]['definitiva'], 'N/E')
        self.assertTrue(mat_e2[self.mat_deporte.id]['es_no_evaluado'])
        self.assertEqual(e2['promedio_estudiante'], '18.50')
        self.assertEqual(e2['posicion'], 1)

        # Verificar Alumno 3 (N/E en todas las materias del promedio -> None, nunca 0)
        e3 = est_by_id[self.alumno_3.id]
        mat_e3 = {m['materia_id']: m for m in e3['materias']}
        self.assertEqual(mat_e3[self.mat_matematica.id]['definitiva'], 'N/E')
        self.assertEqual(mat_e3[self.mat_orientacion.id]['definitiva'], 'C')
        self.assertIsNone(e3['promedio_estudiante'])
        self.assertIsNone(e3['posicion'])

        # Verificar Alumno 4 (posición 3 por empate 1, 1, 3)
        e4 = est_by_id[alumno_4.id]
        self.assertEqual(e4['promedio_estudiante'], '16.00')
        self.assertEqual(e4['posicion'], 3)

        # Promedio de sección: (18.50 + 18.50 + 16.00) / 3 = 17.6666... -> 17.67
        self.assertEqual(payload['resumen_seccion']['promedio_seccion'], '17.67')

    def test_datos_pdf_segundo_lapso_deja_tercer_lapso_vacio_y_promedia_lapsos_cursados(self):
        # Lapso 1: Matemática = 18, Lapso 2: Matemática = 19 -> definitiva (18+19)/2 = 18.5 -> 19
        # Lapso 1: Castellano = N/E, Lapso 2: Castellano = 16 -> definitiva = 16 (N/E excluido)
        self._cargar_nota_legacy(self.alumno_1, self.mat_matematica, self.lapso_1, '18.00')
        self._cargar_nota_legacy(self.alumno_1, self.mat_matematica, self.lapso_2, '19.00')
        ExcepcionNoEvaluado.objects.create(
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a1,
            lapso=self.lapso_1,
            materia=self.mat_castellano,
            alumno=self.alumno_1,
            motivo='Excepción 1er lapso por traslado.',
            autorizado_por=self.director_a,
            activa=True,
        )
        self._cargar_nota_legacy(self.alumno_1, self.mat_castellano, self.lapso_2, '16.00')
        self._cargar_nota_legacy(self.alumno_1, self.mat_deporte, self.lapso_2, '17.00')
        self._cargar_nota_literal(self.alumno_1, self.mat_orientacion, self.lapso_1, 'B')
        self._cargar_nota_literal(self.alumno_1, self.mat_orientacion, self.lapso_2, 'A')

        client = self._client(self.director_a)
        res = client.post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_2.id,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        lote_id = res.json()['id']

        res_pdf = client.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/')
        self.assertEqual(res_pdf.status_code, 200)
        payload = res_pdf.json()

        self.assertEqual(payload['lote']['lapso_numero'], 2)
        self.assertFalse(payload['lapsos'][0]['futuro'])
        self.assertFalse(payload['lapsos'][1]['futuro'])
        self.assertTrue(payload['lapsos'][2]['futuro'])

        e1 = next(e for e in payload['estudiantes'] if e['alumno_id'] == self.alumno_1.id)
        mat_e1 = {m['materia_id']: m for m in e1['materias']}
        self.assertEqual(mat_e1[self.mat_matematica.id]['lapso_1'], '18')
        self.assertEqual(mat_e1[self.mat_matematica.id]['lapso_2'], '19')
        self.assertEqual(mat_e1[self.mat_matematica.id]['lapso_3'], '')
        self.assertEqual(mat_e1[self.mat_matematica.id]['definitiva'], '19')

        self.assertEqual(mat_e1[self.mat_castellano.id]['lapso_1'], 'N/E')
        self.assertEqual(mat_e1[self.mat_castellano.id]['lapso_2'], '16')
        self.assertEqual(mat_e1[self.mat_castellano.id]['lapso_3'], '')
        self.assertEqual(mat_e1[self.mat_castellano.id]['definitiva'], '16')

        self.assertEqual(mat_e1[self.mat_orientacion.id]['lapso_1'], 'B')
        self.assertEqual(mat_e1[self.mat_orientacion.id]['lapso_2'], 'A')
        self.assertEqual(mat_e1[self.mat_orientacion.id]['lapso_3'], '')
        self.assertEqual(mat_e1[self.mat_orientacion.id]['definitiva'], 'A')


class LotesPermisosYMultiSedeTests(BoletinesFase3BaseTestCase):
    def test_permisos_roles_gestion_vs_restringidos(self):
        # Anónimo -> 401
        self.assertEqual(self._client().get(self.URL_LOTES).status_code, 401)

        # Docente y cajero -> 403
        for user in (self.docente_a, self.cajero_a):
            c = self._client(user)
            self.assertEqual(c.get(self.URL_LOTES).status_code, 403)
            self.assertEqual(
                c.post(
                    self.URL_LOTES,
                    {
                        'periodo_id': self.periodo_a.id,
                        'grado_id': self.grado_a1.id,
                        'lapso_id': self.lapso_1.id,
                    },
                    format='json',
                ).status_code,
                403,
            )

        # Director, Secretaría y Coordinador -> OK
        res = self._client(self.director_a).post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        lote_id = res.json()['id']

        for user in (self.director_a, self.secretaria_a, self.coordinador_a):
            c = self._client(user)
            self.assertEqual(c.get(self.URL_LOTES).status_code, 200)
            self.assertEqual(c.get(f'{self.URL_LOTES}{lote_id}/').status_code, 200)
            self.assertEqual(c.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/').status_code, 200)

        for user in (self.docente_a, self.cajero_a):
            c = self._client(user)
            self.assertEqual(c.get(f'{self.URL_LOTES}{lote_id}/').status_code, 403)
            self.assertEqual(c.get(f'{self.URL_LOTES}{lote_id}/datos-pdf/').status_code, 403)
            self.assertEqual(
                c.patch(
                    f'{self.URL_LOTES}{lote_id}/estudiantes/',
                    {'estudiantes': []},
                    format='json',
                ).status_code,
                403,
            )

    def test_aislamiento_multisede(self):
        # Director A crea lote en Sede A
        res_a = self._client(self.director_a).post(
            self.URL_LOTES,
            {
                'periodo_id': self.periodo_a.id,
                'grado_id': self.grado_a1.id,
                'lapso_id': self.lapso_1.id,
            },
            format='json',
        )
        self.assertEqual(res_a.status_code, 201)
        lote_a_id = res_a.json()['id']

        # Director B no ve lotes de Sede A en listado y recibe 403 en detalle/estudiantes/datos-pdf
        client_b = self._client(self.director_b)
        res_list_b = client_b.get(self.URL_LOTES)
        self.assertEqual(res_list_b.status_code, 200)
        self.assertEqual(res_list_b.json()['lotes'], [])

        self.assertEqual(client_b.get(f'{self.URL_LOTES}{lote_a_id}/').status_code, 403)
        self.assertEqual(
            client_b.get(f'{self.URL_LOTES}{lote_a_id}/datos-pdf/').status_code,
            403,
        )
        self.assertEqual(
            client_b.patch(
                f'{self.URL_LOTES}{lote_a_id}/estudiantes/',
                {
                    'estudiantes': [
                        {
                            'alumno_id': self.alumno_1.id,
                            'incluido': False,
                            'motivo_exclusion': 'Intento desde otra sede.',
                        }
                    ]
                },
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(
            client_b.post(
                self.URL_LOTES,
                {
                    'periodo_id': self.periodo_a.id,
                    'grado_id': self.grado_a1.id,
                    'lapso_id': self.lapso_2.id,
                },
                format='json',
            ).status_code,
            403,
        )
