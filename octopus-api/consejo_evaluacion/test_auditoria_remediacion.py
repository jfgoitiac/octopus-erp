"""Pruebas de regresión para hallazgos de auditoría AUD-01, AUD-02, AUD-03, AUD-06, AUD-07, AUD-11."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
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

Usuario = get_user_model()


class AuditoriaRemediacionBackendTests(TestCase):
    def setUp(self):
        self.sede_1 = Sede.objects.create(nombre='Sede Uno', activa=True)
        self.sede_2 = Sede.objects.create(nombre='Sede Dos', activa=True)

        self.coord_1 = _crear_usuario('coord_aud1', 'coordinador', self.sede_1)
        self.doc_1 = _crear_usuario('doc_aud1', 'docente', self.sede_1)
        self.doc_otro_periodo = _crear_usuario('doc_aud_otro', 'docente', self.sede_1)
        self.superuser = Usuario.objects.create_superuser('super_aud', 'super@example.com', 'Password123!')

        self.periodo_1 = PeriodoEscolar.objects.create(
            sede=self.sede_1, nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2026, 7, 15), estado='activo',
        )
        self.periodo_1_viejo = PeriodoEscolar.objects.create(
            sede=self.sede_1, nombre='2024-2025',
            fecha_inicio=date(2024, 9, 15), fecha_fin=date(2025, 7, 15), estado='cerrado',
        )
        self.periodo_2 = PeriodoEscolar.objects.create(
            sede=self.sede_2, nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2026, 7, 15), estado='activo',
        )

        self.grado_1 = GradoSeccion.objects.create(periodo=self.periodo_1, nombre='5to Año A', codigo='5A', activo=True)
        self.grado_1_viejo = GradoSeccion.objects.create(periodo=self.periodo_1_viejo, nombre='5to Año A', codigo='5A', activo=True)
        self.grado_2 = GradoSeccion.objects.create(periodo=self.periodo_2, nombre='5to Año A', codigo='5A', activo=True)

        self.lapso_1 = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2025, 12, 15), activo=True, periodo=self.periodo_1,
        )
        self.lapso_2 = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2025, 12, 15), activo=True, periodo=self.periodo_2,
        )

        self.mat_1 = Materia.objects.create(
            nombre='Matemática', grado_seccion='5to Año A', docente=self.doc_1,
            sede=self.sede_1, periodo=self.periodo_1, grado=self.grado_1,
        )
        # Docente distinto que dicta "5to Año A" en OTRO período (AUD-07)
        Materia.objects.create(
            nombre='Matemática', grado_seccion='5to Año A', docente=self.doc_otro_periodo,
            sede=self.sede_1, periodo=self.periodo_1_viejo, grado=self.grado_1_viejo,
        )
        ConfiguracionCalificacion.objects.create(
            materia=self.mat_1, lapso=self.lapso_1, motor='legacy', evaluaciones_esperadas=1,
        )

        rep = Representante.objects.create(
            cedula='V11223344', nombre='Ana', apellido='Silva',
            telefono='04141111111', correo='silva@example.com', direccion='Caracas',
        )
        self.alumno = Alumno.objects.create(
            cedula_escolar='CE-AUD-1', nombre='Juan', apellido='Silva',
            grado_seccion='5to Año A', representante=rep, sede=self.sede_1,
        )
        Nota.objects.create(alumno=self.alumno, materia=self.mat_1, lapso=self.lapso_1, evaluacion_1=Decimal('9.00'))

        self.c_coord = APIClient()
        self.c_coord.force_authenticate(user=self.coord_1)
        self.c_doc = APIClient()
        self.c_doc.force_authenticate(user=self.doc_1)
        self.c_doc_otro = APIClient()
        self.c_doc_otro.force_authenticate(user=self.doc_otro_periodo)
        self.c_super = APIClient()
        self.c_super.force_authenticate(user=self.superuser)

    def _crear_y_iniciar(self, **cfg_overrides):
        cfg = self.c_coord.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_1.id, **cfg_overrides),
            format='json',
        ).data
        consejo = self.c_coord.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': self.sede_1.id, 'periodo': self.periodo_1.id, 'grado': self.grado_1.id, 'lapso': self.lapso_1.id, 'configuracion': cfg['id']},
            format='json',
        ).data
        prep = self.c_coord.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/", {'expected_version': consejo['version']}, format='json').data
        start = self.c_coord.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/iniciar/", {'expected_version': prep['council']['version']}, format='json').data
        cs = CouncilStudent.objects.get(council_id=start['council']['id'], alumno=self.alumno)
        snap = GradeSnapshot.objects.get(council_student=cs, materia=self.mat_1)
        return start['council']['id'], cs, snap

    def test_aud01_doble_confirmacion_no_acepta_un_solo_superusuario(self):
        cid, cs, snap = self._crear_y_iniciar(politica_aprobacion='doble_confirmacion')
        prop = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Evidencia oral'},
            format='json',
        ).data['proposal']

        # Superusuario aprueba una vez -> NO debe satisfacer doble_confirmacion ni crear GradeAdjustment
        r_sup = self.c_super.post(
            f"/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_sup.status_code, 200)
        self.assertEqual(r_sup.data['proposal']['estado'], 'propuesta')
        self.assertIsNone(r_sup.data['adjustment'])
        self.assertEqual(GradeAdjustment.objects.count(), 0)

        # Mismo superusuario intenta aprobar de nuevo -> 409 APROBACION_DUPLICADA
        r_dup = self.c_super.post(
            f"/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_dup.status_code, 409)
        self.assertEqual(r_dup.data['codigo'], 'APROBACION_DUPLICADA')

        # Ahora el docente titular real aprueba -> dos usuarios distintos -> SÍ se crea ajuste
        r_doc = self.c_doc.post(
            f"/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )
        self.assertEqual(r_doc.status_code, 200)
        self.assertEqual(r_doc.data['proposal']['estado'], 'aprobada')
        self.assertIsNotNone(r_doc.data['adjustment'])

    def test_aud02_sync_estado_estudiante_idempotente_y_conflicto_payload(self):
        cid, cs, _ = self._crear_y_iniciar()
        op = {
            'idempotency_key': 'idem-est-001',
            'tipo': 'estado_estudiante',
            'base_version': cs.version,
            'payload': {'student_id': cs.id, 'estado': 'en_discusion', 'observacion_consejo': 'En revisión'},
        }
        r1 = self.c_coord.post(f'/api/consejo-evaluacion/consejos/{cid}/sync/', {'operaciones': [op]}, format='json')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data['resultados'][0]['estado'], 'sincronizado')

        # Reenvío exacto con misma clave y misma base_version original -> 'duplicado' sin error ni doble incremento
        r2 = self.c_coord.post(f'/api/consejo-evaluacion/consejos/{cid}/sync/', {'operaciones': [op]}, format='json')
        self.assertEqual(r2.data['resultados'][0]['estado'], 'duplicado')
        cs.refresh_from_db()
        self.assertEqual(cs.version, 2)

        # Misma clave con payload distinto -> conflicto IDEMPOTENCY_CONFLICT
        op_diff = {**op, 'payload': {'student_id': cs.id, 'estado': 'pendiente'}}
        r3 = self.c_coord.post(f'/api/consejo-evaluacion/consejos/{cid}/sync/', {'operaciones': [op_diff]}, format='json')
        self.assertEqual(r3.data['resultados'][0]['estado'], 'conflicto')
        self.assertEqual(r3.data['resultados'][0]['codigo'], 'IDEMPOTENCY_CONFLICT')

    def test_aud03_y_aud11_cierre_alimenta_boletin_canonico_y_get_pdf_no_muta(self):
        cid, cs, snap = self._crear_y_iniciar(politica_aprobacion='coordinador_o_docente')
        prop = self.c_doc.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Evaluación final'},
            format='json',
        ).data['proposal']
        self.c_doc.post(
            f"/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )
        self.c_coord.post(f'/api/consejo-evaluacion/consejos/{cid}/cerrar/', {}, format='json')

        # AUD-11: GET ?formato=pdf antes de POST /acta/ NO muta -> 409 ACTA_NO_GENERADA
        r_get_before = self.c_doc.get(f'/api/consejo-evaluacion/consejos/{cid}/acta/?formato=pdf')
        self.assertEqual(r_get_before.status_code, 409)
        self.assertEqual(r_get_before.data['codigo'], 'ACTA_NO_GENERADA')

        # AUD-03: BoletinView canónico (/api/academico/boletin/) refleja la nota ajustada 10.00
        r_bol = self.c_coord.get(f'/api/academico/boletin/?alumno_id={self.alumno.id}&lapso_id={self.lapso_1.id}')
        self.assertEqual(r_bol.status_code, 200)
        self.assertEqual(Decimal(str(r_bol.data['materias'][0]['definitiva'])), Decimal('10.00'))
        self.assertTrue(r_bol.data['materias'][0]['aprobado'])

    def test_aud06_y_aud07_scoping_creacion_y_docente_otro_periodo_sin_acceso(self):
        cfg = self.c_coord.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_1.id),
            format='json',
        ).data

        # AUD-06: período de sede_2 con sede_1 -> rechazado 400
        r_bad_per = self.c_coord.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': self.sede_1.id, 'periodo': self.periodo_2.id, 'grado': self.grado_2.id, 'lapso': self.lapso_2.id, 'configuracion': cfg['id']},
            format='json',
        )
        self.assertEqual(r_bad_per.status_code, 400)

        # AUD-06: grado de periodo_1_viejo con periodo_1 -> rechazado 400
        r_bad_grado = self.c_coord.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': self.sede_1.id, 'periodo': self.periodo_1.id, 'grado': self.grado_1_viejo.id, 'lapso': self.lapso_1.id, 'configuracion': cfg['id']},
            format='json',
        )
        self.assertEqual(r_bad_grado.status_code, 400)

        # AUD-07: docente de "5to Año A" en periodo 2024-2025 NO ve el consejo de "5to Año A" del periodo 2025-2026
        cid, _, _ = self._crear_y_iniciar()
        r_otro = self.c_doc_otro.get(f'/api/consejo-evaluacion/consejos/{cid}/')
        self.assertEqual(r_otro.status_code, 404)
        self.assertEqual(len(self.c_doc_otro.get('/api/consejo-evaluacion/consejos/').data), 0)

    def test_sign01_reapertura_bloqueada_si_cierre_lapso_activo_y_revoca_publicado(self):
        from academico.models import CierreLapso
        from academico.services import construir_snapshot_cierre

        cid, cs, snap = self._crear_y_iniciar(
            politica_aprobacion='coordinador_o_docente',
            permitir_reapertura=True,
        )
        prop = self.c_doc.post(
            f'/api/consejo-evaluacion/consejos/{cid}/propuestas/',
            {'snapshot_id': snap.id, 'nota_propuesta': '10.00', 'fundamento_academico': 'Ajuste evaluado'},
            format='json',
        ).data['proposal']
        self.c_doc.post(
            f"/api/consejo-evaluacion/consejos/{cid}/propuestas/{prop['id']}/decidir/",
            {'decision': 'aprobada'},
            format='json',
        )
        self.c_coord.post(f'/api/consejo-evaluacion/consejos/{cid}/cerrar/', {}, format='json')

        # Cerrar el lapso generando snapshot de CierreLapso con la nota ajustada (10.00)
        self.lapso_1.activo = False
        self.lapso_1.save(update_fields=['activo'])
        cierre_lapso = CierreLapso.objects.create(
            lapso=self.lapso_1,
            version=1,
            checklist={'puede_cerrar': True},
            snapshot=construir_snapshot_cierre(self.lapso_1),
            cerrado_por=self.superuser,
        )
        bol_snap = cierre_lapso.snapshot['boletines'][str(self.alumno.id)]
        self.assertEqual(Decimal(str(bol_snap['materias'][0]['definitiva'])), Decimal('10.00'))

        # SIGN-01: Mientras CierreLapso esté activo, reabrir el consejo queda bloqueado (409)
        r_blocked = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/reabrir/',
            {'motivo': 'Intento con lapso cerrado'},
            format='json',
        )
        self.assertEqual(r_blocked.status_code, 409)
        self.assertEqual(r_blocked.data['codigo'], 'LAPSO_CERRADO_BLOQUEA_REAPERTURA')

        # Al reabrir primero el lapso, la reapertura del consejo sí procede y revoca publicado=False
        from django.utils import timezone
        cierre_lapso.reabierto_por = self.superuser
        cierre_lapso.reabierto_en = timezone.now()
        cierre_lapso.motivo_reapertura = 'Reapertura coordinada'
        cierre_lapso.save(update_fields=['reabierto_por', 'reabierto_en', 'motivo_reapertura'])
        self.lapso_1.activo = True
        self.lapso_1.save(update_fields=['activo'])

        r_ok = self.c_coord.post(
            f'/api/consejo-evaluacion/consejos/{cid}/reabrir/',
            {'motivo': 'Corrección tras reapertura de lapso'},
            format='json',
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertFalse(GradeAdjustment.objects.get(snapshot=snap).publicado)
        # BoletinView vuelve consistentemente a sin definitiva cerrada (lapso activo)
        r_bol = self.c_coord.get(f'/api/academico/boletin/?alumno_id={self.alumno.id}&lapso_id={self.lapso_1.id}')
        self.assertEqual(r_bol.status_code, 200)
        self.assertIsNone(r_bol.data['materias'][0]['definitiva'])
