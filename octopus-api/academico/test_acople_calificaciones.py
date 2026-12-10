"""Pruebas de caracterización y contrato del acople de calificaciones admin-docente.

Fase 0 fija la línea base de ambos motores (legacy y plan), la consistencia con
boletines y rendimiento, y la trazabilidad de actor real en HistoricalRecords.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()

from multisede.models import PermisoSede, Sede
from secretaria.models import Alumno, Representante

from .models import (
    BloqueEvaluacion,
    ConfiguracionCalificacion,
    Docente,
    GradoSeccion,
    ItemEvaluacion,
    Lapso,
    Materia,
    Nota,
    NotaItemEvaluacion,
    PeriodoEscolar,
    PlanEvaluacion,
)


def _crear_usuario(username, rol, first_name='', last_name=''):
    user = User.objects.create_user(
        username=username,
        password='Password123!',
        first_name=first_name or username.title(),
        last_name=last_name or 'Prueba',
    )
    user.perfil.rol = rol
    user.perfil.esta_activo = True
    user.perfil.save(update_fields=['rol', 'esta_activo'])
    return user


class AcopleCalificacionesBase(TestCase):
    """Fixtures compartidas: 2 sedes, materia legacy, materia plan, docente dueño,
    docente ajeno, secretaría en sede, secretaría fuera de sede y director."""

    GRADO = '1er Grado A'

    def setUp(self):
        self.sede_a = Sede.objects.create(nombre='Sede A', activa=True)
        self.sede_b = Sede.objects.create(nombre='Sede B', activa=True)

        self.periodo_a = PeriodoEscolar.objects.create(
            nombre='2026-2027', sede=self.sede_a,
            fecha_inicio=date(2026, 9, 1), fecha_fin=date(2027, 7, 31),
        )
        self.seccion_a = GradoSeccion.objects.create(
            nombre=self.GRADO, codigo='1G-A', periodo=self.periodo_a,
        )
        self.lapso_a = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2026-2027', periodo=self.periodo_a,
            fecha_inicio=date(2026, 9, 1), fecha_fin=date(2026, 12, 15), activo=True,
        )

        self.docente = _crear_usuario('docente_dueno', 'docente', 'Ana', 'Pérez')
        self.docente_ajeno = _crear_usuario('docente_ajeno', 'docente', 'Luis', 'Gómez')
        self.secretaria = _crear_usuario('secretaria_a', 'secretaria', 'María', 'Secretaria')
        self.secretaria_b = _crear_usuario('secretaria_b', 'secretaria', 'Carla', 'OtraSede')
        self.director = _crear_usuario('director_a', 'director', 'Carlos', 'Director')

        for u, sede, rol in (
            (self.docente, self.sede_a, 'docente'),
            (self.docente_ajeno, self.sede_a, 'docente'),
            (self.secretaria, self.sede_a, 'secretaria'),
            (self.secretaria_b, self.sede_b, 'secretaria'),
            (self.director, self.sede_a, 'director'),
        ):
            PermisoSede.objects.create(user=u, sede=sede, rol=rol, activo=True)

        Docente.objects.create(user=self.docente, sede=self.sede_a)
        Docente.objects.create(user=self.docente_ajeno, sede=self.sede_a)

        rep = Representante.objects.create(
            cedula='V-ACOPLE-1', nombre='Pedro', apellido='Rep',
            telefono='04141112233', correo='rep_acople@example.com',
            direccion='Calle 1',
        )
        self.alumno_a = Alumno.objects.create(
            representante=rep, cedula_escolar='ACOPLE-A1',
            nombre='Sofía', apellido='Alumna',
            fecha_nacimiento=date(2015, 5, 10),
            grado_seccion=self.GRADO, sede=self.sede_a,
        )
        self.alumno_otra_seccion = Alumno.objects.create(
            representante=rep, cedula_escolar='ACOPLE-A2',
            nombre='Diego', apellido='OtraSeccion',
            fecha_nacimiento=date(2014, 5, 10),
            grado_seccion='2do Grado A', sede=self.sede_a,
        )

        # Materia legacy
        self.materia_legacy = Materia.objects.create(
            nombre='Historia', grado_seccion=self.GRADO, grado=self.seccion_a,
            periodo=self.periodo_a, sede=self.sede_a, docente=self.docente,
            tipo_evaluacion='numerica',
        )
        self.config_legacy = ConfiguracionCalificacion.objects.create(
            materia=self.materia_legacy, lapso=self.lapso_a,
            motor='legacy', evaluaciones_esperadas=4,
        )

        # Materia con plan numérico
        self.materia_plan = Materia.objects.create(
            nombre='Matemática', grado_seccion=self.GRADO, grado=self.seccion_a,
            periodo=self.periodo_a, sede=self.sede_a, docente=self.docente,
            tipo_evaluacion='numerica',
        )
        self.config_plan = ConfiguracionCalificacion.objects.create(
            materia=self.materia_plan, lapso=self.lapso_a,
            motor='plan',
        )
        self.plan = PlanEvaluacion.objects.create(
            materia=self.materia_plan, lapso=self.lapso_a,
        )
        self.bloque = BloqueEvaluacion.objects.create(
            plan=self.plan, nombre='Contenido', modo='puntos', total_puntos=Decimal('20.00'), orden=1,
        )
        self.item_1 = ItemEvaluacion.objects.create(
            bloque=self.bloque, nombre='Examen 1', valor_maximo=Decimal('10.00'), orden=1,
        )
        self.item_2 = ItemEvaluacion.objects.create(
            bloque=self.bloque, nombre='Examen 2', valor_maximo=Decimal('10.00'), orden=2,
        )

        self.client = APIClient()

    def autenticar(self, user):
        self.client.force_authenticate(user=user)


class Fase0CaracterizacionTests(AcopleCalificacionesBase):
    """Fija el comportamiento actual de ambos motores y sus consumidores."""

    def test_legacy_docente_guarda_y_secretaria_consulta(self):
        self.autenticar(self.docente)
        resp = self.client.post('/api/academico/notas/', {
            'materia_id': self.materia_legacy.id,
            'lapso_id': self.lapso_a.id,
            'notas': [{
                'alumno_id': self.alumno_a.id,
                'evaluacion_1': 16,
                'evaluacion_2': 18,
                'observaciones': 'Buen desempeño',
            }],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)

        self.autenticar(self.secretaria)
        consulta = self.client.get('/api/academico/notas/', {
            'materia_id': self.materia_legacy.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(consulta.status_code, 200, consulta.content)
        filas = consulta.json()
        self.assertEqual(len(filas), 1)
        self.assertEqual(Decimal(str(filas[0]['evaluacion_1'])), Decimal('16.00'))
        self.assertEqual(Decimal(str(filas[0]['resultado']['valor_provisional'])), Decimal('17.00'))

    def test_plan_docente_guarda_y_boletin_rendimiento_consistentes(self):
        self.autenticar(self.docente)
        resp = self.client.post('/api/academico/docente/plan-evaluacion/notas/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'notas': [
                {'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8},
                {'item_id': self.item_2.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 9},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)

        # Cerrar lapso para obtener definitiva en boletín
        self.lapso_a.activo = False
        self.lapso_a.save(update_fields=['activo'])

        self.autenticar(self.secretaria)
        boletin = self.client.get('/api/academico/boletin/', {
            'alumno_id': self.alumno_a.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(boletin.status_code, 200, boletin.content)
        materias_boletin = {m['materia_id']: m for m in boletin.json().get('materias', [])}
        self.assertIn(self.materia_plan.id, materias_boletin)
        self.assertEqual(
            Decimal(str(materias_boletin[self.materia_plan.id]['definitiva'])),
            Decimal('17.00'),
        )

        self.autenticar(self.director)
        rendimiento = self.client.get(f'/api/academico/rendimiento/alumno/{self.alumno_a.id}/')
        self.assertEqual(rendimiento.status_code, 200, rendimiento.content)


class Fase1Y2ApiCanonicaYAuditoriaTests(AcopleCalificacionesBase):
    """Cubre todos los casos obligatorios de backend de las Fases 1 y 2."""

    def test_contexto_devuelve_contrato_esperado_para_docente_y_secretaria(self):
        self.autenticar(self.secretaria)
        resp = self.client.get('/api/academico/calificaciones/contexto/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertEqual(data['motor_activo'], 'plan')
        self.assertTrue(data['puede_consultar'])
        self.assertTrue(data['puede_editar'])
        self.assertFalse(data['puede_editar_plan'])
        self.assertTrue(data['requiere_motivo_asistencia'])
        self.assertEqual(data['materia']['docente']['id'], self.docente.id)
        self.assertEqual(data['estructura']['tipo'], 'plan')
        self.assertEqual(len(data['estructura']['bloques']), 1)

        self.autenticar(self.docente)
        resp_doc = self.client.get('/api/academico/calificaciones/contexto/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(resp_doc.status_code, 200, resp_doc.content)
        data_doc = resp_doc.json()
        self.assertTrue(data_doc['puede_editar'])
        self.assertTrue(data_doc['puede_editar_plan'])
        self.assertFalse(data_doc['requiere_motivo_asistencia'])

    def test_docente_guarda_y_secretaria_consulta_en_plan(self):
        self.autenticar(self.docente)
        ctx = self.client.get('/api/academico/calificaciones/contexto/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        }).json()

        resp = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'version_esperada': ctx['version'],
            'cambios': [
                {'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 7.5},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()['version'], ctx['version'] + 1)

        self.autenticar(self.secretaria)
        consulta = self.client.get('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(consulta.status_code, 200, consulta.content)
        alumnos = consulta.json()['alumnos']
        self.assertEqual(len(alumnos), 1)
        self.assertEqual(Decimal(alumnos[0]['valores'][str(self.item_1.id)]), Decimal('7.50'))

    def test_secretaria_guarda_con_motivo_y_docente_ve_cambio_e_historial(self):
        self.autenticar(self.secretaria)
        ctx = self.client.get('/api/academico/calificaciones/contexto/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        }).json()

        # Sin motivo -> 400
        sin_motivo = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'version_esperada': ctx['version'],
            'cambios': [
                {'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 9},
            ],
        }, format='json')
        self.assertEqual(sin_motivo.status_code, 400, sin_motivo.content)
        self.assertEqual(sin_motivo.json()['codigo'], 'MOTIVO_ASISTENCIA_REQUERIDO')

        # Con motivo -> 200
        con_motivo = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'version_esperada': ctx['version'],
            'motivo_asistencia': 'Carga asistida solicitada por el docente',
            'cambios': [
                {'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 9},
                {'item_id': self.item_2.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8},
            ],
        }, format='json')
        self.assertEqual(con_motivo.status_code, 200, con_motivo.content)
        interv = con_motivo.json()['intervencion']
        self.assertEqual(interv['actor']['id'], self.secretaria.id)
        self.assertEqual(interv['docente_responsable']['id'], self.docente.id)
        self.assertEqual(interv['origen'], 'panel_administrativo')
        self.assertIn('Secretaría', interv['descripcion_asistencia'])
        self.assertIn('Ana Pérez', interv['descripcion_asistencia'])

        # Verificar que HistoricalRecords registró history_user = secretaria
        hist_item = NotaItemEvaluacion.history.filter(
            item=self.item_1, alumno=self.alumno_a
        ).order_by('-history_date').first()
        self.assertIsNotNone(hist_item)
        self.assertEqual(hist_item.history_user_id, self.secretaria.id)

        # Docente consulta calificaciones e historial
        self.autenticar(self.docente)
        consulta = self.client.get('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        }).json()
        self.assertEqual(Decimal(consulta['alumnos'][0]['valores'][str(self.item_1.id)]), Decimal('9.00'))
        self.assertEqual(Decimal(str(consulta['alumnos'][0]['resultado']['valor_provisional'])), Decimal('17.00'))

        historial = self.client.get('/api/academico/calificaciones/historial/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'alumno_id': self.alumno_a.id,
        })
        self.assertEqual(historial.status_code, 200, historial.content)
        hdata = historial.json()
        self.assertEqual(len(hdata['intervenciones']), 1)
        self.assertEqual(hdata['intervenciones'][0]['actor']['id'], self.secretaria.id)
        self.assertEqual(hdata['intervenciones'][0]['docente_responsable']['id'], self.docente.id)
        self.assertGreaterEqual(len(hdata['cambios']), 2)
        self.assertEqual(hdata['cambios'][0]['actor']['id'], self.secretaria.id)

    def test_docente_ajeno_recibe_403(self):
        self.autenticar(self.docente_ajeno)
        for url in (
            '/api/academico/calificaciones/contexto/',
            '/api/academico/calificaciones/',
            '/api/academico/calificaciones/historial/',
        ):
            resp = self.client.get(url, {
                'materia_id': self.materia_plan.id,
                'lapso_id': self.lapso_a.id,
            })
            self.assertEqual(resp.status_code, 403, f'{url}: {resp.content}')

    def test_secretaria_fuera_de_sede_recibe_404(self):
        self.autenticar(self.secretaria_b)
        resp_get = self.client.get('/api/academico/calificaciones/contexto/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(resp_get.status_code, 404, resp_get.content)

        resp_post = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'motivo_asistencia': 'Intento cross-sede',
            'cambios': [],
        }, format='json')
        self.assertEqual(resp_post.status_code, 404, resp_post.content)

    def test_secretaria_no_puede_modificar_estructura_plan(self):
        self.autenticar(self.secretaria)
        get_resp = self.client.get('/api/academico/docente/plan-evaluacion/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(get_resp.status_code, 200, get_resp.content)

        patch_resp = self.client.patch(
            f'/api/academico/docente/plan-evaluacion/?materia_id={self.materia_plan.id}&lapso_id={self.lapso_a.id}',
            {'expected_version': self.plan.version, 'bloques': []},
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 403, patch_resp.content)

    def test_rechaza_payload_motor_incompatible_y_conflicto_motor(self):
        self.autenticar(self.docente)
        # Materia plan rechaza motor legacy -> 409 MOTOR_CONFLICT
        r1 = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'legacy',
            'cambios': [{'alumno_id': self.alumno_a.id, 'evaluacion_1': 15}],
        }, format='json')
        self.assertEqual(r1.status_code, 409, r1.content)
        self.assertEqual(r1.json()['codigo'], 'MOTOR_CONFLICT')

        # Materia legacy rechaza payload por ítems -> 400 PAYLOAD_MOTOR_INCOMPATIBLE
        r2 = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_legacy.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'legacy',
            'cambios': [{'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8}],
        }, format='json')
        self.assertEqual(r2.status_code, 400, r2.content)
        self.assertEqual(r2.json()['codigo'], 'PAYLOAD_MOTOR_INCOMPATIBLE')

        # Materia plan rechaza payload legacy con motor_esperado='plan' -> 400
        r3 = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'cambios': [{'alumno_id': self.alumno_a.id, 'evaluacion_1': 15}],
        }, format='json')
        self.assertEqual(r3.status_code, 400, r3.content)
        self.assertEqual(r3.json()['codigo'], 'PAYLOAD_MOTOR_INCOMPATIBLE')

    def test_conflicto_version_concurrente_devuelve_409(self):
        self.autenticar(self.docente)
        version_inicial = self.config_plan.version
        r_ok = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'version_esperada': version_inicial,
            'cambios': [{'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8}],
        }, format='json')
        self.assertEqual(r_ok.status_code, 200, r_ok.content)

        # Secretaría intenta guardar con la versión obsoleta
        self.autenticar(self.secretaria)
        r_conflict = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'version_esperada': version_inicial,
            'motivo_asistencia': 'Edición concurrente',
            'cambios': [{'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 5}],
        }, format='json')
        self.assertEqual(r_conflict.status_code, 409, r_conflict.content)
        self.assertEqual(r_conflict.json()['codigo'], 'VERSION_CONFLICT')
        # Verificar que no sobrescribió el valor guardado
        self.assertEqual(
            NotaItemEvaluacion.objects.get(item=self.item_1, alumno=self.alumno_a).valor_numerico,
            Decimal('8.00'),
        )

    def test_lapso_cerrado_bloquea_ambos_portales(self):
        self.lapso_a.activo = False
        self.lapso_a.save(update_fields=['activo'])

        for usuario, motivo in ((self.docente, ''), (self.secretaria, 'Intento en cierre')):
            self.autenticar(usuario)
            resp = self.client.post('/api/academico/calificaciones/', {
                'materia_id': self.materia_plan.id,
                'lapso_id': self.lapso_a.id,
                'motor_esperado': 'plan',
                'motivo_asistencia': motivo,
                'cambios': [{'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8}],
            }, format='json')
            self.assertEqual(resp.status_code, 409, resp.content)
            self.assertEqual(resp.json()['codigo'], 'LAPSO_CERRADO')

    def test_alumno_otra_seccion_e_item_otro_plan_y_atomicidad(self):
        otra_materia = Materia.objects.create(
            nombre='Física', grado_seccion=self.GRADO, grado=self.seccion_a,
            periodo=self.periodo_a, sede=self.sede_a, docente=self.docente,
            tipo_evaluacion='numerica',
        )
        otro_plan = PlanEvaluacion.objects.create(materia=otra_materia, lapso=self.lapso_a)
        otro_bloque = BloqueEvaluacion.objects.create(
            plan=otro_plan, nombre='Lab', modo='puntos', total_puntos=Decimal('20.00'),
        )
        otro_item = ItemEvaluacion.objects.create(
            bloque=otro_bloque, nombre='Práctica 1', valor_maximo=Decimal('20.00'),
        )

        self.autenticar(self.docente)
        # Lote con 1 celda válida y 1 celda inválida (alumno otra sección) -> rollback completo
        r_alu = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'cambios': [
                {'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8},
                {'item_id': self.item_2.id, 'alumno_id': self.alumno_otra_seccion.id, 'valor_numerico': 8},
            ],
        }, format='json')
        self.assertEqual(r_alu.status_code, 400, r_alu.content)
        self.assertFalse(NotaItemEvaluacion.objects.filter(alumno=self.alumno_a).exists())

        # Lote con 1 celda válida y 1 ítem de otro plan -> rollback completo
        r_item = self.client.post('/api/academico/calificaciones/', {
            'materia_id': self.materia_plan.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'cambios': [
                {'item_id': self.item_1.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8},
                {'item_id': otro_item.id, 'alumno_id': self.alumno_a.id, 'valor_numerico': 8},
            ],
        }, format='json')
        self.assertEqual(r_item.status_code, 400, r_item.content)
        self.assertFalse(NotaItemEvaluacion.objects.filter(alumno=self.alumno_a).exists())

    def test_materia_literal_sin_plan_usa_motor_plan_y_admin_puede_cargar_letras(self):
        materia_literal = Materia.objects.create(
            nombre='Educación Física',
            grado_seccion=self.GRADO,
            grado=self.seccion_a,
            periodo=self.periodo_a,
            sede=self.sede_a,
            docente=self.docente,
            tipo_evaluacion='literal',
            activa=True,
        )
        self.autenticar(self.director)
        ctx_sin_plan = self.client.get('/api/academico/calificaciones/contexto/', {
            'materia_id': materia_literal.id,
            'lapso_id': self.lapso_a.id,
        })
        self.assertEqual(ctx_sin_plan.status_code, 200, ctx_sin_plan.content)
        self.assertEqual(ctx_sin_plan.json()['motor_activo'], 'plan')
        self.assertTrue(ctx_sin_plan.json()['puede_editar_plan'])

        plan = PlanEvaluacion.objects.create(materia=materia_literal, lapso=self.lapso_a)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Desempeño', orden=0)
        item = ItemEvaluacion.objects.create(bloque=bloque, nombre='Práctica 1', orden=0)

        resp = self.client.post('/api/academico/calificaciones/', {
            'materia_id': materia_literal.id,
            'lapso_id': self.lapso_a.id,
            'motor_esperado': 'plan',
            'version_esperada': 0,
            'motivo_asistencia': 'Carga administrativa de notas literales',
            'cambios': [
                {'item_id': item.id, 'alumno_id': self.alumno_a.id, 'valor_letra': 'A', 'valor_numerico': None},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(
            NotaItemEvaluacion.objects.get(item=item, alumno=self.alumno_a).valor_letra,
            'A',
        )
