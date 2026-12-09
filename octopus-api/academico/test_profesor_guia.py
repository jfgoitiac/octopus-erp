from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from multisede.models import PermisoSede, Sede

from .models import Docente, GradoSeccion, PeriodoEscolar


class ProfesorGuiaTests(TestCase):
    def setUp(self):
        self.sede_a = Sede.objects.create(nombre='Sede guía A')
        self.sede_b = Sede.objects.create(nombre='Sede guía B')
        self.periodo = PeriodoEscolar.objects.create(
            sede=self.sede_a,
            nombre='2032-2033',
            fecha_inicio=date(2032, 9, 1),
            fecha_fin=date(2033, 7, 31),
        )
        self.seccion = GradoSeccion.objects.create(
            periodo=self.periodo, nombre='5to A', codigo='5A',
        )
        self.admin = self.crear_usuario('director_guia', 'director')
        PermisoSede.objects.create(
            user=self.admin, sede=self.sede_a, rol='director', activo=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    @staticmethod
    def crear_usuario(username, rol):
        user = get_user_model().objects.create_user(username=username, password='clave-segura-123')
        user.perfil.rol = rol
        user.perfil.save(update_fields=['rol'])
        return user

    def crear_docente(self, username, sede, activo=True):
        user = self.crear_usuario(username, 'docente')
        Docente.objects.create(user=user, sede=sede, activo=activo)
        return user

    def test_asigna_docente_activo_de_la_misma_sede(self):
        docente = self.crear_docente('guia_sede_a', self.sede_a)

        response = self.client.patch(
            f'/api/academico/secciones/{self.seccion.id}/',
            {'docente_guia_id': docente.id},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['docente_guia_id'], docente.id)
        self.seccion.refresh_from_db()
        self.assertEqual(self.seccion.docente_guia_id, docente.id)

    def test_rechaza_docente_de_otra_sede(self):
        docente = self.crear_docente('guia_sede_b', self.sede_b)

        response = self.client.patch(
            f'/api/academico/secciones/{self.seccion.id}/',
            {'docente_guia_id': docente.id},
            format='json',
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('misma sede', response.json()['docente_guia_id'][0])
        self.seccion.refresh_from_db()
        self.assertIsNone(self.seccion.docente_guia_id)

    def test_rechaza_docente_inactivo(self):
        docente = self.crear_docente('guia_inactivo', self.sede_a, activo=False)

        response = self.client.patch(
            f'/api/academico/secciones/{self.seccion.id}/',
            {'docente_guia_id': docente.id},
            format='json',
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('activo', response.json()['docente_guia_id'][0])

