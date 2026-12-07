from datetime import date

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

User = get_user_model()

from academico.models import Lapso, Materia, PeriodoEscolar
from authentication.models import PerfilUsuario
from multisede.models import PermisoSede, Sede
from secretaria.models import Alumno, ConfiguracionSistema, Representante
from secretaria.services.configuracion_institucional import (
    construir_datos_colegio,
    resolver_configuracion_institucional,
)


def _crear_config_sistema(nombre, rif='J-11111111-1', direccion='Av. Central 10'):
    return ConfiguracionSistema.objects.create(
        nombre_colegio=nombre,
        rif=rif,
        direccion_colegio=direccion,
        telefono_colegio='0212-5550000',
        correo_colegio='contacto@colegio.edu.ve',
        municipio='Libertador',
        estado_colegio='Distrito Capital',
        afiliacion_nombre='Red Educativa',
        fecha_inicio_inscripciones=date(2026, 7, 1),
        fecha_fin_inscripciones=date(2026, 9, 30),
        fecha_inicio_ano_escolar=date(2026, 9, 15),
        fecha_fin_ano_escolar=date(2027, 7, 15),
        periodo_escolar_activo='2026-2027',
    )


class BoletinInstitucionalBackendTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='director_bol', password='secret')
        self.user.perfil.rol = 'director'
        self.user.perfil.save(update_fields=['rol'])
        self.client.force_authenticate(user=self.user)

        self.representante = Representante.objects.create(
            cedula='V-15000001',
            nombre='Ana',
            apellido='Pérez',
            telefono='0414-0000001',
            correo='ana@example.com',
            direccion='Calle 1',
        )

    def _crear_escenario_boletin(self, *, sede=None, cedula='E-BOL-001', grado='1er Año A'):
        periodo = None
        if sede is not None:
            periodo = PeriodoEscolar.objects.create(
                sede=sede,
                nombre='2026-2027',
                fecha_inicio=date(2026, 9, 15),
                fecha_fin=date(2027, 7, 15),
                estado='activo',
            )
        lapso = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2026-2027',
            periodo=periodo,
            fecha_inicio=date(2026, 9, 15),
            fecha_fin=date(2026, 12, 15),
            activo=True,
        )
        alumno = Alumno.objects.create(
            cedula_escolar=cedula,
            nombre='Carlos',
            apellido='Gómez',
            grado_seccion=grado,
            representante=self.representante,
            sede=sede,
        )
        Materia.objects.create(
            nombre='Matemática',
            codigo=f'MAT-{cedula}',
            grado_seccion=grado,
            sede=sede,
            periodo=periodo,
            activa=True,
        )
        return alumno, lapso

    def test_contrato_normalizado_y_compatibilidad_direccion_sin_base64(self):
        config = _crear_config_sistema(
            'U.E. Colegio Horizonte',
            rif='J-30123456-7',
            direccion='Calle Los Pinos #12',
        )
        sede = Sede.objects.create(
            nombre='Sede Principal',
            rif='J-30123456-7',
            direccion='Calle Los Pinos #12',
            activa=True,
            configuracion=config,
        )
        PermisoSede.objects.create(user=self.user, sede=sede, rol='director', activo=True)
        alumno, lapso = self._crear_escenario_boletin(sede=sede, cedula='E-BOL-100')

        resp = self.client.get('/api/academico/boletin/', {
            'alumno_id': alumno.id,
            'lapso_id': lapso.id,
        })
        self.assertEqual(resp.status_code, 200, resp.content)

        colegio = resp.data['colegio']
        self.assertEqual(colegio['nombre_colegio'], 'U.E. Colegio Horizonte')
        self.assertEqual(colegio['rif'], 'J-30123456-7')
        self.assertEqual(colegio['direccion'], 'Calle Los Pinos #12')
        self.assertEqual(colegio['direccion_colegio'], 'Calle Los Pinos #12')
        self.assertEqual(colegio['telefono'], '0212-5550000')
        self.assertEqual(colegio['correo'], 'contacto@colegio.edu.ve')
        self.assertEqual(colegio['municipio'], 'Libertador')
        self.assertEqual(colegio['estado'], 'Distrito Capital')
        self.assertEqual(colegio['afiliacion_nombre'], 'Red Educativa')
        self.assertEqual(colegio['sede_id'], sede.id)
        # No debe incluir imágenes base64 en el payload académico
        self.assertNotIn('logo_colegio', colegio)
        self.assertNotIn('encabezado_personalizado', colegio)
        self.assertNotIn('pie_pagina_personalizado', colegio)

    def test_configuracion_inexistente_devuelve_contrato_vacio_sin_hardcodeo(self):
        alumno, lapso = self._crear_escenario_boletin(sede=None, cedula='E-BOL-200')

        resp = self.client.get('/api/academico/boletin/', {
            'alumno_id': alumno.id,
            'lapso_id': lapso.id,
        })
        self.assertEqual(resp.status_code, 200, resp.content)

        colegio = resp.data['colegio']
        self.assertEqual(colegio['nombre_colegio'], '')
        self.assertEqual(colegio['rif'], '')
        self.assertEqual(colegio['direccion'], '')
        self.assertEqual(colegio['direccion_colegio'], '')
        self.assertEqual(colegio['telefono'], '')
        self.assertEqual(colegio['correo'], '')
        self.assertIsNone(colegio['sede_id'])

    def test_resolucion_segura_single_sede_sin_vincular_usa_unica_configuracion(self):
        config = _crear_config_sistema(
            'U.E. Colegio Único',
            rif='J-40000001-0',
            direccion='Av. Bolívar 45',
        )
        sede = Sede.objects.create(nombre='Sede Única', activa=True, configuracion=None)

        resuelta, sede_resuelta = resolver_configuracion_institucional(sede=sede)
        self.assertEqual(resuelta.id, config.id)
        self.assertEqual(sede_resuelta.id, sede.id)

        datos = construir_datos_colegio(sede=sede)
        self.assertEqual(datos['nombre_colegio'], 'U.E. Colegio Único')
        self.assertEqual(datos['direccion_colegio'], 'Av. Bolívar 45')
        self.assertEqual(datos['direccion'], 'Av. Bolívar 45')

    def test_sin_exposicion_accidental_entre_sedes(self):
        config_a = _crear_config_sistema(
            'Colegio Sede Norte',
            rif='J-50000001-1',
            direccion='Av. Norte 100',
        )
        sede_a = Sede.objects.create(
            nombre='Sede Norte',
            rif='J-50000001-1',
            direccion='Av. Norte 100',
            activa=True,
            configuracion=config_a,
        )
        sede_b = Sede.objects.create(
            nombre='Sede Sur',
            rif='J-50000002-2',
            direccion='Av. Sur 200',
            telefono='0261-8880000',
            correo='sur@colegio.edu.ve',
            municipio='Maracaibo',
            estado='Zulia',
            activa=True,
            configuracion=None,
        )
        PermisoSede.objects.create(user=self.user, sede=sede_a, rol='director', activo=True)
        PermisoSede.objects.create(user=self.user, sede=sede_b, rol='director', activo=True)

        alumno_b, lapso_b = self._crear_escenario_boletin(sede=sede_b, cedula='E-BOL-300')

        # El alumno de Sede Sur NO debe heredar ConfiguracionSistema de Sede Norte
        resuelta_b, _ = resolver_configuracion_institucional(alumno=alumno_b)
        self.assertIsNone(resuelta_b)

        resp = self.client.get('/api/academico/boletin/', {
            'alumno_id': alumno_b.id,
            'lapso_id': lapso_b.id,
        })
        self.assertEqual(resp.status_code, 200, resp.content)

        colegio = resp.data['colegio']
        self.assertEqual(colegio['nombre_colegio'], 'Sede Sur')
        self.assertEqual(colegio['rif'], 'J-50000002-2')
        self.assertEqual(colegio['direccion_colegio'], 'Av. Sur 200')
        self.assertEqual(colegio['direccion'], 'Av. Sur 200')
        self.assertEqual(colegio['telefono'], '0261-8880000')
        self.assertEqual(colegio['correo'], 'sur@colegio.edu.ve')
        self.assertNotIn('Norte', colegio['nombre_colegio'])
        self.assertNotEqual(colegio['rif'], config_a.rif)

    def test_endpoint_configuracion_soporta_sede_sin_fugas_cruzadas(self):
        config_a = _crear_config_sistema('Colegio Sede A', rif='J-60000001-1', direccion='Av. A')
        sede_a = Sede.objects.create(nombre='Sede A', activa=True, configuracion=config_a)
        sede_b = Sede.objects.create(nombre='Sede B', activa=True, configuracion=None)
        PermisoSede.objects.create(user=self.user, sede=sede_a, rol='director', activo=True)
        PermisoSede.objects.create(user=self.user, sede=sede_b, rol='director', activo=True)

        resp_a = self.client.get('/api/secretaria/configuracion/', {'sede': sede_a.id})
        self.assertEqual(resp_a.status_code, 200, resp_a.content)
        self.assertEqual(resp_a.data['nombre_colegio'], 'Colegio Sede A')

        resp_b = self.client.get('/api/secretaria/configuracion/', {'sede': sede_b.id})
        self.assertEqual(resp_b.status_code, 200, resp_b.content)
        self.assertEqual(resp_b.data, {})

    def test_obtener_alumnos_seccion_incluye_inscritos_y_asignados_en_periodo_activo(self):
        from academico.boletines_services import obtener_alumnos_seccion
        from academico.models import GradoSeccion
        from secretaria.models import ConfiguracionGrado, Inscripcion

        sede = Sede.objects.create(nombre='Sede Matricula', activa=True)
        periodo = PeriodoEscolar.objects.create(
            sede=sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 15),
            fecha_fin=date(2027, 7, 15),
            estado='activo',
        )
        grado = GradoSeccion.objects.create(periodo=periodo, nombre='1er Año Test')
        ConfiguracionGrado.objects.create(grado=grado, grado_seccion='1er Año Test', cupos_maximos=50)

        # 2 alumnos con Inscripcion formal + 2 asignados directo a grado_seccion (sin Inscripcion)
        inscritos = []
        for idx in range(2):
            al = Alumno.objects.create(
                cedula_escolar=f'E-INSC-{idx}',
                nombre=f'Inscrito{idx}',
                apellido='Perez',
                grado_seccion='1er Año Test',
                representante=self.representante,
                sede=sede,
            )
            Inscripcion.objects.create(
                alumno=al,
                periodo=periodo,
                grado=grado,
                sede=sede,
                periodo_escolar='2026-2027',
                grado_seccion='1er Año Test',
                tipo_ingreso='regular',
                usuario_registro=self.user,
            )
            inscritos.append(al.id)

        asignados = []
        for idx in range(2):
            al = Alumno.objects.create(
                cedula_escolar=f'E-ASIG-{idx}',
                nombre=f'Asignado{idx}',
                apellido='Gomez',
                grado_seccion='1er Año Test',
                representante=self.representante,
                sede=sede,
            )
            asignados.append(al.id)

        resultado_ids = list(obtener_alumnos_seccion(periodo, grado).values_list('id', flat=True))
        self.assertEqual(set(resultado_ids), set(inscritos + asignados))
        self.assertEqual(len(resultado_ids), 4)
