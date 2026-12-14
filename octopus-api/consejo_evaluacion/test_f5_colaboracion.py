"""Pruebas F5 Backend: colaboración, permisos negativos, políticas de aprobación,
bloqueo por materia, concurrencia optimista y feed incremental de eventos.
"""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from academico.models import (
    ConfiguracionCalificacion,
    GradoSeccion,
    Lapso,
    Materia,
    Nota,
    PeriodoEscolar,
)
from multisede.models import Sede
from secretaria.models import Alumno, Representante

from .models import CouncilStudent, GradeAdjustment, GradeSnapshot
from .tests import _crear_usuario, _payload_config


class ConsejoEvaluacionF5ColaboracionTests(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede F5', activa=True)
        self.coord = _crear_usuario('coord_f5', 'coordinador', self.sede)
        self.doc_mat = _crear_usuario('doc_mat_f5', 'docente', self.sede)
        self.doc_fis = _crear_usuario('doc_fis_f5', 'docente', self.sede)

        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2026, 7, 15), estado='activo',
        )
        self.grado = GradoSeccion.objects.create(
            periodo=self.periodo, nombre='5to Año B', codigo='5B', activo=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2025, 12, 15), activo=True, periodo=self.periodo,
        )
        self.mat = Materia.objects.create(
            nombre='Matemática', grado_seccion='5to Año B', docente=self.doc_mat,
            sede=self.sede, periodo=self.periodo, grado=self.grado,
        )
        self.fis = Materia.objects.create(
            nombre='Física', grado_seccion='5to Año B', docente=self.doc_fis,
            sede=self.sede, periodo=self.periodo, grado=self.grado,
        )
        for m in (self.mat, self.fis):
            ConfiguracionCalificacion.objects.create(materia=m, lapso=self.lapso, motor='legacy', evaluaciones_esperadas=1)

        self.rep = Representante.objects.create(
            cedula='V44556677', nombre='Jorge', apellido='Méndez',
            telefono='04141112233', correo='mendez@example.com', direccion='Caracas',
        )
        self.alumno = Alumno.objects.create(
            cedula_escolar='CE-F5-1', nombre='Lucas', apellido='Méndez',
            grado_seccion='5to Año B', representante=self.rep, sede=self.sede,
        )
        self.nota_mat = Nota.objects.create(alumno=self.alumno, materia=self.mat, lapso=self.lapso, evaluacion_1=Decimal('9.00'))
        self.nota_fis = Nota.objects.create(alumno=self.alumno, materia=self.fis, lapso=self.lapso, evaluacion_1=Decimal('9.00'))

        self.c_coord = APIClient()
        self.c_coord.force_authenticate(user=self.coord)
        self.c_doc_mat = APIClient()
        self.c_doc_mat.force_authenticate(user=self.doc_mat)
        self.c_doc_fis = APIClient()
        self.c_doc_fis.force_authenticate(user=self.doc_fis)

    def _iniciar_consejo(self, **cfg_overrides):
        cfg = self.c_coord.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede.id, **cfg_overrides),
            format='json',
        ).data
        consejo = self.c_coord.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': self.sede.id, 'periodo': self.periodo.id, 'grado': self.grado.id, 'lapso': self.lapso.id, 'configuracion': cfg['id']},
            format='json',
        ).data
        prep = self.c_coord.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {'expected_version': consejo['version']},
            format='json',
        ).data
        start = self.c_coord.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/iniciar/",
            {'expected_version': prep['council']['version']},
            format='json',
        ).data
        cs = CouncilStudent.objects.get(council_id=start['council']['id'], alumno=self.alumno)
        snap_mat = GradeSnapshot.objects.get(council_student=cs, materia=self.mat)
        snap_fis = GradeSnapshot.objects.get(council_student=cs, materia=self.fis)
        return start['council']['id'], cs, snap_mat, snap_fis

    def test_permisos_negativos_politica_docente_requerido_y_eventos(self):
        cid, cs, snap_mat, snap_fis = self._iniciar_consejo(politica_aprobacion='docente_requerido')

        # 1. Docente de Matemática NO puede proponer ajuste en Física (403 MATERIA_NO_AUTORIZADA)
        r_forb = self.c_doc_mat.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap_fis.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Intento cruzado'},
            format='json',
        )
        self.assertEqual(r_forb.status_code, 403)
        self.assertEqual(r_forb.data['codigo'], 'MATERIA_NO_AUTORIZADA')

        # 2. Propuesta sin fundamento académico -> 400
        r_no_fund = self.c_doc_mat.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap_mat.id, 'nota_propuesta': '10.00', 'fundamento_academico': ''},
            format='json',
        )
        self.assertEqual(r_no_fund.status_code, 400)
        self.assertEqual(r_no_fund.data['codigo'], 'FUNDAMENTO_REQUERIDO')

        # 3. Propuesta válida del coordinador con expected_version
        r_prop = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {
                'snapshot_id': snap_mat.id,
                'nota_propuesta': '10.00',
                'fundamento_academico': 'Participación destacada en laboratorio y recuperación oral',
                'expected_version': cs.version,
            },
            format='json',
        )
        self.assertEqual(r_prop.status_code, 201)
        prop_id = r_prop.data['proposal']['id']

        # 4. Conflicto optimista si alguien usa la versión vieja del estudiante
        r_conf = self.c_doc_mat.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {
                'snapshot_id': snap_mat.id,
                'nota_propuesta': '10.50',
                'fundamento_academico': 'Otro ajuste simultáneo',
                'expected_version': cs.version,  # obsoleta
            },
            format='json',
        )
        self.assertEqual(r_conf.status_code, 409)
        self.assertEqual(r_conf.data['codigo'], 'VERSION_CONFLICT')

        # 5. Un docente de otra materia (Física) NO puede aprobar propuestas de Matemática
        r_doc_otro = self.c_doc_fis.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop_id}/decidir/',
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_doc_otro.status_code, 403)
        self.assertEqual(r_doc_otro.data['codigo'], 'PERMISO_DENEGADO')

        # 6. El coordinador aprueba directamente sin exigir aprobación obligatoria del docente
        r_coord_ap = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop_id}/decidir/',
            {'decision': 'aprobada', 'comentario': 'Avalado por desempeño continuo'},
            format='json',
        )
        self.assertEqual(r_coord_ap.status_code, 200)
        self.assertEqual(r_coord_ap.data['proposal']['estado'], 'aprobada')
        self.assertEqual(r_coord_ap.data['student']['promedio_ajustado'], '9.50')
        self.assertEqual(r_coord_ap.data['student']['materias_reprobadas_ajustado'], 1)
        self.assertEqual(GradeAdjustment.objects.count(), 1)

        # Secretaría también tiene acceso total para proponer y aprobar ajustes
        sec = _crear_usuario('sec_f5', 'secretaria', self.sede)
        c_sec = APIClient()
        c_sec.force_authenticate(user=sec)
        r_sec_prop = c_sec.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {
                'snapshot_id': snap_fis.id,
                'nota_propuesta': '10.00',
                'fundamento_academico': 'Ajuste registrado por secretaría',
            },
            format='json',
        )
        self.assertEqual(r_sec_prop.status_code, 201, r_sec_prop.data)
        r_sec_ap = c_sec.post(
            f"/api/consejo-evaluacion/consejos/{cid}/propuestas/{r_sec_prop.data['proposal']['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_sec_ap.status_code, 200, r_sec_ap.data)
        self.assertEqual(r_sec_ap.data['proposal']['estado'], 'aprobada')

        # Nota original en academico.Nota permanece intacta
        self.nota_mat.refresh_from_db()
        self.assertEqual(self.nota_mat.definitiva, Decimal('9.00'))

        # 7. Feed incremental de eventos devuelve secuencia > 0
        r_ev = self.c_doc_mat.get(f'/api/consejo-evaluacion/consejos/{cid}/eventos/?desde_secuencia=0')
        self.assertEqual(r_ev.status_code, 200)
        self.assertGreaterEqual(r_ev.data['ultima_secuencia'], 4)
        acciones = [e['accion'] for e in r_ev.data['eventos']]
        self.assertIn('propuesta_creada', acciones)
        self.assertIn('propuesta_aprobada', acciones)

    def test_bloqueo_materia_y_doble_confirmacion(self):
        cid, cs, snap_mat, snap_fis = self._iniciar_consejo(politica_aprobacion='doble_confirmacion')

        # Docente bloquea Física
        r_lock = self.c_doc_fis.post(
            f'/api/consejo-evaluacion/consejos/{cid}/snapshots/{snap_fis.id}/bloqueo/',
            {'bloqueada': True, 'motivo': 'Inasistencias injustificadas'},
            format='json',
        )
        self.assertEqual(r_lock.status_code, 200)
        self.assertTrue(r_lock.data['bloqueada_por_docente'])

        # Propuesta sobre Física bloqueada -> 409 MATERIA_BLOQUEADA
        r_blocked = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap_fis.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Revisión'},
            format='json',
        )
        self.assertEqual(r_blocked.status_code, 409)
        self.assertEqual(r_blocked.data['codigo'], 'MATERIA_BLOQUEADA')

        # Doble confirmación en Matemática: primera aprobación (docente) deja pendiente; segunda (coord) aplica ajuste
        r_prop = self.c_doc_mat.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap_mat.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Proyecto final'},
            format='json',
        )
        prop_id = r_prop.data['proposal']['id']

        r_ap1 = self.c_doc_mat.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop_id}/decidir/',
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_ap1.status_code, 200)
        self.assertEqual(r_ap1.data['proposal']['estado'], 'propuesta')  # aún falta coordinador
        self.assertIsNone(r_ap1.data['adjustment'])

        r_ap2 = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop_id}/decidir/',
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_ap2.status_code, 200)
        self.assertEqual(r_ap2.data['proposal']['estado'], 'aprobada')
        self.assertIsNotNone(r_ap2.data['adjustment'])
