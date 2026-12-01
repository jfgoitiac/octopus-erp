"""Pruebas F7 Backend: previsualización, cierre atómico, rollback, idempotencia,
generación reintentable de acta PDF, consistencia de boletines y reapertura auditada.
"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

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

from .closing import cerrar_consejo_atomico
from .models import CouncilMinutes, CouncilStudent, EvaluationCouncil, GradeAdjustment, GradeSnapshot
from .tests import _crear_usuario, _payload_config


class ConsejoEvaluacionF7CierreTests(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede F7', activa=True)
        self.coord = _crear_usuario('coord_f7', 'coordinador', self.sede)
        self.docente = _crear_usuario('doc_f7', 'docente', self.sede)

        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2026, 7, 15), estado='activo',
        )
        self.grado = GradoSeccion.objects.create(periodo=self.periodo, nombre='5to Año C', codigo='5C', activo=True)
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2025, 12, 15), activo=True, periodo=self.periodo,
        )
        self.mat = Materia.objects.create(
            nombre='Geografía', grado_seccion='5to Año C', docente=self.docente,
            sede=self.sede, periodo=self.periodo, grado=self.grado,
        )
        ConfiguracionCalificacion.objects.create(materia=self.mat, lapso=self.lapso, motor='legacy', evaluaciones_esperadas=1)

        rep = Representante.objects.create(
            cedula='V99887766', nombre='Elena', apellido='Castro',
            telefono='04149998877', correo='castro@example.com', direccion='Caracas',
        )
        self.alumno = Alumno.objects.create(
            cedula_escolar='CE-F7-1', nombre='Diego', apellido='Castro',
            grado_seccion='5to Año C', representante=rep, sede=self.sede,
        )
        self.nota_orig = Nota.objects.create(alumno=self.alumno, materia=self.mat, lapso=self.lapso, evaluacion_1=Decimal('9.00'))

        self.c_coord = APIClient()
        self.c_coord.force_authenticate(user=self.coord)
        self.c_doc = APIClient()
        self.c_doc.force_authenticate(user=self.docente)

        cfg = self.c_coord.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede.id, politica_aprobacion='coordinador_o_docente', permitir_reapertura=True),
            format='json',
        ).data
        consejo = self.c_coord.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': self.sede.id, 'periodo': self.periodo.id, 'grado': self.grado.id, 'lapso': self.lapso.id, 'configuracion': cfg['id']},
            format='json',
        ).data
        prep = self.c_coord.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/", {'expected_version': consejo['version']}, format='json').data
        start = self.c_coord.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/iniciar/", {'expected_version': prep['council']['version']}, format='json').data
        self.cid = start['council']['id']
        self.cs = CouncilStudent.objects.get(council_id=self.cid, alumno=self.alumno)
        self.snap = GradeSnapshot.objects.get(council_student=self.cs, materia=self.mat)

    def test_cierre_atomico_idempotencia_acta_pdf_boletines_y_reapertura(self):
        # 1. Previsualización bloquea si el estudiante aún está pendiente
        prev1 = self.c_coord.get(f'/api/consejo-evaluacion/consejos/{self.cid}/previsualizar-cierre/')
        self.assertEqual(prev1.status_code, 200)
        self.assertFalse(prev1.data['puede_cerrar'])
        self.assertIn('estudiantes_sin_revisar', prev1.data['bloqueos'])

        # 2. Proponer y aprobar ajuste 9.00 -> 10.00 (pasa estudiante a revisado_con_ajustes)
        prop = self.c_doc.post(
            f'/api/consejo-evaluacion/consejos/{self.cid}/propuestas/',
            {'snapshot_id': self.snap.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Defensa oral sobresaliente'},
            format='json',
        ).data['proposal']
        self.c_doc.post(
            f"/api/consejo-evaluacion/consejos/{self.cid}/propuestas/{prop['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )

        # 3. Docente NO puede cerrar el consejo (403)
        r_doc_close = self.c_doc.post(f'/api/consejo-evaluacion/consejos/{self.cid}/cerrar/', {}, format='json')
        self.assertEqual(r_doc_close.status_code, 403)

        # 4. Cierre atómico + idempotencia con Idempotency-Key
        r_c1 = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{self.cid}/cerrar/',
            {},
            format='json',
            HTTP_IDEMPOTENCY_KEY='close-key-1',
        )
        self.assertEqual(r_c1.status_code, 200)
        self.assertEqual(r_c1.data['council']['estado'], 'cerrado')
        self.assertTrue(GradeAdjustment.objects.get(snapshot=self.snap).publicado)

        # Reintento con misma clave -> 200 idempotente sin duplicar acta
        r_c2 = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{self.cid}/cerrar/',
            {},
            format='json',
            HTTP_IDEMPOTENCY_KEY='close-key-1',
        )
        self.assertEqual(r_c2.status_code, 200)
        self.assertEqual(CouncilMinutes.objects.filter(council_id=self.cid).count(), 1)

        # Cierre repetido sin clave -> 409 CONSEJO_YA_CERRADO
        r_c3 = self.c_coord.post(f'/api/consejo-evaluacion/consejos/{self.cid}/cerrar/', {}, format='json')
        self.assertEqual(r_c3.status_code, 409)
        self.assertEqual(r_c3.data['codigo'], 'CONSEJO_YA_CERRADO')

        # Edición bloqueada tras cierre
        r_edit_closed = self.c_doc.post(
            f'/api/consejo-evaluacion/consejos/{self.cid}/propuestas/',
            {'snapshot_id': self.snap.id, 'nota_propuesta': '11.00', 'fundamento_academico': 'Tarde'},
            format='json',
        )
        self.assertEqual(r_edit_closed.status_code, 409)

        # 5. Generación de acta PDF reintentable e idempotente (ReportLab)
        r_acta = self.c_coord.post(f'/api/consejo-evaluacion/consejos/{self.cid}/acta/', {}, format='json')
        self.assertEqual(r_acta.status_code, 200)
        self.assertEqual(r_acta.data['estado_generacion'], 'generada')

        r_pdf = self.c_coord.get(f'/api/consejo-evaluacion/consejos/{self.cid}/acta/?formato=pdf')
        self.assertEqual(r_pdf.status_code, 200)
        pdf_bytes = b''.join(r_pdf.streaming_content)
        self.assertTrue(pdf_bytes.startswith(b'%PDF'))

        # 6. Consistencia de boletines consolidados + integridad de Nota original
        r_bol = self.c_coord.get(f'/api/consejo-evaluacion/consejos/{self.cid}/boletines/')
        self.assertEqual(r_bol.status_code, 200)
        bol = r_bol.data['boletines'][0]
        self.assertEqual(bol['materias'][0]['nota_original'], '9.00')
        self.assertEqual(bol['materias'][0]['definitiva'], '10.00')
        self.assertTrue(bol['materias'][0]['aprobado'])

        # Nota original y Lapso global permanecen intactos (ADR-006)
        self.nota_orig.refresh_from_db()
        self.lapso.refresh_from_db()
        self.assertEqual(self.nota_orig.definitiva, Decimal('9.00'))
        self.assertTrue(self.lapso.activo)

        # 7. Reapertura excepcional requiere motivo y queda auditada
        r_reopen_bad = self.c_coord.post(f'/api/consejo-evaluacion/consejos/{self.cid}/reabrir/', {'motivo': ''}, format='json')
        self.assertEqual(r_reopen_bad.status_code, 400)

        r_reopen_ok = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{self.cid}/reabrir/',
            {'motivo': 'Corrección aprobada por dirección'},
            format='json',
        )
        self.assertEqual(r_reopen_ok.status_code, 200)
        self.assertEqual(r_reopen_ok.data['estado'], 'en_sesion')

    def test_rollback_atomico_ante_fallo_en_cierre(self):
        # Marcar estudiante como revisado sin cambios
        self.cs.estado = 'revisado_sin_cambios'
        self.cs.save(update_fields=['estado'])
        council = EvaluationCouncil.objects.get(pk=self.cid)

        # Simular fallo al crear acta dentro de la transacción de cierre
        with patch('consejo_evaluacion.closing.CouncilMinutes.objects.create', side_effect=RuntimeError('DB failure')):
            with self.assertRaises(RuntimeError):
                cerrar_consejo_atomico(council, usuario=self.coord)

        council.refresh_from_db()
        self.assertEqual(council.estado, 'en_sesion')
        self.assertIsNone(council.cerrado_en)
        self.assertEqual(CouncilMinutes.objects.filter(council=council).count(), 0)
