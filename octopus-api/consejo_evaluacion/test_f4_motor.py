"""Pruebas F4: Motor determinista de sugerencias y simulación (unitarias + propiedades + API).

Verifica:
- Aritmética decimal exacta, redondeos configurables y ponderaciones
- Límites por materia, por estudiante y techo de escala
- Exclusión de materias bloqueadas y no elegibles
- Objetivo ya alcanzado, imposibilidad demostrada vs. búsqueda truncada
- Determinismo y desempate estable
- Entradas y configuraciones inválidas/incompletas
- Cero mutación de BD al simular vía endpoint
"""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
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
from .optimization_engine import simular_ajustes_academicos
from .tests import _crear_usuario, _payload_config


def _cfg(**overrides):
    base = {
        'escala_minima': '0.00',
        'escala_maxima': '20.00',
        'umbral_aprobatorio': '10.00',
        'decimales_calculo': 2,
        'metodo_redondeo': 'ROUND_HALF_UP',
        'redondeo_promedio': 'ROUND_HALF_UP',
        'max_ajuste_por_materia': '2.00',
        'max_ajuste_por_estudiante': '3.00',
        'presupuesto_motor_sugerencias': {
            'max_materias_combinacion': 3,
            'max_alternativas': 10,
            'max_nodos_busqueda': 5000,
            'paso_ajuste': '0.50',
        },
    }
    base.update(overrides)
    return base


class MotorOptimizacionUnitPropertyTests(SimpleTestCase):
    def test_reglas_incompletas_y_entradas_invalidas_no_sugieren(self):
        r1 = simular_ajustes_academicos(
            materias=[{'materia_id': 1, 'nombre': 'Mat', 'nota_actual': '9.00'}],
            promedio_objetivo='10.00',
            config={'escala_minima': '0'},  # faltan reglas obligatorias
        )
        self.assertEqual(r1['estado'], 'reglas_incompletas')
        self.assertEqual(r1['alternativas'], [])

        r2 = simular_ajustes_academicos(
            materias=[{'materia_id': 1, 'nombre': 'Mat', 'nota_actual': '9.00'}],
            promedio_objetivo='25.00',  # fuera de escala
            config=_cfg(),
        )
        self.assertEqual(r2['estado'], 'entrada_invalida')

    def test_objetivo_ya_alcanzado(self):
        r = simular_ajustes_academicos(
            materias=[
                {'materia_id': 1, 'nombre': 'Mat', 'nota_actual': '12.00'},
                {'materia_id': 2, 'nombre': 'Fis', 'nota_actual': '14.00'},
            ],
            promedio_objetivo='13.00',
            config=_cfg(),
        )
        self.assertEqual(r['estado'], 'objetivo_ya_alcanzado')
        self.assertEqual(r['promedio_original'], '13.00')

    def test_imposibilidad_demostrada_y_materias_bloqueadas(self):
        # Con Mat bloqueada, solo Fis (9.00) puede subir max +2.00 -> 11.00; promedio max = (8+11)/2 = 9.50 < 10.00
        r = simular_ajustes_academicos(
            materias=[
                {'materia_id': 1, 'nombre': 'Mat', 'nota_actual': '8.00', 'bloqueada': True},
                {'materia_id': 2, 'nombre': 'Fis', 'nota_actual': '9.00', 'bloqueada': False},
            ],
            promedio_objetivo='10.00',
            config=_cfg(max_ajuste_por_materia='2.00', max_ajuste_por_estudiante='4.00'),
        )
        self.assertEqual(r['estado'], 'imposible')
        self.assertFalse(r['busqueda_truncada'])
        self.assertEqual(r['promedio_maximo_alcanzable'], '9.50')

    def test_ordenamiento_determinista_y_desempate_estable(self):
        materias = [
            {'materia_id': 20, 'nombre': 'Química', 'nota_actual': '9.00'},
            {'materia_id': 10, 'nombre': 'Matemática', 'nota_actual': '9.00'},
        ]
        # Para pasar de 9.00 a 10.00 se necesitan +2.00 puntos totales.
        # Alternativas de 1 materia (+2.00) ganan a 2 materias (+1.00, +1.00);
        # entre Mat (id 10) y Qui (id 20), desempata primero id 10.
        r1 = simular_ajustes_academicos(materias=materias, promedio_objetivo='10.00', config=_cfg())
        r2 = simular_ajustes_academicos(materias=list(reversed(materias)), promedio_objetivo='10.00', config=_cfg())

        self.assertEqual(r1['estado'], 'factible')
        self.assertEqual(r1, r2)  # 100 % determinista sin importar orden de entrada
        mejor = r1['alternativas'][0]
        self.assertEqual(mejor['total_puntos_ajustados'], '2.00')
        self.assertEqual(mejor['cantidad_materias_modificadas'], 1)
        self.assertEqual(mejor['ajustes'][0]['materia_id'], 10)

    def test_ponderaciones_y_redondeo_configurable(self):
        materias = [
            {'materia_id': 1, 'nombre': 'Mat', 'nota_actual': '9.00', 'peso': '2'},
            {'materia_id': 2, 'nombre': 'Arte', 'nota_actual': '10.00', 'peso': '1'},
        ]
        # Promedio original: (18 + 10)/3 = 9.333...
        r_up = simular_ajustes_academicos(
            materias=materias, promedio_objetivo='10.00',
            config=_cfg(redondeo_promedio='ROUND_HALF_UP', paso_ajuste='0.50'),
        )
        self.assertEqual(r_up['estado'], 'factible')
        # Subir +1.00 en Mat (peso 2) da (20+10)/3 = 10.00 con solo 1.00 punto!
        self.assertEqual(r_up['alternativas'][0]['total_puntos_ajustados'], '1.00')
        self.assertEqual(r_up['alternativas'][0]['ajustes'][0]['materia_id'], 1)

    def test_distincion_busqueda_truncada(self):
        materias = [
            {'materia_id': i, 'nombre': f'M{i}', 'nota_actual': '8.00'}
            for i in range(1, 12)
        ]
        # Presupuesto mínimo (50 nodos) con paso fino fuerza truncamiento
        r = simular_ajustes_academicos(
            materias=materias,
            promedio_objetivo='9.50',
            config=_cfg(
                max_ajuste_por_materia='2.00',
                max_ajuste_por_estudiante='20.00',
                presupuesto_motor_sugerencias={
                    'max_materias_combinacion': 10,
                    'max_alternativas': 5,
                    'max_nodos_busqueda': 50,
                    'paso_ajuste': '0.10',
                },
            ),
        )
        self.assertTrue(r['busqueda_truncada'])
        self.assertEqual(r['estado'], 'truncado')


class SimuladorAPISinMutacionTests(TestCase):
    def test_endpoint_simular_no_muta_bd(self):
        sede = Sede.objects.create(nombre='Sede F4', activa=True)
        coord = _crear_usuario('coord_f4', 'coordinador', sede)
        periodo = PeriodoEscolar.objects.create(
            sede=sede, nombre='2025-2026', fecha_inicio=date(2025, 9, 15), fecha_fin=date(2026, 7, 15), estado='activo',
        )
        grado = GradoSeccion.objects.create(periodo=periodo, nombre='2do Año A', codigo='2A', activo=True)
        lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15), fecha_fin=date(2025, 12, 15), activo=True, periodo=periodo,
        )
        mat = Materia.objects.create(
            nombre='Historia', grado_seccion='2do Año A', sede=sede, periodo=periodo, grado=grado,
        )
        ConfiguracionCalificacion.objects.create(materia=mat, lapso=lapso, motor='legacy', evaluaciones_esperadas=1)
        rep = Representante.objects.create(
            cedula='V88776655', nombre='Rosa', apellido='Díaz',
            telefono='04140000000', correo='rosa@example.com', direccion='Caracas',
        )
        alumno = Alumno.objects.create(
            cedula_escolar='CE-F4-1', nombre='Pedro', apellido='Díaz',
            grado_seccion='2do Año A', representante=rep, sede=sede,
        )
        nota = Nota.objects.create(alumno=alumno, materia=mat, lapso=lapso, evaluacion_1=Decimal('9.00'))

        client = APIClient()
        client.force_authenticate(user=coord)
        cfg = client.post('/api/consejo-evaluacion/configuraciones/', _payload_config(sede.id), format='json').data
        consejo = client.post(
            '/api/consejo-evaluacion/consejos/',
            {'sede': sede.id, 'periodo': periodo.id, 'grado': grado.id, 'lapso': lapso.id, 'configuracion': cfg['id']},
            format='json',
        ).data
        client.post(f"/api/consejo-evaluacion/consejos/{consejo['id']}/preparar/", {'expected_version': consejo['version']}, format='json')
        cs = CouncilStudent.objects.get(council_id=consejo['id'], alumno=alumno)

        resp = client.post(
            f"/api/consejo-evaluacion/consejos/{consejo['id']}/estudiantes/{cs.id}/simular/",
            {'promedio_objetivo': '10.00'},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['estado'], 'factible')
        self.assertEqual(resp.data['alternativas'][0]['total_puntos_ajustados'], '1.00')

        # Verificar cero mutación en Nota, GradeSnapshot y GradeAdjustment
        nota.refresh_from_db()
        self.assertEqual(nota.definitiva, Decimal('9.00'))
        self.assertEqual(GradeSnapshot.objects.get(council_student=cs, materia=mat).nota_original, Decimal('9.00'))
        self.assertEqual(GradeAdjustment.objects.count(), 0)
