"""Pruebas F2 del Consejo de Evaluación Digital:
- Diagnóstico de preparación: notas faltantes, inconsistencias, secciones incompletas
- Bloqueo de preparación cuando faltan requisitos obligatorios
- Override excepcional únicamente cuando la política institucional lo permite y con justificación auditada
- Snapshot consistente de notas originales (sin mutar academico.Nota) y concurrencia optimista
"""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from academico.models import (
    Asistencia,
    ConfiguracionCalificacion,
    GradoSeccion,
    Lapso,
    Materia,
    Nota,
    PeriodoEscolar,
)
from multisede.models import Sede
from secretaria.models import Alumno, Representante

from .models import CouncilAuditLog, CouncilStudent, EvaluationCouncil, GradeSnapshot
from .tests import _crear_usuario, _payload_config


class ConsejoEvaluacionF2PreparacionTests(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede Principal', activa=True)
        self.coord = _crear_usuario('coord_f2', 'coordinador', self.sede)
        self.docente = _crear_usuario('docente_f2', 'docente', self.sede)

        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15),
            fecha_fin=date(2026, 7, 15),
            estado='activo',
        )
        self.grado = GradoSeccion.objects.create(
            periodo=self.periodo, nombre='4to Año B', codigo='4B', activo=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15),
            fecha_fin=date(2025, 12, 15),
            activo=True,
            periodo=self.periodo,
        )
        self.materia = Materia.objects.create(
            nombre='Química',
            grado_seccion='4to Año B',
            docente=self.docente,
            sede=self.sede,
            periodo=self.periodo,
            grado=self.grado,
        )
        ConfiguracionCalificacion.objects.create(
            materia=self.materia,
            lapso=self.lapso,
            motor='legacy',
            evaluaciones_esperadas=2,
        )

        self.rep = Representante.objects.create(
            cedula='V12345678',
            nombre='María',
            apellido='Gómez',
            telefono='04141234567',
            correo='rep@example.com',
            direccion='Caracas',
        )
        self.alumno_1 = Alumno.objects.create(
            cedula_escolar='CE-001',
            nombre='Carlos',
            apellido='Alvarez',
            grado_seccion='4to Año B',
            representante=self.rep,
            sede=self.sede,
        )
        self.alumno_2 = Alumno.objects.create(
            cedula_escolar='CE-002',
            nombre='Elena',
            apellido='Zapata',
            grado_seccion='4to Año B',
            representante=self.rep,
            sede=self.sede,
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.coord)

    def _crear_config_y_consejo(self, **cfg_overrides):
        cfg = self.client.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede.id, **cfg_overrides),
            format='json',
        ).data
        consejo = self.client.post(
            '/api/consejo-evaluacion/consejos/',
            {
                'sede': self.sede.id,
                'periodo': self.periodo.id,
                'grado': self.grado.id,
                'lapso': self.lapso.id,
                'configuracion': cfg['id'],
            },
            format='json',
        ).data
        return consejo

    def test_preparacion_bloquea_si_faltan_notas_y_permite_override_auditado(self):
        # Solo alumno_1 tiene las 2 evaluaciones completas; alumno_2 está incompleto
        Nota.objects.create(
            alumno=self.alumno_1, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('14.00'), evaluacion_2=Decimal('16.00'),
        )
        Nota.objects.create(
            alumno=self.alumno_2, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('8.00'), evaluacion_2=None,
        )

        # Política estricta: permitir_inicio_incompleto=False
        consejo = self._crear_config_y_consejo(permitir_inicio_incompleto=False)
        diag = self.client.get(f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparacion/")
        self.assertEqual(diag.status_code, 200)
        self.assertFalse(diag.data['listo_para_iniciar'])
        self.assertFalse(diag.data['puede_override'])
        self.assertIn('notas_faltantes', diag.data['bloqueos'])
        self.assertEqual(diag.data['resumen']['notas_faltantes'], 1)

        # Intento normal bloqueado (409 REQUISITOS_INCOMPLETOS)
        r_block = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {'expected_version': consejo['version']},
            format='json',
        )
        self.assertEqual(r_block.status_code, 409)
        self.assertEqual(r_block.data['codigo'], 'REQUISITOS_INCOMPLETOS')

        # Override rechazado si política no lo habilita
        r_no_override = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {'expected_version': consejo['version'], 'override': True, 'justificacion': 'Urgencia'},
            format='json',
        )
        self.assertEqual(r_no_override.status_code, 409)
        self.assertEqual(r_no_override.data['codigo'], 'OVERRIDE_NO_PERMITIDO')

        # Cambiar a consejo con política permitir_inicio_incompleto=True
        EvaluationCouncil.objects.filter(pk=consejo['id']).update(estado='anulado')
        consejo2 = self._crear_config_y_consejo(permitir_inicio_incompleto=True)

        # Override sin justificación -> 400
        r_no_just = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo2['id']}/preparar/",
            {'expected_version': consejo2['version'], 'override': True, 'justificacion': ''},
            format='json',
        )
        self.assertEqual(r_no_just.status_code, 400)
        self.assertEqual(r_no_just.data['codigo'], 'JUSTIFICACION_REQUERIDA')

        # Override con justificación -> 200 y auditado
        r_ok = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo2['id']}/preparar/",
            {'expected_version': consejo2['version'], 'override': True, 'justificacion': 'Alumno con reposo médico'},
            format='json',
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.data['council']['estado'], 'preparado')
        self.assertTrue(r_ok.data['council']['notas_faltantes_override'])
        self.assertTrue(
            CouncilAuditLog.objects.filter(council_id=consejo2['id'], accion='consejo_preparado').exists()
        )

    def test_preparacion_completa_crea_snapshot_consistente_y_respeta_orden(self):
        Nota.objects.create(
            alumno=self.alumno_1, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('15.00'), evaluacion_2=Decimal('17.00'),
        )
        Nota.objects.create(
            alumno=self.alumno_2, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('9.00'), evaluacion_2=Decimal('9.00'),
        )
        Asistencia.objects.create(alumno=self.alumno_2, fecha=date(2025, 10, 1), presente=True)
        Asistencia.objects.create(alumno=self.alumno_2, fecha=date(2025, 10, 2), presente=False)

        consejo = self._crear_config_y_consejo(orden_discusion='promedio_asc')
        r_prep = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {'expected_version': consejo['version']},
            format='json',
        )
        self.assertEqual(r_prep.status_code, 200)
        self.assertEqual(r_prep.data['council']['estado'], 'preparado')
        self.assertEqual(r_prep.data['preparacion']['resumen']['aprobados'], 1)
        self.assertEqual(r_prep.data['preparacion']['resumen']['reprobados'], 1)

        # Orden promedio_asc: alumno_2 (9.00) va primero que alumno_1 (16.00)
        estudiantes = list(CouncilStudent.objects.filter(council_id=consejo['id']).order_by('orden'))
        self.assertEqual(estudiantes[0].alumno_id, self.alumno_2.id)
        self.assertEqual(estudiantes[0].promedio_original, Decimal('9.00'))
        self.assertEqual(estudiantes[0].asistencia_porcentaje, Decimal('50.00'))
        self.assertEqual(estudiantes[1].alumno_id, self.alumno_1.id)
        self.assertEqual(estudiantes[1].promedio_original, Decimal('16.00'))

        # Snapshot inmutable: si después alguien edita Nota en academico, el snapshot NO cambia
        snap = GradeSnapshot.objects.get(council_student=estudiantes[0], materia=self.materia)
        self.assertEqual(snap.nota_original, Decimal('9.00'))

        # Conflicto optimista si alguien intenta re-preparar con versión vieja
        r_stale = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {'expected_version': consejo['version']},
            format='json',
        )
        self.assertEqual(r_stale.status_code, 409)
        self.assertEqual(r_stale.data['codigo'], 'VERSION_CONFLICT')

    def test_config_default_permite_inicio_incompleto_y_ajusta_solo_notas_cargadas(self):
        # Solo alumno_1 tiene nota cargada; alumno_2 no tiene ninguna calificación registrada
        Nota.objects.create(
            alumno=self.alumno_1, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('9.00'), evaluacion_2=Decimal('9.00'),
        )

        # Al omitir permitir_inicio_incompleto en el payload, el default del modelo es True
        payload = _payload_config(self.sede.id)
        payload.pop('permitir_inicio_incompleto', None)
        cfg = self.client.post('/api/consejo-evaluacion/configuraciones/', payload, format='json').data
        self.assertTrue(cfg['permitir_inicio_incompleto'])

        consejo = self.client.post(
            '/api/consejo-evaluacion/consejos/',
            {
                'sede': self.sede.id,
                'periodo': self.periodo.id,
                'grado': self.grado.id,
                'lapso': self.lapso.id,
                'configuracion': cfg['id'],
            },
            format='json',
        ).data

        # Preparar con excepción auditada e iniciar sesión
        r_prep = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {
                'expected_version': consejo['version'],
                'override': True,
                'justificacion': 'Ajuste parcial mientras otros docentes cargan notas',
            },
            format='json',
        )
        self.assertEqual(r_prep.status_code, 200)
        self.assertTrue(r_prep.data['council']['notas_faltantes_override'])

        r_ini = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/iniciar/",
            {'expected_version': r_prep.data['council']['version']},
            format='json',
        )
        self.assertEqual(r_ini.status_code, 200)

        snap_con_nota = GradeSnapshot.objects.get(
            council_student__council_id=consejo['id'],
            council_student__alumno=self.alumno_1,
            materia=self.materia,
        )
        snap_sin_nota = GradeSnapshot.objects.get(
            council_student__council_id=consejo['id'],
            council_student__alumno=self.alumno_2,
            materia=self.materia,
        )
        self.assertIsNotNone(snap_con_nota.nota_original)
        self.assertIsNone(snap_sin_nota.nota_original)

        # Ajustar alumno con nota cargada -> permitido
        r_ok = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/propuestas/",
            {
                'snapshot_id': snap_con_nota.id,
                'nota_propuesta': '10.00',
                'fundamento_academico': 'Participación destacada en laboratorio',
            },
            format='json',
        )
        self.assertEqual(r_ok.status_code, 201)

        # Intentar ajustar celda sin nota cargada -> rechazado con MATERIA_NO_ELEGIBLE
        r_missing = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/propuestas/",
            {
                'snapshot_id': snap_sin_nota.id,
                'nota_propuesta': '10.00',
                'fundamento_academico': 'Intento sobre nota inexistente',
            },
            format='json',
        )
        self.assertEqual(r_missing.status_code, 400)
        self.assertEqual(r_missing.data['codigo'], 'MATERIA_NO_ELEGIBLE')

    def test_materia_sin_configuracion_ni_plan_no_bloquea_override(self):
        # Materia adicional sin ConfiguracionCalificacion ni PlanEvaluacion (genera fuente_sin_resolver)
        Materia.objects.create(
            nombre='Física',
            grado_seccion='4to Año B',
            docente=self.docente,
            sede=self.sede,
            periodo=self.periodo,
            grado=self.grado,
        )
        Nota.objects.create(
            alumno=self.alumno_1, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('16.00'), evaluacion_2=Decimal('18.00'),
        )

        consejo = self._crear_config_y_consejo(permitir_inicio_incompleto=True)
        diag = self.client.get(f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparacion/")
        self.assertEqual(diag.status_code, 200)
        self.assertIn('inconsistencias_configuracion_notas', diag.data['bloqueos'])
        self.assertTrue(diag.data['puede_override'])

        r_prep = self.client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {
                'expected_version': consejo['version'],
                'override': True,
                'justificacion': 'Física aún no tiene plan de evaluación cargado',
            },
            format='json',
        )
        self.assertEqual(r_prep.status_code, 200)
        self.assertEqual(r_prep.data['council']['estado'], 'preparado')
