from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from multisede.models import PermisoSede, Sede
from secretaria.models import ConfiguracionSistema
from .models import Lapso, PeriodoEscolar


class CicloPeriodoEscolarApiTest(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Principal')
        self.user = get_user_model().objects.create_user(username='director-periodos', password='segura')
        self.user.perfil.rol = 'director'
        self.user.perfil.save(update_fields=['rol'])
        PermisoSede.objects.create(user=self.user, sede=self.sede, rol='director', activo=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        ConfiguracionSistema.objects.create(
            fecha_inicio_inscripciones=date(2027, 6, 1),
            fecha_fin_inscripciones=date(2027, 8, 31),
            fecha_inicio_ano_escolar=date(2027, 9, 1),
            fecha_fin_ano_escolar=date(2028, 7, 31),
        )
        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2027-2028',
            fecha_inicio=date(2027, 9, 1), fecha_fin=date(2028, 7, 31),
        )

    def test_activa_periodo_y_sincroniza_configuracion_legacy(self):
        response = self.client.post(f'/api/academico/periodos-escolares/{self.periodo.id}/activar/')

        self.assertEqual(response.status_code, 200)
        self.periodo.refresh_from_db()
        self.assertEqual(self.periodo.estado, 'activo')
        self.assertEqual(
            ConfiguracionSistema.objects.get().periodo_escolar_activo,
            self.periodo.nombre,
        )

    def test_exige_cerrar_periodo_activo_anterior(self):
        anterior = PeriodoEscolar.objects.create(
            sede=self.sede, nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1), fecha_fin=date(2027, 7, 31),
            estado='activo',
        )

        response = self.client.post(f'/api/academico/periodos-escolares/{self.periodo.id}/activar/')

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['periodo_activo']['id'], anterior.id)

    def test_no_cierra_periodo_con_lapso_abierto(self):
        self.periodo.estado = 'activo'
        self.periodo.save(update_fields=['estado'])
        Lapso.objects.create(
            nombre='1er Lapso', periodo=self.periodo, periodo_escolar=self.periodo.nombre,
            fecha_inicio=date(2027, 9, 1), fecha_fin=date(2027, 12, 15), activo=True,
        )

        response = self.client.post(f'/api/academico/periodos-escolares/{self.periodo.id}/cerrar/')

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['lapsos_abiertos'], 1)

    def test_crud_no_permite_saltar_el_flujo_de_activacion(self):
        response = self.client.put(
            f'/api/academico/periodos-escolares/{self.periodo.id}/',
            {'estado': 'activo', 'nombre': '2027-2028 editado'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.periodo.refresh_from_db()
        self.assertEqual(self.periodo.estado, 'planificado')
        self.assertEqual(self.periodo.nombre, '2027-2028 editado')

    def test_no_permite_mover_un_periodo_existente_a_otra_sede(self):
        otra_sede = Sede.objects.create(nombre='Otra sede')
        PermisoSede.objects.create(
            user=self.user, sede=otra_sede, rol='director', activo=True,
        )

        response = self.client.put(
            f'/api/academico/periodos-escolares/{self.periodo.id}/',
            {'sede': otra_sede.id},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('sede', response.data)
