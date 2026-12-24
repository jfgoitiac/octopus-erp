from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from authentication.models import PerfilUsuario
from multisede.models import PermisoSede, Sede

from .models import FeedbackDashboard

User = get_user_model()


def _crear_usuario(username, rol='director', is_superuser=False, first_name='', last_name=''):
    user = User.objects.create_user(
        username=username,
        password='Password123!',
        first_name=first_name or username.capitalize(),
        last_name=last_name or 'Test',
        is_superuser=is_superuser,
    )
    perfil, _ = PerfilUsuario.objects.get_or_create(user=user)
    perfil.rol = rol
    perfil.esta_activo = True
    perfil.save(update_fields=['rol', 'esta_activo'])
    user.perfil = perfil
    return user


class FeedbackDashboardAPITests(TestCase):
    URL = '/api/dashboard-auditoria/feedback/'

    @classmethod
    def setUpTestData(cls):
        cls.sede_a = Sede.objects.create(nombre='Sede Norte', activa=True)
        cls.sede_b = Sede.objects.create(nombre='Sede Sur', activa=True)

        cls.director_a = _crear_usuario('director_a', rol='director', first_name='Ana', last_name='Director')
        PermisoSede.objects.create(user=cls.director_a, sede=cls.sede_a, rol='director', activo=True)

        cls.director_b = _crear_usuario('director_b', rol='director', first_name='Luis', last_name='Director')
        PermisoSede.objects.create(user=cls.director_b, sede=cls.sede_b, rol='director', activo=True)

        cls.sistemas_a = _crear_usuario('sistemas_a', rol='sistemas')
        PermisoSede.objects.create(user=cls.sistemas_a, sede=cls.sede_a, rol='sistemas', activo=True)

        cls.secretaria_a = _crear_usuario('secretaria_a', rol='secretaria')
        PermisoSede.objects.create(user=cls.secretaria_a, sede=cls.sede_a, rol='secretaria', activo=True)

        cls.cobranza_a = _crear_usuario('cobranza_a', rol='cobranza')
        PermisoSede.objects.create(user=cls.cobranza_a, sede=cls.sede_a, rol='cobranza', activo=True)

        cls.directivo_red = _crear_usuario('directivo_red', rol='directivo_red')
        cls.superuser = _crear_usuario('superadmin', rol='sistemas', is_superuser=True)

        cls.representante = _crear_usuario('rep_portal', rol='representante')
        cls.docente = _crear_usuario('docente_1', rol='docente')
        cls.cajero = _crear_usuario('cajero_1', rol='cajero')

    def setUp(self):
        self.client = APIClient()

    def test_post_requiere_autenticacion(self):
        res = self.client.post(self.URL, {
            'dashboard': 'admin',
            'tipo': 'confirmacion',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_get_requiere_autenticacion(self):
        res = self.client.get(self.URL)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_post_creacion_y_persistencia_contexto_json(self):
        self.client.force_authenticate(user=self.secretaria_a)
        contexto = {
            'kpi': 'morosidad_total',
            'valor_mostrado': 1425.50,
            'filtros': {'mes': 12, 'anio': 2026},
            'comentario': 'Coincide con cierre de caja',
        }
        res = self.client.post(self.URL, {
            'dashboard': 'cobranza',
            'tipo': 'confirmacion',
            'sede': self.sede_a.id,
            'contexto': contexto,
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data
        self.assertEqual(data['usuario'], self.secretaria_a.id)
        self.assertEqual(data['usuario_nombre'], self.secretaria_a.nombre_completo)
        self.assertEqual(data['sede'], self.sede_a.id)
        self.assertEqual(data['sede_nombre'], 'Sede Norte')
        self.assertEqual(data['dashboard'], 'cobranza')
        self.assertEqual(data['tipo'], 'confirmacion')
        self.assertEqual(data['estado'], 'pendiente')
        self.assertEqual(data['contexto'], contexto)
        self.assertIsNotNone(data['creado_en'])
        self.assertIsNone(data['revisado_en'])
        self.assertIsNone(data['revisado_por'])

        registro = FeedbackDashboard.objects.get(pk=data['id'])
        self.assertEqual(registro.contexto, contexto)
        self.assertEqual(registro.sede_id, self.sede_a.id)

    def test_post_infiere_sede_si_no_se_envia(self):
        self.client.force_authenticate(user=self.cobranza_a)
        res = self.client.post(self.URL, {
            'dashboard': 'cobranza_inteligente',
            'tipo': 'reporte',
            'contexto': {'motivo': 'Diferencia en total'},
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['sede'], self.sede_a.id)
        self.assertEqual(res.data['sede_nombre'], 'Sede Norte')

    def test_post_acepta_header_x_sede_id(self):
        self.client.force_authenticate(user=self.director_a)
        res = self.client.post(
            self.URL,
            {'dashboard': 'admin', 'tipo': 'revision'},
            format='json',
            HTTP_X_SEDE_ID=str(self.sede_a.id),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['sede'], self.sede_a.id)

    def test_post_rechaza_roles_no_autorizados(self):
        for user in (self.representante, self.docente, self.cajero):
            self.client.force_authenticate(user=user)
            res = self.client.post(self.URL, {
                'dashboard': 'admin',
                'tipo': 'confirmacion',
            }, format='json')
            self.assertEqual(
                res.status_code,
                status.HTTP_403_FORBIDDEN,
                f'Se esperaba 403 para {user.username}',
            )

    def test_post_rechaza_sede_sin_acceso(self):
        self.client.force_authenticate(user=self.director_a)
        res_body = self.client.post(self.URL, {
            'dashboard': 'admin',
            'tipo': 'reporte',
            'sede': self.sede_b.id,
        }, format='json')
        self.assertEqual(res_body.status_code, status.HTTP_403_FORBIDDEN)

        res_header = self.client.post(
            self.URL,
            {'dashboard': 'admin', 'tipo': 'reporte'},
            format='json',
            HTTP_X_SEDE_ID=str(self.sede_b.id),
        )
        self.assertEqual(res_header.status_code, status.HTTP_403_FORBIDDEN)

    def test_get_rechaza_roles_operativos_y_no_autorizados(self):
        for user in (self.secretaria_a, self.cobranza_a, self.representante, self.docente, self.cajero):
            self.client.force_authenticate(user=user)
            res = self.client.get(self.URL)
            self.assertEqual(
                res.status_code,
                status.HTTP_403_FORBIDDEN,
                f'Se esperaba 403 en GET para {user.username}',
            )

    def test_get_aislamiento_estricto_entre_sedes(self):
        fb_a = FeedbackDashboard.objects.create(
            usuario=self.director_a,
            sede=self.sede_a,
            dashboard='admin',
            tipo='confirmacion',
            contexto={'sede': 'A'},
        )
        fb_b = FeedbackDashboard.objects.create(
            usuario=self.director_b,
            sede=self.sede_b,
            dashboard='cobranza',
            tipo='reporte',
            contexto={'sede': 'B'},
        )

        # Director A solo ve Sede A
        self.client.force_authenticate(user=self.director_a)
        res_a = self.client.get(self.URL)
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        self.assertEqual(res_a.data['count'], 1)
        self.assertEqual([r['id'] for r in res_a.data['results']], [fb_a.id])
        self.assertIn('calculado_en', res_a.data['meta'])
        self.assertIn('timezone', res_a.data['meta'])

        # Director A no puede consultar Sede B explícitamente
        res_forbidden = self.client.get(f'{self.URL}?sede={self.sede_b.id}')
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Sistemas de Sede A también puede consultar su sede únicamente
        self.client.force_authenticate(user=self.sistemas_a)
        res_sis = self.client.get(self.URL)
        self.assertEqual(res_sis.status_code, status.HTTP_200_OK)
        self.assertEqual([r['id'] for r in res_sis.data['results']], [fb_a.id])

        # Directivo de red ve ambas sedes y puede filtrar por sede, dashboard y tipo
        self.client.force_authenticate(user=self.directivo_red)
        res_red = self.client.get(self.URL)
        self.assertEqual(res_red.status_code, status.HTTP_200_OK)
        self.assertEqual(res_red.data['count'], 2)
        self.assertEqual({r['id'] for r in res_red.data['results']}, {fb_a.id, fb_b.id})

        res_filtrado = self.client.get(
            f'{self.URL}?sede={self.sede_b.id}&dashboard=cobranza&tipo=reporte&estado=pendiente'
        )
        self.assertEqual(res_filtrado.status_code, status.HTTP_200_OK)
        self.assertEqual(res_filtrado.data['count'], 1)
        self.assertEqual(res_filtrado.data['results'][0]['id'], fb_b.id)

        # Superuser ve ambas sedes
        self.client.force_authenticate(user=self.superuser)
        res_su = self.client.get(self.URL)
        self.assertEqual(res_su.status_code, status.HTTP_200_OK)
        self.assertEqual(res_su.data['count'], 2)

    def test_post_y_get_en_modo_single_sede_sin_sedes(self):
        Sede.objects.all().delete()
        self.client.force_authenticate(user=self.director_a)

        res_post = self.client.post(self.URL, {
            'dashboard': 'cantina',
            'tipo': 'revision',
            'contexto': {'origen': 'single_sede'},
        }, format='json')
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(res_post.data['sede'])
        self.assertIsNone(res_post.data['sede_nombre'])

        res_get = self.client.get(self.URL)
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        self.assertEqual(res_get.data['count'], 1)
        self.assertEqual(res_get.data['results'][0]['contexto'], {'origen': 'single_sede'})
