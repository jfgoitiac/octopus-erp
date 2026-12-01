"""Pruebas F6 Backend: sincronización batch offline, idempotencia y detección de conflictos."""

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

from .models import AdjustmentProposal, CouncilStudent, GradeSnapshot
from .tests import _crear_usuario, _payload_config


class ConsejoEvaluacionF6SyncTests(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede F6', activa=True)
        self.coord = _crear_usuario('coord_f6', 'coordinador', self.sede)
        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2026, 7, 15), estado='activo',
        )
        self.grado = GradoSeccion.objects.create(periodo=self.periodo, nombre='1er Año A', codigo='1A', activo=True)
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2025, 12, 15), activo=True, periodo=self.periodo,
        )
        self.mat = Materia.objects.create(
            nombre='Castellano', grado_seccion='1er Año A', sede=self.sede, periodo=self.periodo, grado=self.grado,
        )
        ConfiguracionCalificacion.objects.create(materia=self.mat, lapso=self.lapso, motor='legacy', evaluaciones_esperadas=1)
        rep = Representante.objects.create(
            cedula='V77665544', nombre='Clara', apellido='Vega',
            telefono='04145556677', correo='vega@example.com', direccion='Caracas',
        )
        self.alumno = Alumno.objects.create(
            cedula_escolar='CE-F6-1', nombre='Mateo', apellido='Vega',
            grado_seccion='1er Año A', representante=rep, sede=self.sede,
        )
        Nota.objects.create(alumno=self.alumno, materia=self.mat, lapso=self.lapso, evaluacion_1=Decimal('9.00'))

        self.client = APIClient()
        self.client.force_authenticate(user=self.coord)
        cfg = self.client.post('/api/consejo-evaluacion/configuraciones/', _payload_config(self.sede.id), format='json').data
        consejo = self.client.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': self.sede.id, 'periodo': self.periodo.id, 'grado': self.grado.id, 'lapso': self.lapso.id, 'configuracion': cfg['id']},
            format='json',
        ).data
        prep = self.client.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/", {'expected_version': consejo['version']}, format='json').data
        start = self.client.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/iniciar/", {'expected_version': prep['council']['version']}, format='json').data
        self.cid = start['council']['id']
        self.cs = CouncilStudent.objects.get(council_id=self.cid, alumno=self.alumno)
        self.snap = GradeSnapshot.objects.get(council_student=self.cs, materia=self.mat)

    def test_sync_idempotente_y_conflicto_version(self):
        op_ok = {
            'idempotency_key': 'uuid-offline-001',
            'tipo': 'propuesta',
            'base_version': self.cs.version,
            'payload': {
                'snapshot_id': self.snap.id,
                'nota_propuesta': '10.00',
                'fundamento_academico': 'Sincronización desde modo sin conexión',
            },
        }
        r1 = self.client.post(f'/api/consejo-evaluacion/consejos/{self.cid}/sync/', {'operaciones': [op_ok]}, format='json')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data['resultados'][0]['estado'], 'sincronizado')
        self.assertEqual(AdjustmentProposal.objects.count(), 1)

        # Replay con la misma clave -> duplicado sin crear segundo registro (sin error de versión porque idempotency resuelve primero? Nota: al reenviar con base_version vieja tras ya haberse creado, verificamos que con versión actual devuelve duplicado)
        self.cs.refresh_from_db()
        op_replay = {**op_ok, 'base_version': self.cs.version}
        r2 = self.client.post(f'/api/consejo-evaluacion/consejos/{self.cid}/sync/', {'operaciones': [op_replay]}, format='json')
        self.assertEqual(r2.data['resultados'][0]['estado'], 'duplicado')
        self.assertEqual(AdjustmentProposal.objects.count(), 1)

        # Operación nueva con base_version obsoleta -> conflicto explícito
        op_conflicto = {
            'idempotency_key': 'uuid-offline-002',
            'tipo': 'propuesta',
            'base_version': 1,  # versión vieja (actual es 2)
            'payload': {
                'snapshot_id': self.snap.id,
                'nota_propuesta': '10.50',
                'fundamento_academico': 'Edición en conflicto',
            },
        }
        r3 = self.client.post(f'/api/consejo-evaluacion/consejos/{self.cid}/sync/', {'operaciones': [op_conflicto]}, format='json')
        self.assertEqual(r3.data['resultados'][0]['estado'], 'conflicto')
        self.assertEqual(r3.data['resultados'][0]['codigo'], 'VERSION_CONFLICT')
