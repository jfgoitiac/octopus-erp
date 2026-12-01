"""Pruebas F1 del Consejo de Evaluación Digital:
- Configuración institucional versionada, validaciones y congelamiento en sesión
- Aislamiento multi-sede fail-closed y autorización por rol/materia
- Máquina de estados y rechazo de transiciones inválidas
- Concurrencia optimista (expected_version / If-Match) e idempotencia
"""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from academico.models import GradoSeccion, Lapso, Materia, PeriodoEscolar
from authentication.models import PerfilUsuario
from multisede.models import PermisoSede, Sede

from .models import CouncilConfiguration, EvaluationCouncil
from .permissions import puede_editar_materia_en_consejo
from .state_machine import (
    ConsejoError,
    validar_transicion_consejo,
    validar_transicion_estudiante,
    validar_transicion_propuesta,
)

Usuario = get_user_model()


def _crear_usuario(username, rol, sede=None):
    user = Usuario.objects.create_user(
        username=username,
        password='Password123!',
        first_name=username.capitalize(),
        last_name='Prueba',
    )
    PerfilUsuario.objects.update_or_create(
        user=user,
        defaults={'rol': rol, 'esta_activo': True},
    )
    user.refresh_from_db()
    if sede is not None:
        rol_sede = rol if rol in dict(PermisoSede.ROLES) else 'administrador'
        PermisoSede.objects.update_or_create(
            user=user, sede=sede, defaults={'rol': rol_sede, 'activo': True},
        )
    return user


def _payload_config(sede_id, **overrides):
    base = {
        'sede': sede_id,
        'nombre': 'Política 2025-2026',
        'escala_minima': '0.00',
        'escala_maxima': '20.00',
        'umbral_aprobatorio': '10.00',
        'decimales_calculo': 2,
        'metodo_redondeo': 'ROUND_HALF_UP',
        'redondeo_promedio': 'ROUND_HALF_UP',
        'max_ajuste_por_materia': '2.00',
        'max_ajuste_por_estudiante': '4.00',
        'permitir_ajustes_negativos': False,
        'incluir_materias_literales': False,
        'solo_materias_para_promedio': True,
        'requiere_fundamento_academico': True,
        'criterios_elegibilidad': {'min_nota_elegible': '8.00', 'max_nota_elegible': '9.99'},
        'semaforo_habilitado': True,
        'semaforo_umbrales': {'riesgo_max': '9.99', 'alerta_max': '13.99'},
        'orden_discusion': 'apellido',
        'politica_aprobacion': 'docente_requerido',
        'permitir_inicio_incompleto': False,
        'permitir_reapertura': True,
        'presupuesto_motor_sugerencias': {'max_materias_combinacion': 3, 'max_alternativas': 10},
    }
    base.update(overrides)
    return base


class ConsejoEvaluacionF1Tests(TestCase):
    def setUp(self):
        self.sede_a = Sede.objects.create(nombre='Sede Norte', activa=True)
        self.sede_b = Sede.objects.create(nombre='Sede Sur', activa=True)

        self.coord_a = _crear_usuario('coord_a', 'coordinador', self.sede_a)
        self.coord_b = _crear_usuario('coord_b', 'coordinador', self.sede_b)
        self.docente_a = _crear_usuario('docente_a', 'docente', self.sede_a)
        self.docente_otro = _crear_usuario('docente_otro', 'docente', self.sede_a)
        self.directivo = _crear_usuario('directivo_red', 'directivo_red')

        self.periodo_a = PeriodoEscolar.objects.create(
            sede=self.sede_a,
            nombre='2025-2026',
            fecha_inicio=date(2025, 9, 15),
            fecha_fin=date(2026, 7, 15),
            estado='activo',
        )
        self.grado_a = GradoSeccion.objects.create(
            periodo=self.periodo_a, nombre='5to Año A', codigo='5A', activo=True,
        )
        self.lapso_a = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2025-2026',
            fecha_inicio=date(2025, 9, 15),
            fecha_fin=date(2025, 12, 15),
            activo=True,
            periodo=self.periodo_a,
        )
        self.materia_a1 = Materia.objects.create(
            nombre='Matemática',
            grado_seccion='5to Año A',
            docente=self.docente_a,
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a,
        )
        self.materia_a2 = Materia.objects.create(
            nombre='Física',
            grado_seccion='5to Año A',
            docente=self.docente_otro,
            sede=self.sede_a,
            periodo=self.periodo_a,
            grado=self.grado_a,
        )

        self.client_coord_a = APIClient()
        self.client_coord_a.force_authenticate(user=self.coord_a)

        self.client_coord_b = APIClient()
        self.client_coord_b.force_authenticate(user=self.coord_b)

        self.client_docente_a = APIClient()
        self.client_docente_a.force_authenticate(user=self.docente_a)

    def test_configuracion_versionada_validaciones_y_aislamiento_multisede(self):
        # Escala inválida es rechazada
        resp_bad = self.client_coord_a.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id, escala_minima='20.00', escala_maxima='10.00'),
            format='json',
        )
        self.assertEqual(resp_bad.status_code, 400)
        self.assertEqual(resp_bad.data['codigo'], 'VALIDACION_ERROR')

        # Crear v1 en Sede A
        resp_v1 = self.client_coord_a.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id, nombre='Política v1'),
            format='json',
        )
        self.assertEqual(resp_v1.status_code, 201)
        self.assertEqual(resp_v1.data['version'], 1)
        self.assertTrue(resp_v1.data['activa'])

        # Crear v2 desactiva v1 automáticamente
        resp_v2 = self.client_coord_a.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id, nombre='Política v2', max_ajuste_por_materia='1.50'),
            format='json',
        )
        self.assertEqual(resp_v2.status_code, 201)
        self.assertEqual(resp_v2.data['version'], 2)
        self.assertFalse(CouncilConfiguration.objects.get(pk=resp_v1.data['id']).activa)

        # Modificar reglas académicas vía PATCH está bloqueado (inmutabilidad de versión)
        resp_patch = self.client_coord_a.patch(
            f"/api/consejo-evaluacion/configuraciones/{resp_v2.data['id']}/",
            {'max_ajuste_por_materia': '3.00'},
            format='json',
        )
        self.assertEqual(resp_patch.status_code, 409)
        self.assertEqual(resp_patch.data['codigo'], 'VERSION_INMUTABLE')

        # Aislamiento multi-sede: Coordinador B no puede crear ni leer configs de Sede A
        resp_cross_post = self.client_coord_b.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id),
            format='json',
        )
        self.assertEqual(resp_cross_post.status_code, 403)
        self.assertEqual(resp_cross_post.data['codigo'], 'SEDE_NO_AUTORIZADA')

        resp_cross_list = self.client_coord_b.get('/api/consejo-evaluacion/configuraciones/')
        self.assertEqual(resp_cross_list.status_code, 200)
        self.assertEqual(len(resp_cross_list.data), 0)

        # Docente no puede crear configuraciones
        resp_doc = self.client_docente_a.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id),
            format='json',
        )
        self.assertEqual(resp_doc.status_code, 403)

    def test_consejo_creacion_idempotencia_congelamiento_y_concurrencia(self):
        cfg = self.client_coord_a.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id, max_ajuste_por_materia='2.00'),
            format='json',
        ).data

        payload = {
            'sede': self.sede_a.id,
            'periodo': self.periodo_a.id,
            'grado': self.grado_a.id,
            'lapso': self.lapso_a.id,
            'configuracion': cfg['id'],
        }

        # Creación idempotente
        r1 = self.client_coord_a.post(
            '/api/consejo-evaluacion/consejos/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='idem-consejo-1',
        )
        self.assertEqual(r1.status_code, 201)
        r2 = self.client_coord_a.post(
            '/api/consejo-evaluacion/consejos/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='idem-consejo-1',
        )
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r1.data['id'], r2.data['id'])
        self.assertEqual(EvaluationCouncil.objects.count(), 1)

        # Misma clave con distinto payload -> 409 IDEMPOTENCY_CONFLICT
        r_conflict = self.client_coord_a.post(
            '/api/consejo-evaluacion/consejos/',
            {**payload, 'configuracion': None},
            format='json',
            HTTP_IDEMPOTENCY_KEY='idem-consejo-1',
        )
        self.assertEqual(r_conflict.status_code, 409)
        self.assertEqual(r_conflict.data['codigo'], 'IDEMPOTENCY_CONFLICT')

        council_id = r1.data['id']
        council = EvaluationCouncil.objects.get(pk=council_id)

        # No puede iniciar directamente desde 'borrador' (requiere 'preparado')
        r_bad_start = self.client_coord_a.post(
            f'/api/consejo-evaluacion/consejos/{council_id}/iniciar/',
            {'expected_version': council.version},
            format='json',
        )
        self.assertEqual(r_bad_start.status_code, 409)
        self.assertEqual(r_bad_start.data['codigo'], 'TRANSICION_INVALIDA')

        # Simulamos paso a 'preparado' y probamos concurrencia optimista + congelamiento
        council.estado = 'preparado'
        council.save(update_fields=['estado'])

        r_stale = self.client_coord_a.post(
            f'/api/consejo-evaluacion/consejos/{council_id}/iniciar/',
            {'expected_version': 999},
            format='json',
        )
        self.assertEqual(r_stale.status_code, 409)
        self.assertEqual(r_stale.data['codigo'], 'VERSION_CONFLICT')

        r_start = self.client_coord_a.post(
            f'/api/consejo-evaluacion/consejos/{council_id}/iniciar/',
            {'expected_version': council.version},
            format='json',
        )
        self.assertEqual(r_start.status_code, 200)
        self.assertEqual(r_start.data['council']['estado'], 'en_sesion')
        self.assertEqual(
            r_start.data['council']['configuracion_snapshot']['max_ajuste_por_materia'],
            '2.00',
        )

        # Crear v2 de config NO altera el snapshot congelado del consejo en sesión
        self.client_coord_a.post(
            '/api/consejo-evaluacion/configuraciones/',
            _payload_config(self.sede_a.id, max_ajuste_por_materia='0.50'),
            format='json',
        )
        council.refresh_from_db()
        self.assertEqual(council.configuracion_efectiva['max_ajuste_por_materia'], '2.00')

        # Suspender y reanudar
        r_susp = self.client_coord_a.post(
            f'/api/consejo-evaluacion/consejos/{council_id}/suspender/',
            {'expected_version': council.version},
            format='json',
        )
        self.assertEqual(r_susp.status_code, 200)
        self.assertEqual(r_susp.data['estado'], 'suspendido')

        r_res = self.client_coord_a.post(
            f'/api/consejo-evaluacion/consejos/{council_id}/reanudar/',
            {'expected_version': r_susp.data['version']},
            format='json',
        )
        self.assertEqual(r_res.status_code, 200)
        self.assertEqual(r_res.data['council']['estado'], 'en_sesion')

        # Permisos por materia y aislamiento de sede (con participación explícita AUD-07)
        from .models import CouncilParticipant
        part = CouncilParticipant.objects.create(
            council=council, usuario=self.docente_a, rol_consejo='docente', presente=True,
        )
        part.materias_autorizadas.add(self.materia_a1)
        self.assertTrue(puede_editar_materia_en_consejo(self.docente_a, council, self.materia_a1))
        self.assertFalse(puede_editar_materia_en_consejo(self.docente_a, council, self.materia_a2))
        self.assertFalse(puede_editar_materia_en_consejo(self.coord_b, council, self.materia_a1))
        self.assertEqual(
            self.client_coord_b.get(f'/api/consejo-evaluacion/consejos/{council_id}/').status_code,
            404,
        )

    def test_maquinas_de_estado(self):
        # Consejo: reapertura bloqueada si política False o sin motivo
        with self.assertRaises(ConsejoError) as ctx:
            validar_transicion_consejo('cerrado', 'en_sesion', permitir_reapertura=False, motivo_reapertura='Error')
        self.assertEqual(ctx.exception.codigo, 'REAPERTURA_NO_PERMITIDA')

        with self.assertRaises(ConsejoError) as ctx2:
            validar_transicion_consejo('cerrado', 'en_sesion', permitir_reapertura=True, motivo_reapertura='   ')
        self.assertEqual(ctx2.exception.codigo, 'MOTIVO_REQUERIDO')

        # Reapertura válida
        validar_transicion_consejo('cerrado', 'en_sesion', permitir_reapertura=True, motivo_reapertura='Acta corregida')

        # Estudiante: no puede saltar de pendiente a revisado_con_ajustes sin discusión
        with self.assertRaises(ConsejoError):
            validar_transicion_estudiante('pendiente', 'revisado_con_ajustes')
        validar_transicion_estudiante('pendiente', 'en_discusion')
        validar_transicion_estudiante('en_discusion', 'pendiente_aprobacion')
        validar_transicion_estudiante('pendiente_aprobacion', 'revisado_con_ajustes')

        # Propuesta: rechazada es terminal
        with self.assertRaises(ConsejoError):
            validar_transicion_propuesta('rechazada', 'aprobada')
        validar_transicion_propuesta('propuesta', 'aprobada')
