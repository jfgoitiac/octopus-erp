"""Pruebas F3 Backend: matriz interactiva, ficha académica, estados y modo proyección."""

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

from .tests import _crear_usuario, _payload_config


class ConsejoEvaluacionF3MatrizTests(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede F3', activa=True)
        self.coord = _crear_usuario('coord_f3', 'coordinador', self.sede)
        self.docente = _crear_usuario('doc_f3', 'docente', self.sede)

        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15),
            fecha_fin=date(2026, 7, 15),
            estado='activo',
        )
        self.grado = GradoSeccion.objects.create(
            periodo=self.periodo, nombre='3er Año A', codigo='3A', activo=True,
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15),
            fecha_fin=date(2025, 12, 15),
            activo=True,
            periodo=self.periodo,
        )
        self.mat = Materia.objects.create(
            nombre='Biología',
            grado_seccion='3er Año A',
            docente=self.docente,
            sede=self.sede,
            periodo=self.periodo,
            grado=self.grado,
        )
        ConfiguracionCalificacion.objects.create(
            materia=self.mat, lapso=self.lapso, motor='legacy', evaluaciones_esperadas=1,
        )

        self.rep = Representante.objects.create(
            cedula='V22334455', nombre='Luis', apellido='Ríos',
            telefono='04121234567', correo='rios@example.com', direccion='Caracas',
        )
        self.alumno = Alumno.objects.create(
            cedula_escolar='CE-F3-1', nombre='Sofía', apellido='Ríos',
            grado_seccion='3er Año A', representante=self.rep, sede=self.sede,
        )
        Nota.objects.create(
            alumno=self.alumno, materia=self.mat, lapso=self.lapso, evaluacion_1=Decimal('9.00'),
        )

        self.client_coord = APIClient()
        self.client_coord.force_authenticate(user=self.coord)
        self.client_doc = APIClient()
        self.client_doc.force_authenticate(user=self.docente)

        cfg = self.client_coord.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede.id),
            format='json',
        ).data
        consejo = self.client_coord.post(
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
        self.preview_borrador = self.client_coord.get(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/matriz/"
        )
        prep = self.client_coord.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/",
            {'expected_version': consejo['version']},
            format='json',
        ).data
        start = self.client_coord.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/iniciar/",
            {'expected_version': prep['council']['version']},
            format='json',
        ).data
        self.council_id = start['council']['id']

    def test_matriz_preview_disponible_en_borrador(self):
        self.assertEqual(self.preview_borrador.status_code, 200)
        self.assertTrue(self.preview_borrador.data['es_preview'])
        self.assertEqual(len(self.preview_borrador.data['materias']), 1)
        self.assertEqual(len(self.preview_borrador.data['estudiantes']), 1)
        celda = self.preview_borrador.data['estudiantes'][0]['celdas'][str(self.mat.id)]
        self.assertIsNone(celda['snapshot_id'])
        self.assertEqual(celda['nota_original'], '9.00')

    def test_matriz_ficha_estados_y_proyeccion(self):
        r_mat = self.client_coord.get(f'/api/consejo-evaluacion/consejos/{self.council_id}/matriz/')
        self.assertEqual(r_mat.status_code, 200)
        self.assertEqual(len(r_mat.data['materias']), 1)
        self.assertEqual(len(r_mat.data['estudiantes']), 1)
        est = r_mat.data['estudiantes'][0]
        self.assertEqual(est['estado'], 'pendiente')
        self.assertEqual(est['celdas'][str(self.mat.id)]['nota_original'], '9.00')

        # Actualizar estado de estudiante: pendiente -> en_discusion -> revisado_sin_cambios
        r_disc = self.client_coord.patch(
            f"/api/consejo-evaluacion/consejos/{self.council_id}/estudiantes/{est['id']}/",
            {'estado': 'en_discusion', 'observacion_consejo': 'Revisar asistencia', 'expected_version': est['version']},
            format='json',
        )
        self.assertEqual(r_disc.status_code, 200)
        self.assertEqual(r_disc.data['estado'], 'en_discusion')

        # Concurrencia optimista con versión vieja -> 409
        r_stale = self.client_coord.patch(
            f"/api/consejo-evaluacion/consejos/{self.council_id}/estudiantes/{est['id']}/",
            {'estado': 'revisado_sin_cambios', 'expected_version': est['version']},
            format='json',
        )
        self.assertEqual(r_stale.status_code, 409)
        self.assertEqual(r_stale.data['codigo'], 'VERSION_CONFLICT')

        # Ficha académica inteligente
        r_ficha = self.client_coord.get(
            f"/api/consejo-evaluacion/consejos/{self.council_id}/estudiantes/{est['id']}/ficha/"
        )
        self.assertEqual(r_ficha.status_code, 200)
        self.assertEqual(len(r_ficha.data['materias_reprobadas']), 1)
        self.assertIn('historial_academico', r_ficha.data)

        # Control de modo proyección: solo coordinador/gestor (docente -> 403)
        r_proj_doc = self.client_doc.patch(
            f'/api/consejo-evaluacion/consejos/{self.council_id}/sesion/',
            {'modo_proyeccion': True},
            format='json',
        )
        self.assertEqual(r_proj_doc.status_code, 403)

        r_proj_ok = self.client_coord.patch(
            f'/api/consejo-evaluacion/consejos/{self.council_id}/sesion/',
            {'modo_proyeccion': True, 'estudiante_activo': est['id']},
            format='json',
        )
        self.assertEqual(r_proj_ok.status_code, 200)
        self.assertTrue(r_proj_ok.data['modo_proyeccion'])
        self.assertEqual(r_proj_ok.data['estudiante_activo'], est['id'])
