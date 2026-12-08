from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from secretaria.models import Alumno, Representante

from .calificaciones import calcular_calificacion, redondear_acumulada
from .models import AjusteConsejoEvaluacion, ConfiguracionCalificacion, Lapso, Materia, Nota


class RedondeoConsejoEvaluacionTests(SimpleTestCase):
    def test_redondea_hacia_abajo_antes_del_medio(self):
        self.assertEqual(redondear_acumulada('10.40'), 10)
        self.assertEqual(redondear_acumulada('10.49'), 10)

    def test_redondea_hacia_arriba_desde_el_medio(self):
        self.assertEqual(redondear_acumulada('10.50'), 11)
        self.assertEqual(redondear_acumulada('10.60'), 11)

    def test_conserva_limites_y_ausencia(self):
        self.assertEqual(redondear_acumulada('0'), 0)
        self.assertEqual(redondear_acumulada('20'), 20)
        self.assertIsNone(redondear_acumulada(None))


class ConsejoEvaluacionApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.director = user_model.objects.create_user(username='director-consejo', password='prueba')
        self.director.perfil.rol = 'director'
        self.director.perfil.save(update_fields=['rol'])
        representante = Representante.objects.create(
            cedula='V-CONSEJO-1', nombre='María', apellido='Pérez',
            telefono='04141234567', correo='consejo@example.com', direccion='Prueba',
        )
        self.alumno = Alumno.objects.create(
            representante=representante, cedula_escolar='CONSEJO-1', nombre='Ana', apellido='Alumna',
            fecha_nacimiento=date(2015, 3, 10), grado_seccion='1er Grado A',
        )
        self.lapso = Lapso.objects.create(
            nombre='1er Lapso', periodo_escolar='2026-2027',
            fecha_inicio=date(2026, 9, 1), fecha_fin=date(2026, 12, 15), activo=True,
        )
        self.materia = Materia.objects.create(nombre='Matemática', grado_seccion='1er Grado A')
        ConfiguracionCalificacion.objects.create(
            materia=self.materia, lapso=self.lapso, motor='legacy', evaluaciones_esperadas=4,
        )
        Nota.objects.create(
            alumno=self.alumno, materia=self.materia, lapso=self.lapso,
            evaluacion_1=Decimal('10.40'), evaluacion_2=Decimal('10.40'),
            evaluacion_3=Decimal('10.40'), evaluacion_4=Decimal('10.40'),
        )
        self.client = APIClient()
        self.client.force_authenticate(self.director)
        self.url = '/api/academico/consejo-evaluacion/'

    def payload(self, **cambios):
        base = {
            'materia_id': self.materia.id, 'lapso_id': self.lapso.id,
            'alumno_id': self.alumno.id, 'acumulada': 10, 'ajuste': 1,
        }
        return base | cambios

    def test_exige_justificacion_para_cualquier_cambio(self):
        respuesta = self.client.post(self.url, self.payload(), format='json')
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(AjusteConsejoEvaluacion.objects.exists())

    def test_guarda_enteros_y_el_cierre_usa_la_definitiva_ajustada(self):
        respuesta = self.client.post(
            self.url, self.payload(observacion='Decisión documentada del Consejo.'), format='json',
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        self.assertEqual(respuesta.data['definitiva'], 11)
        decision = AjusteConsejoEvaluacion.objects.get()
        self.assertEqual(decision.acumulada_ajustada, 10)
        self.assertEqual(decision.ajuste, 1)
        self.assertEqual(decision.definitiva, 11)

        self.lapso.activo = False
        self.lapso.save(update_fields=['activo'])
        resultado = calcular_calificacion(self.alumno, self.materia, self.lapso)
        self.assertEqual(resultado['definitiva'], 11)
        self.assertTrue(resultado['aprobado'])
