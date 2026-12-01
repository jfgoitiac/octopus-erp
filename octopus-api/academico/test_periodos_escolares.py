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


class SincronizacionPeriodoDesdeConfiguracionTest(TestCase):
    def setUp(self):
        self.sede = Sede.objects.create(nombre='Sede Principal')
        self.user = get_user_model().objects.create_user(username='director-sync', password='segura')
        self.user.perfil.rol = 'director'
        self.user.perfil.save(update_fields=['rol'])
        PermisoSede.objects.create(user=self.user, sede=self.sede, rol='director', activo=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_guardar_configuracion_crea_periodo_activo_si_no_hay_ninguno(self):
        response = self.client.post(
            '/api/secretaria/configuracion/',
            {
                'periodo_escolar_activo': '2026-2027',
                'fecha_inicio_ano_escolar': '2026-09-01',
                'fecha_fin_ano_escolar': '2027-08-01',
                'fecha_inicio_inscripciones': '2026-07-06',
                'fecha_fin_inscripciones': '2026-11-06',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['periodo_escolar_sync']['accion'], 'creado_activo')
        periodo = PeriodoEscolar.objects.get(sede=self.sede, nombre='2026-2027')
        self.assertEqual(periodo.estado, 'activo')
        self.assertEqual(periodo.fecha_inicio, date(2026, 9, 1))
        self.assertEqual(periodo.fecha_fin, date(2027, 8, 1))

    def test_guardar_configuracion_actualiza_fechas_del_mismo_periodo(self):
        PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 7, 31),
            estado='activo',
        )

        response = self.client.post(
            '/api/secretaria/configuracion/',
            {
                'periodo_escolar_activo': '2026-2027',
                'fecha_inicio_ano_escolar': '2026-09-15',
                'fecha_fin_ano_escolar': '2027-08-01',
                'fecha_inicio_inscripciones': '2026-07-06',
                'fecha_fin_inscripciones': '2026-11-06',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['periodo_escolar_sync']['accion'], 'actualizado')
        periodo = PeriodoEscolar.objects.get(sede=self.sede, nombre='2026-2027')
        self.assertEqual(periodo.fecha_inicio, date(2026, 9, 15))
        self.assertEqual(periodo.fecha_fin, date(2027, 8, 1))

    def test_nuevo_periodo_con_otro_activo_se_crea_como_planificado(self):
        anterior = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 7, 31),
            estado='activo',
        )

        response = self.client.post(
            '/api/secretaria/configuracion/',
            {
                'periodo_escolar_activo': '2027-2028',
                'fecha_inicio_ano_escolar': '2027-09-01',
                'fecha_fin_ano_escolar': '2028-07-31',
                'fecha_inicio_inscripciones': '2027-06-01',
                'fecha_fin_inscripciones': '2027-08-31',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        sync = response.data['periodo_escolar_sync']
        self.assertEqual(sync['accion'], 'creado_planificado')
        self.assertEqual(sync['periodo_activo_actual'], '2026-2027')
        anterior.refresh_from_db()
        self.assertEqual(anterior.estado, 'activo')
        nuevo = PeriodoEscolar.objects.get(sede=self.sede, nombre='2027-2028')
        self.assertEqual(nuevo.estado, 'planificado')

    def test_fechas_solapadas_reporta_conflicto_sin_romper_guardado(self):
        PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 8, 1),
            estado='activo',
        )

        response = self.client.post(
            '/api/secretaria/configuracion/',
            {
                'periodo_escolar_activo': '2027-2028',
                'fecha_inicio_ano_escolar': '2027-07-15',
                'fecha_fin_ano_escolar': '2028-07-31',
                'fecha_inicio_inscripciones': '2027-06-01',
                'fecha_fin_inscripciones': '2027-08-31',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['periodo_escolar_sync']['accion'], 'conflicto_fechas')
        self.assertFalse(PeriodoEscolar.objects.filter(sede=self.sede, nombre='2027-2028').exists())

    def test_activar_periodo_sincroniza_fechas_en_configuracion(self):
        ConfiguracionSistema.objects.create(
            periodo_escolar_activo='2026-2027',
            fecha_inicio_ano_escolar=date(2026, 9, 1),
            fecha_fin_ano_escolar=date(2027, 7, 31),
            fecha_inicio_inscripciones=date(2026, 6, 1),
            fecha_fin_inscripciones=date(2026, 8, 31),
        )
        periodo = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2027-2028',
            fecha_inicio=date(2027, 9, 10),
            fecha_fin=date(2028, 7, 25),
            estado='planificado',
        )

        response = self.client.post(f'/api/academico/periodos-escolares/{periodo.id}/activar/')

        self.assertEqual(response.status_code, 200)
        cfg = ConfiguracionSistema.objects.first()
        self.assertEqual(cfg.periodo_escolar_activo, '2027-2028')
        self.assertEqual(cfg.fecha_inicio_ano_escolar, date(2027, 9, 10))
        self.assertEqual(cfg.fecha_fin_ano_escolar, date(2028, 7, 25))

    def test_migracion_de_datos_crea_periodo_faltante_e_idempotente(self):
        from importlib import import_module
        from django.apps import apps

        ConfiguracionSistema.objects.create(
            periodo_escolar_activo='2026-2027',
            fecha_inicio_ano_escolar=date(2026, 9, 1),
            fecha_fin_ano_escolar=date(2027, 8, 1),
            fecha_inicio_inscripciones=date(2026, 7, 6),
            fecha_fin_inscripciones=date(2026, 11, 6),
        )
        migracion = import_module('academico.migrations.0028_sincronizar_periodo_desde_configuracion')
        migracion.sincronizar_periodos_existentes(apps, None)
        migracion.sincronizar_periodos_existentes(apps, None)

        periodos = PeriodoEscolar.objects.filter(sede=self.sede, nombre='2026-2027')
        self.assertEqual(periodos.count(), 1)
        self.assertEqual(periodos.first().estado, 'activo')

    def test_guardar_configuracion_sin_sedes_crea_sede_principal_y_periodo(self):
        PermisoSede.objects.all().delete()
        Sede.objects.all().delete()

        response = self.client.post(
            '/api/secretaria/configuracion/',
            {
                'nombre_colegio': 'U.E. Colegio Prueba',
                'periodo_escolar_activo': '2026-2027',
                'fecha_inicio_ano_escolar': '2026-09-01',
                'fecha_fin_ano_escolar': '2027-08-01',
                'fecha_inicio_inscripciones': '2026-07-06',
                'fecha_fin_inscripciones': '2026-11-06',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['periodo_escolar_sync']['accion'], 'creado_activo')
        sede = Sede.objects.get(nombre='U.E. Colegio Prueba')
        periodo = PeriodoEscolar.objects.get(sede=sede, nombre='2026-2027')
        self.assertEqual(periodo.estado, 'activo')

        # Y el endpoint de sedes devuelve esa única sede aunque el usuario no tenga PermisoSede
        sedes_res = self.client.get('/api/multisede/sedes/')
        self.assertEqual(sedes_res.status_code, 200)
        self.assertEqual(len(sedes_res.data), 1)
        self.assertEqual(sedes_res.data[0]['id'], sede.id)

    def test_migracion_0029_crea_sede_y_periodo_cuando_no_hay_sedes(self):
        from importlib import import_module
        from django.apps import apps

        PermisoSede.objects.all().delete()
        Sede.objects.all().delete()
        ConfiguracionSistema.objects.create(
            nombre_colegio='Colegio Migracion',
            periodo_escolar_activo='2026-2027',
            fecha_inicio_ano_escolar=date(2026, 9, 1),
            fecha_fin_ano_escolar=date(2027, 8, 1),
            fecha_inicio_inscripciones=date(2026, 7, 6),
            fecha_fin_inscripciones=date(2026, 11, 6),
        )

        migracion = import_module('academico.migrations.0029_asegurar_sede_y_periodo_principal')
        migracion.asegurar_sede_y_periodo_principal(apps, None)
        migracion.asegurar_sede_y_periodo_principal(apps, None)

        sede = Sede.objects.get(nombre='Colegio Migracion')
        periodos = PeriodoEscolar.objects.filter(sede=sede, nombre='2026-2027')
        self.assertEqual(periodos.count(), 1)
        self.assertEqual(periodos.first().estado, 'activo')

    def test_crear_periodo_sin_enviar_sede_usa_sede_principal(self):
        PermisoSede.objects.all().delete()
        Sede.objects.all().delete()

        response = self.client.post(
            '/api/academico/periodos-escolares/',
            {
                'nombre': '2026-2027',
                'fecha_inicio': '2026-09-01',
                'fecha_fin': '2027-08-01',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(PeriodoEscolar.objects.filter(nombre='2026-2027').count(), 1)

    def test_secciones_lapsos_y_materias_legacy_se_resuelven_para_el_periodo(self):
        from importlib import import_module
        from django.apps import apps
        from secretaria.models import ConfiguracionGrado
        from .models import GradoSeccion, Materia

        ConfiguracionGrado.objects.create(grado_seccion='1er Grado A', cupos_maximos=30)
        lapso_legacy = Lapso.objects.create(
            nombre='1er Lapso',
            periodo_escolar='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2026, 12, 15),
            activo=True,
        )
        materia_legacy = Materia.objects.create(
            nombre='Matemática',
            codigo='MAT-1A',
            grado_seccion='1er Grado A',
        )
        periodo = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 8, 1),
            estado='activo',
        )

        # 1. Antes de migrar, los endpoints ya resuelven grados, lapsos y materias legacy
        secciones_res = self.client.get(f'/api/academico/secciones/?periodo_id={periodo.id}&activo=true')
        self.assertEqual(secciones_res.status_code, 200)
        seccion_creada = next((s for s in secciones_res.data if s['nombre'] == '1er Grado A'), None)
        self.assertIsNotNone(seccion_creada)
        seccion_id = seccion_creada['id']

        lapsos_res = self.client.get(f'/api/academico/lapsos/?periodo_id={periodo.id}')
        self.assertEqual(lapsos_res.status_code, 200)
        self.assertEqual([l['id'] for l in lapsos_res.data], [lapso_legacy.id])

        materias_res = self.client.get(f'/api/academico/materias/?periodo_id={periodo.id}&seccion_id={seccion_id}')
        self.assertEqual(materias_res.status_code, 200)
        self.assertEqual([m['id'] for m in materias_res.data], [materia_legacy.id])

        # 2. Y la migración 0030 reconcilia de forma idempotente en BD
        lapso_legacy.refresh_from_db()
        materia_legacy.refresh_from_db()
        migracion = import_module('academico.migrations.0030_reconciliar_grados_lapsos_materias_periodo')
        migracion.reconciliar_grados_lapsos_materias(apps, None)
        lapso_legacy.refresh_from_db()
        materia_legacy.refresh_from_db()
        self.assertEqual(lapso_legacy.periodo_id, periodo.id)
        self.assertEqual(materia_legacy.periodo_id, periodo.id)
        self.assertEqual(materia_legacy.grado_id, GradoSeccion.objects.get(periodo=periodo, nombre='1er Grado A').id)

    def test_docente_puede_pasar_asistencia_y_migracion_0031_reconcilia_alumnos_y_docentes(self):
        from importlib import import_module
        from django.apps import apps
        from django.utils import timezone
        from secretaria.models import Alumno, Representante
        from .models import Docente, GradoSeccion, Materia

        rep = Representante.objects.create(
            cedula='V-10000001', nombre='Ana', apellido='Perez',
            telefono='04141234567', correo='ana@example.com', direccion='Dir',
        )
        # Crear alumno y docente y forzar sede_id=None simulando datos legacy en producción
        alumno = Alumno.objects.create(
            representante=rep,
            nombre='Carlos', apellido='Perez',
            cedula_escolar='CE-10000001',
            fecha_nacimiento=date(2015, 5, 1),
            genero='masculino',
            grado_seccion='1er Grado A',
        )
        Alumno.todos.filter(pk=alumno.pk).update(sede=None)
        alumno.refresh_from_db()
        self.assertIsNone(alumno.sede_id)

        user_doc = get_user_model().objects.create_user(username='docente-lista', password='segura')
        user_doc.perfil.rol = 'docente'
        user_doc.perfil.save(update_fields=['rol'])
        docente = Docente.objects.create(user=user_doc)
        Docente.objects.filter(pk=docente.pk).update(sede=None)
        docente.refresh_from_db()
        self.assertIsNone(docente.sede_id)

        periodo = PeriodoEscolar.objects.create(
            sede=self.sede,
            nombre='2026-2027',
            fecha_inicio=date(2026, 9, 1),
            fecha_fin=date(2027, 8, 1),
            estado='activo',
        )
        grado = GradoSeccion.objects.create(
            periodo=periodo, nombre='1er Grado A', codigo='1ER_GRADO_A', activo=True,
        )
        materia = Materia.objects.create(
            nombre='Lenguaje', codigo='LEN-1A', grado_seccion='1er Grado A',
            docente=user_doc, sede=self.sede, periodo=periodo, grado=grado,
        )

        # Escoger una fecha lectiva válida dentro del período y <= hoy
        hoy = timezone.localdate()
        fecha_clase = min(hoy, date(2026, 12, 1))
        while fecha_clase.weekday() >= 5:
            fecha_clase = date.fromordinal(fecha_clase.toordinal() - 1)

        doc_client = APIClient()
        doc_client.force_authenticate(user_doc)

        # 1. Incluso antes de 0031, el docente puede listar y guardar asistencia en modo single-sede
        res_get = doc_client.get(
            f'/api/academico/asistencia/?grado_seccion=1er+Grado+A&fecha={fecha_clase.isoformat()}&seccion_id={grado.id}&periodo_id={periodo.id}'
        )
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual([r['alumno_id'] for r in res_get.data], [alumno.id])

        res_post = doc_client.post(
            '/api/academico/asistencia/',
            {
                'grado_seccion': '1er Grado A',
                'seccion_id': grado.id,
                'periodo_id': periodo.id,
                'fecha': fecha_clase.isoformat(),
                'version': 0,
                'registros': [{'alumno_id': alumno.id, 'estado': 'P', 'observacion': ''}],
            },
            format='json',
        )
        self.assertEqual(res_post.status_code, 200)

        # 2. Migración 0031 asigna sede principal a Alumno y Docente legacy
        migracion = import_module('academico.migrations.0031_reconciliar_sede_alumnos_docentes')
        migracion.reconciliar_sede_alumnos_docentes(apps, None)
        alumno.refresh_from_db()
        docente.refresh_from_db()
        self.assertEqual(alumno.sede_id, self.sede.id)
        self.assertEqual(docente.sede_id, self.sede.id)

        # 3. Notas y asignación de materias funcionan sin errores de sede
        res_asig = self.client.put(
            f'/api/academico/docentes/{docente.id}/asignar-materias/',
            {'materias': [materia.id]},
            format='json',
        )
        self.assertEqual(res_asig.status_code, 200)

        # 4. Nuevos alumnos y docentes heredan automáticamente la sede única al crearse
        nuevo_alumno = Alumno.objects.create(
            representante=rep,
            nombre='Maria', apellido='Perez',
            cedula_escolar='CE-10000002',
            fecha_nacimiento=date(2016, 5, 1),
            genero='femenino',
            grado_seccion='1er Grado A',
        )
        self.assertEqual(nuevo_alumno.sede_id, self.sede.id)
