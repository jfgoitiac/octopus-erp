"""Contrato del motor canónico de calificaciones (Fase 1).

Estas pruebas no ejercen superficies HTTP: fijan primero las reglas de dominio
que deben compartir panel, portal, boletín, rendimiento, alertas y PDF.
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.core.management import call_command, CommandError
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()

from authentication.models import PerfilUsuario
from common.periodo import periodo_escolar_activo
from secretaria.models import Alumno, Representante

from .calificaciones import (
    calcular_calificacion,
    calcular_calificaciones_seccion,
    resolver_fuente,
    validar_configuracion,
)
from .models import (
    BloqueEvaluacion,
    ConfiguracionCalificacion,
    ItemEvaluacion,
    Lapso,
    Materia,
    Nota,
    NotaItemEvaluacion,
    ObservacionCalificacion,
    PlanEvaluacion,
)


class CalificacionesBase(TestCase):
    def setUp(self):
        representante = Representante.objects.create(
            cedula='V-CANONICO-1', nombre='María', apellido='Pérez',
            telefono='04141234567', correo='canonico@example.com',
            direccion='Dirección de prueba',
        )
        self.alumno = Alumno.objects.create(
            representante=representante,
            cedula_escolar='CANONICO-1', nombre='Ana', apellido='Alumna',
            fecha_nacimiento=date(2015, 3, 10), grado_seccion='1er Grado A',
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2026-2027',
            fecha_inicio=date(2026, 9, 1), fecha_fin=date(2026, 12, 15),
            activo=True,
        )

    def materia(self, nombre='Matemática', tipo='numerica'):
        return Materia.objects.create(
            nombre=nombre, grado_seccion='1er Grado A', tipo_evaluacion=tipo,
        )

    def configurar(self, materia, motor, esperadas=4):
        return ConfiguracionCalificacion.objects.create(
            materia=materia, lapso=self.lapso, motor=motor,
            evaluaciones_esperadas=esperadas,
        )

    def plan_numerico(self, materia, modo='puntos', peso=Decimal('20')):
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(
            plan=plan, nombre='Contenido', modo=modo, total_puntos=peso,
        )
        item_1 = ItemEvaluacion.objects.create(
            bloque=bloque, nombre='Evaluación 1', valor_maximo=Decimal('10'), orden=1,
        )
        item_2 = ItemEvaluacion.objects.create(
            bloque=bloque, nombre='Evaluación 2', valor_maximo=Decimal('10'), orden=2,
        )
        return plan, bloque, item_1, item_2


class CalificacionLegacyTests(CalificacionesBase):
    def test_legacy_parcial_es_provisional_no_definitiva(self):
        materia = self.materia()
        self.configurar(materia, 'legacy')
        Nota.objects.create(
            alumno=self.alumno, materia=materia, lapso=self.lapso,
            evaluacion_1=Decimal('12'), observaciones='Debe reforzar lectura.',
        )

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        self.assertEqual(resultado['fuente'], 'legacy')
        self.assertEqual(resultado['estado'], 'en_progreso')
        self.assertEqual(resultado['progreso'], {
            'evaluados': 1, 'esperados': 4, 'porcentaje': 25.0,
        })
        self.assertEqual(resultado['valor_provisional'], Decimal('12.00'))
        self.assertIsNone(resultado['definitiva'])
        self.assertIsNone(resultado['aprobado'])

    def test_legacy_completo_solo_es_definitivo_con_lapso_cerrado(self):
        materia = self.materia()
        self.configurar(materia, 'legacy')
        Nota.objects.create(
            alumno=self.alumno, materia=materia, lapso=self.lapso,
            evaluacion_1=10, evaluacion_2=12, evaluacion_3=14, evaluacion_4=16,
        )

        abierto = calcular_calificacion(self.alumno, materia, self.lapso)
        self.assertEqual(abierto['estado'], 'completo')
        self.assertEqual(abierto['valor_provisional'], Decimal('13.00'))
        self.assertIsNone(abierto['definitiva'])

        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        cerrado = calcular_calificacion(self.alumno, materia, self.lapso)
        self.assertEqual(cerrado['estado'], 'cerrado')
        self.assertEqual(cerrado['definitiva'], Decimal('13.00'))
        self.assertTrue(cerrado['aprobado'])


class CalificacionPlanNumericoTests(CalificacionesBase):
    def test_periodo_activo_reconoce_instalacion_solo_plan(self):
        materia = self.materia()
        self.configurar(materia, 'plan')
        PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)

        self.assertEqual(periodo_escolar_activo(), '2026-2027')

    def test_plan_vacio_no_desplaza_legacy_sin_activacion_explicita(self):
        materia = self.materia()
        PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        Nota.objects.create(
            alumno=self.alumno, materia=materia, lapso=self.lapso, evaluacion_1=15,
        )

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        self.assertIsNone(resolver_fuente(materia, self.lapso))
        self.assertIsNone(resultado['fuente'])
        self.assertEqual(resultado['estado'], 'sin_configuracion')
        self.assertIn('fuente_sin_resolver', resultado['inconsistencias'])

    def test_plan_parcial_no_publica_cero_ni_definitiva(self):
        materia = self.materia()
        self.configurar(materia, 'plan')
        _, _, item_1, _ = self.plan_numerico(materia)
        NotaItemEvaluacion.objects.create(
            item=item_1, alumno=self.alumno, valor_numerico=Decimal('8'),
        )

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        self.assertEqual(resultado['estado'], 'en_progreso')
        self.assertEqual(resultado['progreso']['porcentaje'], 50.0)
        self.assertEqual(resultado['valor_provisional'], Decimal('8.00'))
        self.assertIsNone(resultado['definitiva'])
        self.assertIsNone(resultado['aprobado'])

    def test_bloque_promedio_normaliza_por_maximo_del_item(self):
        materia = self.materia()
        self.configurar(materia, 'plan')
        _, bloque, item_1, item_2 = self.plan_numerico(materia, modo='promedio')
        bloque.total_puntos = 20
        bloque.save(update_fields=['total_puntos'])
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=8)
        NotaItemEvaluacion.objects.create(item=item_2, alumno=self.alumno, valor_numerico=10)

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        self.assertEqual(resultado['valor_provisional'], Decimal('18.00'))

    def test_plan_completo_respeta_escala_20_y_cierre(self):
        materia = self.materia()
        self.configurar(materia, 'plan')
        _, _, item_1, item_2 = self.plan_numerico(materia)
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=8)
        NotaItemEvaluacion.objects.create(item=item_2, alumno=self.alumno, valor_numerico=10)

        abierto = calcular_calificacion(self.alumno, materia, self.lapso)
        self.assertEqual(abierto['estado'], 'completo')
        self.assertEqual(abierto['valor_provisional'], Decimal('18.00'))
        self.assertIsNone(abierto['definitiva'])

        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        cerrado = calcular_calificacion(self.alumno, materia, self.lapso)
        self.assertEqual(cerrado['definitiva'], Decimal('18.00'))
        self.assertTrue(cerrado['aprobado'])

    def test_configuracion_detecta_presupuesto_superior_a_20(self):
        materia = self.materia()
        self.configurar(materia, 'plan')
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(
            plan=plan, nombre='Exceso', modo='puntos', total_puntos=21,
        )
        ItemEvaluacion.objects.create(bloque=bloque, nombre='Exceso', valor_maximo=21)

        self.assertIn('presupuesto_supera_20', validar_configuracion(materia, self.lapso))


class CalificacionLiteralTests(CalificacionesBase):
    def test_empate_literal_elige_resultado_conservador_y_aprueba_a_b(self):
        materia = self.materia('Arte', 'literal')
        self.configurar(materia, 'plan')
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(plan=plan, nombre='Rasgos', modo='promedio')
        item_a = ItemEvaluacion.objects.create(bloque=bloque, nombre='Creatividad', orden=1)
        item_b = ItemEvaluacion.objects.create(bloque=bloque, nombre='Técnica', orden=2)
        NotaItemEvaluacion.objects.create(item=item_a, alumno=self.alumno, valor_letra='A')
        NotaItemEvaluacion.objects.create(item=item_b, alumno=self.alumno, valor_letra='B')

        abierto = calcular_calificacion(self.alumno, materia, self.lapso)
        self.assertEqual(abierto['valor_literal_provisional'], 'B')
        self.assertIsNone(abierto['aprobado'])

        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        cerrado = calcular_calificacion(self.alumno, materia, self.lapso)
        self.assertEqual(cerrado['definitiva_literal'], 'B')
        self.assertTrue(cerrado['aprobado'])


class AutoridadYConsistenciaTests(CalificacionesBase):
    def test_coexistencia_respeta_fuente_explicita(self):
        materia = self.materia()
        self.configurar(materia, 'legacy')
        Nota.objects.create(
            alumno=self.alumno, materia=materia, lapso=self.lapso,
            evaluacion_1=11, evaluacion_2=11, evaluacion_3=11, evaluacion_4=11,
        )
        _, _, item_1, _ = self.plan_numerico(materia)
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=19)

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        self.assertEqual(resultado['fuente'], 'legacy')
        self.assertEqual(resultado['valor_provisional'], Decimal('11.00'))
        self.assertIn('coexistencia_legacy_plan', resultado['inconsistencias'])

    def test_observacion_canonica_preserva_texto_legacy(self):
        materia = self.materia()
        observacion = ObservacionCalificacion.objects.create(
            alumno=self.alumno, materia=materia, lapso=self.lapso,
            texto='Observación que no debe perderse.', origen='legacy',
        )
        self.assertEqual(
            ObservacionCalificacion.objects.get(pk=observacion.pk).texto,
            'Observación que no debe perderse.',
        )

    def test_plan_sombra_no_aporta_a_otra_materia(self):
        destino = self.materia('Matemática')
        aportante = self.materia('EREC')
        aportante.aporta_a_todas_las_materias = True
        aportante.save(update_fields=['aporta_a_todas_las_materias'])
        self.configurar(destino, 'plan')
        self.configurar(aportante, 'legacy')
        _, _, item_destino, _ = self.plan_numerico(destino)
        _, _, item_aporte, _ = self.plan_numerico(aportante)
        NotaItemEvaluacion.objects.create(item=item_destino, alumno=self.alumno, valor_numerico=8)
        NotaItemEvaluacion.objects.create(item=item_aporte, alumno=self.alumno, valor_numerico=10)

        resultado = calcular_calificacion(self.alumno, destino, self.lapso)

        self.assertEqual(resultado['valor_provisional'], Decimal('8.00'))
        self.assertEqual(resultado['aportes_externos'], [])

    def test_comando_reconcilia_coexistencia_de_forma_explicita(self):
        materia = self.materia()
        config = self.configurar(materia, None)
        Nota.objects.create(alumno=self.alumno, materia=materia, lapso=self.lapso, evaluacion_1=12)
        self.plan_numerico(materia)

        call_command(
            'reconciliar_calificaciones', materia=materia.id, lapso=self.lapso.id, motor='legacy',
        )

        config.refresh_from_db()
        self.assertEqual(config.motor, 'legacy')
        self.assertEqual(config.origen, 'reconciliacion_manual')

    def test_comando_no_activa_plan_invalido(self):
        materia = self.materia()
        config = self.configurar(materia, None)
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(
            plan=plan, nombre='Promedio inválido', modo='promedio', total_puntos=20,
        )
        ItemEvaluacion.objects.create(bloque=bloque, nombre='Sin máximo')

        with self.assertRaises(CommandError):
            call_command(
                'reconciliar_calificaciones', materia=materia.id,
                lapso=self.lapso.id, motor='plan',
            )

        config.refresh_from_db()
        self.assertIsNone(config.motor)

    def test_seccion_y_resultado_individual_comparten_contrato(self):
        materia = self.materia()
        self.configurar(materia, 'legacy')
        Nota.objects.create(
            alumno=self.alumno, materia=materia, lapso=self.lapso,
            evaluacion_1=10, evaluacion_2=12, evaluacion_3=14, evaluacion_4=16,
        )
        individual = calcular_calificacion(self.alumno, materia, self.lapso)
        fila = calcular_calificaciones_seccion(materia, self.lapso)[0]

        for campo in (
            'fuente', 'tipo', 'estado', 'progreso', 'valor_provisional',
            'definitiva', 'aprobado', 'inconsistencias',
        ):
            self.assertEqual(fila[campo], individual[campo])

    def test_nota_item_rechaza_dos_fuentes_simultaneas(self):
        materia = self.materia()
        self.configurar(materia, 'plan')
        _, _, item_1, _ = self.plan_numerico(materia)
        with self.assertRaises(IntegrityError), transaction.atomic():
            NotaItemEvaluacion.objects.create(
                item=item_1, alumno=self.alumno,
                valor_numerico=10, valor_letra='A',
            )

class FuenteCalificacionAPITests(CalificacionesBase):
    def setUp(self):
        super().setUp()
        self.director = User.objects.create_user(username='dir_fuente', password='x')
        PerfilUsuario.objects.update_or_create(user=self.director, defaults={'rol': 'director'})
        self.director = User.objects.select_related('perfil').get(pk=self.director.pk)
        self.docente = User.objects.create_user(username='doc_fuente', password='x')
        PerfilUsuario.objects.update_or_create(user=self.docente, defaults={'rol': 'docente'})
        self.docente = User.objects.select_related('perfil').get(pk=self.docente.pk)
        self.secretaria = User.objects.create_user(username='sec_fuente', password='x')
        PerfilUsuario.objects.update_or_create(user=self.secretaria, defaults={'rol': 'secretaria'})
        self.secretaria = User.objects.select_related('perfil').get(pk=self.secretaria.pk)

        self.client_director = APIClient()
        self.client_director.force_authenticate(user=self.director)
        self.client_docente = APIClient()
        self.client_docente.force_authenticate(user=self.docente)
        self.client_secretaria = APIClient()
        self.client_secretaria.force_authenticate(user=self.secretaria)

    def test_admin_consulta_y_reconcilia_coexistencia_por_api(self):
        materia = self.materia('Biología')
        materia.docente = self.docente
        materia.save(update_fields=['docente'])
        self.configurar(materia, None)
        Nota.objects.create(alumno=self.alumno, materia=materia, lapso=self.lapso, evaluacion_1=14)
        _, _, item_1, _ = self.plan_numerico(materia)
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=8)

        # Listado de pendientes para administración
        res_lista = self.client_director.get(f'/api/academico/notas/fuente/?lapso_id={self.lapso.id}')
        self.assertEqual(res_lista.status_code, 200)
        self.assertEqual(len(res_lista.data['pendientes']), 1)
        pendiente = res_lista.data['pendientes'][0]
        self.assertTrue(pendiente['requiere_reconciliacion'])
        self.assertEqual(pendiente['legacy']['alumnos_con_notas'], 1)
        self.assertEqual(pendiente['plan']['notas_cargadas'], 1)

        # Docente puede consultar su materia pero no reconciliar ni listar todas
        res_doc_get = self.client_docente.get(
            f'/api/academico/notas/fuente/?materia_id={materia.id}&lapso_id={self.lapso.id}'
        )
        self.assertEqual(res_doc_get.status_code, 200)
        self.assertFalse(res_doc_get.data['puede_reconciliar'])
        self.assertEqual(self.client_docente.get('/api/academico/notas/fuente/').status_code, 403)
        self.assertEqual(
            self.client_docente.post(
                '/api/academico/notas/fuente/',
                {'materia_id': materia.id, 'lapso_id': self.lapso.id, 'motor': 'plan'},
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client_secretaria.post(
                '/api/academico/notas/fuente/',
                {'materia_id': materia.id, 'lapso_id': self.lapso.id, 'motor': 'plan'},
                format='json',
            ).status_code,
            403,
        )

        # Director activa 'plan' por API
        res_post = self.client_director.post(
            '/api/academico/notas/fuente/',
            {'materia_id': materia.id, 'lapso_id': self.lapso.id, 'motor': 'plan'},
            format='json',
        )
        self.assertEqual(res_post.status_code, 200)
        self.assertEqual(res_post.data['motor_activo'], 'plan')
        self.assertFalse(res_post.data['requiere_reconciliacion'])
        config = ConfiguracionCalificacion.objects.get(materia=materia, lapso=self.lapso)
        self.assertEqual(config.motor, 'plan')
        self.assertEqual(config.origen, 'reconciliacion_web')

        # Ya no aparece en pendientes
        res_lista_despues = self.client_director.get(f'/api/academico/notas/fuente/?lapso_id={self.lapso.id}')
        self.assertEqual(res_lista_despues.data['pendientes'], [])

    def test_crear_plan_con_nota_legacy_vacia_activa_plan_sin_coexistencia(self):
        materia = self.materia('Química')
        materia.docente = self.docente
        materia.save(update_fields=['docente'])
        # Fila vacía (placeholder sin evaluaciones ni observaciones)
        Nota.objects.create(alumno=self.alumno, materia=materia, lapso=self.lapso)

        payload = {
            'bloques': [{
                'nombre': 'Evaluaciones',
                'modo': 'puntos',
                'total_puntos': '20.00',
                'orden': 1,
                'items': [{'nombre': 'Examen 1', 'valor_maximo': '20.00', 'orden': 1}],
            }],
        }
        res = self.client_docente.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={materia.id}&lapso_id={self.lapso.id}',
            payload,
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        config = ConfiguracionCalificacion.objects.get(materia=materia, lapso=self.lapso)
        self.assertEqual(config.motor, 'plan')
        self.assertFalse(Nota.objects.filter(materia=materia, lapso=self.lapso).exists())

    def test_crear_plan_con_nota_legacy_real_mantiene_reconciliacion_pendiente(self):
        materia = self.materia('Física')
        materia.docente = self.docente
        materia.save(update_fields=['docente'])
        Nota.objects.create(alumno=self.alumno, materia=materia, lapso=self.lapso, evaluacion_1=15)

        payload = {
            'bloques': [{
                'nombre': 'Evaluaciones',
                'modo': 'puntos',
                'total_puntos': '20.00',
                'orden': 1,
                'items': [{'nombre': 'Examen 1', 'valor_maximo': '20.00', 'orden': 1}],
            }],
        }
        res = self.client_docente.post(
            f'/api/academico/docente/plan-evaluacion/?materia_id={materia.id}&lapso_id={self.lapso.id}',
            payload,
            format='json',
        )
        self.assertEqual(res.status_code, 201)
        config = ConfiguracionCalificacion.objects.get(materia=materia, lapso=self.lapso)
        self.assertIsNone(config.motor)
        self.assertTrue(Nota.objects.filter(materia=materia, lapso=self.lapso).exists())

    def test_activacion_masiva_repara_maximos_promedio_y_activa_planes_con_sobrepresupuesto(self):
        # Materia 1: bloque promedio sin valor_maximo (caso típico migrado)
        m_bio = self.materia('Biología')
        self.configurar(m_bio, None)
        Nota.objects.create(alumno=self.alumno, materia=m_bio, lapso=self.lapso, evaluacion_1=15)
        plan_bio = PlanEvaluacion.objects.create(materia=m_bio, lapso=self.lapso)
        bloque_bio = BloqueEvaluacion.objects.create(
            plan=plan_bio, nombre='Exámenes', modo='promedio', total_puntos=20,
        )
        item_bio = ItemEvaluacion.objects.create(bloque=bloque_bio, nombre='Parcial 1')

        # Materia 2: bloque promedio sin valor_maximo + presupuesto > 20
        m_qui = self.materia('Química')
        self.configurar(m_qui, None)
        Nota.objects.create(alumno=self.alumno, materia=m_qui, lapso=self.lapso, evaluacion_1=14)
        plan_qui = PlanEvaluacion.objects.create(materia=m_qui, lapso=self.lapso)
        b1 = BloqueEvaluacion.objects.create(plan=plan_qui, nombre='B1', modo='promedio', total_puntos=15)
        b2 = BloqueEvaluacion.objects.create(plan=plan_qui, nombre='B2', modo='promedio', total_puntos=10)
        ItemEvaluacion.objects.create(bloque=b1, nombre='Ev1')
        ItemEvaluacion.objects.create(bloque=b2, nombre='Ev2')

        res = self.client_director.post(
            '/api/academico/notas/fuente/',
            {'activar_todos': True, 'motor': 'plan', 'lapso_id': self.lapso.id},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['activadas'], 2)
        self.assertEqual(res.data['pendientes'], [])
        item_bio.refresh_from_db()
        self.assertEqual(item_bio.valor_maximo, Decimal('20.00'))
        self.assertEqual(
            ConfiguracionCalificacion.objects.get(materia=m_bio, lapso=self.lapso).motor, 'plan',
        )
        self.assertEqual(
            ConfiguracionCalificacion.objects.get(materia=m_qui, lapso=self.lapso).motor, 'plan',
        )


class AporteERECTests(CalificacionesBase):
    """Pruebas exhaustivas de la lógica de Educación Religiosa (aporta_a_todas_las_materias)."""

    def _crear_erec(self, *, modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'), activa=True):
        erec = self.materia('Educación Religiosa', 'numerica')
        erec.aporta_a_todas_las_materias = True
        erec.activa = activa
        erec.save(update_fields=['aporta_a_todas_las_materias', 'activa'])
        self.configurar(erec, 'plan')
        plan = PlanEvaluacion.objects.create(materia=erec, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(
            plan=plan, nombre='Aporte EREC', modo=modo, total_puntos=total_puntos,
        )
        item = ItemEvaluacion.objects.create(
            bloque=bloque, nombre='Evaluación EREC', valor_maximo=valor_maximo, orden=1,
        )
        return erec, plan, bloque, item

    def _crear_materia_destino(self, nombre='Matemática', total_puntos=Decimal('18.00'), tipo='numerica'):
        materia = self.materia(nombre, tipo)
        self.configurar(materia, 'plan')
        plan = PlanEvaluacion.objects.create(materia=materia, lapso=self.lapso)
        bloque = BloqueEvaluacion.objects.create(
            plan=plan, nombre='Contenido', modo='puntos',
            total_puntos=total_puntos if tipo == 'numerica' else None,
        )
        item = ItemEvaluacion.objects.create(
            bloque=bloque, nombre='Examen',
            valor_maximo=total_puntos if tipo == 'numerica' else None, orden=1,
        )
        return materia, plan, bloque, item

    def test_erec_modo_puntos_suma_a_materia_destino_y_cierra_definitiva(self):
        erec, _, _, item_erec = self._crear_erec(modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'))
        mate, _, _, item_mate = self._crear_materia_destino('Matemática', total_puntos=Decimal('18.00'))

        NotaItemEvaluacion.objects.create(item=item_mate, alumno=self.alumno, valor_numerico=Decimal('14.00'))
        NotaItemEvaluacion.objects.create(item=item_erec, alumno=self.alumno, valor_numerico=Decimal('1.50'))

        # Lapso abierto -> provisional = 14 + 1.5 = 15.5, progreso 2/2 (100%)
        abierto = calcular_calificacion(self.alumno, mate, self.lapso)
        self.assertEqual(abierto['valor_provisional'], Decimal('15.50'))
        self.assertIsNone(abierto['definitiva'])
        self.assertEqual(abierto['estado'], 'completo')
        self.assertEqual(abierto['progreso'], {'evaluados': 2, 'esperados': 2, 'porcentaje': 100.0})
        self.assertEqual(len(abierto['aportes_externos']), 1)
        self.assertEqual(abierto['aportes_externos'][0]['materia_id'], erec.id)
        self.assertEqual(abierto['aportes_externos'][0]['valor'], Decimal('1.50'))
        self.assertEqual(abierto['inconsistencias'], [])

        # EREC no se duplica a sí misma
        propia_erec = calcular_calificacion(self.alumno, erec, self.lapso)
        self.assertEqual(propia_erec['valor_provisional'], Decimal('1.50'))
        self.assertEqual(propia_erec['aportes_externos'], [])

        # Lapso cerrado -> definitiva = 15.50, aprobado = True
        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        cerrado = calcular_calificacion(self.alumno, mate, self.lapso)
        self.assertEqual(cerrado['estado'], 'cerrado')
        self.assertEqual(cerrado['definitiva'], Decimal('15.50'))
        self.assertTrue(cerrado['aprobado'])

    def test_erec_modo_promedio_normaliza_escala_20_a_peso_del_bloque(self):
        # EREC evalúa sobre 20 pts pero pesa 2 pts en cada materia
        _, _, _, item_erec = self._crear_erec(modo='promedio', total_puntos=Decimal('2.00'), valor_maximo=Decimal('20.00'))
        mate, _, _, item_mate = self._crear_materia_destino('Física', total_puntos=Decimal('18.00'))

        NotaItemEvaluacion.objects.create(item=item_mate, alumno=self.alumno, valor_numerico=Decimal('15.00'))
        # 15 / 20 * 2 = 1.50 pts aportados
        NotaItemEvaluacion.objects.create(item=item_erec, alumno=self.alumno, valor_numerico=Decimal('15.00'))

        res = calcular_calificacion(self.alumno, mate, self.lapso)
        self.assertEqual(res['valor_provisional'], Decimal('16.50'))
        self.assertEqual(res['aportes_externos'][0]['valor'], Decimal('1.50'))

    def test_erec_sin_nota_mantiene_materia_destino_en_progreso(self):
        self._crear_erec(modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'))
        mate, _, _, item_mate = self._crear_materia_destino('Biología', total_puntos=Decimal('18.00'))
        NotaItemEvaluacion.objects.create(item=item_mate, alumno=self.alumno, valor_numerico=Decimal('16.00'))

        res = calcular_calificacion(self.alumno, mate, self.lapso)
        self.assertEqual(res['valor_provisional'], Decimal('16.00'))
        self.assertEqual(res['estado'], 'en_progreso')
        self.assertEqual(res['progreso'], {'evaluados': 1, 'esperados': 2, 'porcentaje': 50.0})

    def test_erec_no_aporta_a_materias_literales_ni_detecta_error_si_suma_es_20(self):
        self._crear_erec(modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'))
        arte, _, _, item_arte = self._crear_materia_destino('Arte', tipo='literal')
        NotaItemEvaluacion.objects.create(item=item_arte, alumno=self.alumno, valor_letra='A')

        res_arte = calcular_calificacion(self.alumno, arte, self.lapso)
        self.assertEqual(res_arte['valor_literal_provisional'], 'A')
        self.assertEqual(res_arte['aportes_externos'], [])

    def test_erec_y_materia_destino_que_suman_mas_de_20_reporta_presupuesto_supera_20(self):
        self._crear_erec(modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'))
        quimica, _, _, _ = self._crear_materia_destino('Química', total_puntos=Decimal('20.00'))

        inconsistencias = validar_configuracion(quimica, self.lapso)
        self.assertIn('presupuesto_supera_20', inconsistencias)

    def test_erec_inactiva_no_aporta_puntos_ni_infla_presupuesto(self):
        _, _, _, item_erec = self._crear_erec(
            modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'), activa=False,
        )
        quimica, _, _, item_qui = self._crear_materia_destino('Química', total_puntos=Decimal('20.00'))
        NotaItemEvaluacion.objects.create(item=item_erec, alumno=self.alumno, valor_numerico=Decimal('2.00'))
        NotaItemEvaluacion.objects.create(item=item_qui, alumno=self.alumno, valor_numerico=Decimal('17.00'))

        res = calcular_calificacion(self.alumno, quimica, self.lapso)
        self.assertEqual(res['valor_provisional'], Decimal('17.00'))
        self.assertEqual(res['aportes_externos'], [])
        self.assertEqual(res['inconsistencias'], [])

    def test_erec_con_nota_propia_sobre_20_y_aporte_proporcional_separado(self):
        # EREC se evalúa sobre 20 pts para su propio boletín, pero solo aporta 2 pts a otras materias
        erec, _, _, item_erec = self._crear_erec(
            modo='puntos', total_puntos=Decimal('20.00'), valor_maximo=Decimal('20.00'),
        )
        erec.puntos_aporte_externo = Decimal('2.00')
        erec.save(update_fields=['puntos_aporte_externo'])

        mate, _, _, item_mate = self._crear_materia_destino('Matemática', total_puntos=Decimal('18.00'))
        NotaItemEvaluacion.objects.create(item=item_erec, alumno=self.alumno, valor_numerico=Decimal('15.00'))
        NotaItemEvaluacion.objects.create(item=item_mate, alumno=self.alumno, valor_numerico=Decimal('16.00'))

        # EREC conserva su propia nota de 15/20
        propia = calcular_calificacion(self.alumno, erec, self.lapso)
        self.assertEqual(propia['valor_provisional'], Decimal('15.00'))

        # Matemática recibe 15/20 * 2 = 1.50 pts -> 16 + 1.50 = 17.50 y sin presupuesto_supera_20
        res_mate = calcular_calificacion(self.alumno, mate, self.lapso)
        self.assertEqual(res_mate['valor_provisional'], Decimal('17.50'))
        self.assertEqual(res_mate['aportes_externos'][0]['valor'], Decimal('1.50'))
        self.assertEqual(res_mate['inconsistencias'], [])

    def test_erec_tambien_suma_a_materia_en_modo_legacy_con_tope_20(self):
        erec, _, _, item_erec = self._crear_erec(
            modo='puntos', total_puntos=Decimal('2.00'), valor_maximo=Decimal('2.00'),
        )
        NotaItemEvaluacion.objects.create(item=item_erec, alumno=self.alumno, valor_numerico=Decimal('2.00'))

        historia = self.materia('Historia', 'numerica')
        self.configurar(historia, 'legacy')
        Nota.objects.create(
            alumno=self.alumno, materia=historia, lapso=self.lapso,
            evaluacion_1=19, evaluacion_2=19, evaluacion_3=19, evaluacion_4=19,
        )
        # 19 + 2 = 21 -> tope 20.00
        res = calcular_calificacion(self.alumno, historia, self.lapso)
        self.assertEqual(res['valor_provisional'], Decimal('20.00'))
        self.assertEqual(len(res['aportes_externos']), 1)
        self.assertEqual(res['aportes_externos'][0]['materia_id'], erec.id)
        self.assertEqual(res['aportes_externos'][0]['valor'], Decimal('2.00'))


class ReemplazoPlanEvaluacionRegressionTests(CalificacionesBase):
    def test_reemplazo_de_plan_tras_borrar_notas_legacy_vacias_resuelve_plan_completo(self):
        from .boletines_services import _resultado_calificacion_completo

        materia = self.materia('Química')
        # Simula notas legacy limpiadas (filas con todas las evaluaciones en None)
        # y configuración obsoleta en 'legacy' o None tras eliminar el plan viejo.
        config = self.configurar(materia, 'legacy')
        Nota.objects.create(alumno=self.alumno, materia=materia, lapso=self.lapso)
        _, _, item_1, item_2 = self.plan_numerico(materia)
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=Decimal('9'))
        NotaItemEvaluacion.objects.create(item=item_2, alumno=self.alumno, valor_numerico=Decimal('8'))

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        config.refresh_from_db()
        self.assertEqual(config.motor, 'plan')
        self.assertEqual(resultado['fuente'], 'plan')
        self.assertEqual(resultado['estado'], 'completo')
        self.assertEqual(resultado['inconsistencias'], [])
        self.assertEqual(resultado['valor_provisional'], Decimal('17.00'))
        self.assertTrue(_resultado_calificacion_completo(resultado))

    def test_aportante_desactivada_no_inyecta_faltantes_ni_presupuesto(self):
        destino = self.materia('Biología')
        aportante_vieja = self.materia('EREC Vieja')
        aportante_vieja.aporta_a_todas_las_materias = True
        aportante_vieja.activa = False
        aportante_vieja.save(update_fields=['aporta_a_todas_las_materias', 'activa'])
        self.configurar(destino, 'plan')
        self.configurar(aportante_vieja, 'plan')
        _, _, item_1, item_2 = self.plan_numerico(destino)
        self.plan_numerico(aportante_vieja)
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=Decimal('10'))
        NotaItemEvaluacion.objects.create(item=item_2, alumno=self.alumno, valor_numerico=Decimal('9'))

        resultado = calcular_calificacion(self.alumno, destino, self.lapso)

        self.assertEqual(resultado['estado'], 'completo')
        self.assertEqual(resultado['progreso'], {'evaluados': 2, 'esperados': 2, 'porcentaje': 100.0})
        self.assertEqual(resultado['inconsistencias'], [])
        self.assertEqual(resultado['aportes_externos'], [])

    def test_boletin_acepta_plan_completo_con_fuente_explicita_aunque_exista_sombra_legacy(self):
        from .boletines_services import _resultado_calificacion_completo

        materia = self.materia('Química')
        self.configurar(materia, 'plan')
        Nota.objects.create(alumno=self.alumno, materia=materia, lapso=self.lapso, evaluacion_1=14)
        _, _, item_1, item_2 = self.plan_numerico(materia)
        NotaItemEvaluacion.objects.create(item=item_1, alumno=self.alumno, valor_numerico=Decimal('8'))
        NotaItemEvaluacion.objects.create(item=item_2, alumno=self.alumno, valor_numerico=Decimal('9'))

        resultado = calcular_calificacion(self.alumno, materia, self.lapso)

        self.assertEqual(resultado['fuente'], 'plan')
        self.assertEqual(resultado['estado'], 'completo')
        self.assertTrue(_resultado_calificacion_completo(resultado))

