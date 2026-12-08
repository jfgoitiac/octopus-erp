from datetime import timedelta, timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from multisede.models import Sede

from .boletines_serializers import (
    ConfiguracionBoletinPatchSerializer,
    ExcepcionNoEvaluadoCreateSerializer,
    ExcepcionNoEvaluadoRevokeSerializer,
    LoteBoletinCreateSerializer,
    LoteBoletinEstudiantesPatchSerializer,
    LoteBoletinReabrirSerializer,
    LoteBoletinRegistrarDescargaSerializer,
    ObservacionesBoletinPutSerializer,
    OrdenMateriaBoletinPutSerializer,
    ProfesoresGuiaPutSerializer,
    aplanar_errores_serializer,
    nombre_usuario,
    serializar_auditoria_lote_boletin,
    serializar_configuracion_boletin,
    serializar_excepcion_ne,
    serializar_lote_boletin_estudiante,
    serializar_lote_boletin_resumen,
    serializar_version_lote_boletin,
)
from .boletines_services import (
    _obtener_alumnos_incluidos_lote,
    construir_datos_pdf_lote,
    evaluar_completitud_seccion,
    obtener_alumnos_seccion,
    obtener_materias_activas_grado,
    recalcular_estado_lote,
    registrar_auditoria_lote,
    sincronizar_estudiantes_lote,
)
from .models import (
    AuditoriaLoteBoletin,
    ConfiguracionBoletin,
    Docente,
    ExcepcionNoEvaluado,
    GradoSeccion,
    Lapso,
    LoteBoletin,
    LoteBoletinEstudiante,
    Materia,
    ObservacionBoletin,
    OrdenMateriaBoletin,
    PeriodoEscolar,
    ProfesorGuiaSeccion,
    VersionLoteBoletin,
)
from .permissions import (
    CanAprobarPublicarBoletines,
    CanGestionBoletines,
    CanObservacionesBoletin,
    ROLES_BOLETINES_GESTION,
    es_profesor_guia_seccion,
    sede_permitida,
    sedes_academicas_ids,
    tiene_rol,
)


NIVEL_HABILITADO = 'media_general'


def _error_400(mensaje, campos=None):
    return Response(
        {'error': mensaje, 'campos': campos or {}},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _error_403():
    return Response(
        {'detail': 'No tiene permisos para realizar esta acción.'},
        status=status.HTTP_403_FORBIDDEN,
    )


def _error_404(mensaje='Recurso no encontrado.'):
    return Response({'error': mensaje}, status=status.HTTP_404_NOT_FOUND)


def _parse_int_param(valor, campo):
    if valor in (None, ''):
        return None, _error_400(
            f'El parámetro {campo} es obligatorio.',
            {campo: 'Este campo es obligatorio.'},
        )
    try:
        return int(valor), None
    except (TypeError, ValueError):
        return None, _error_400(
            f'El parámetro {campo} debe ser un número entero.',
            {campo: 'Debe ser un entero válido.'},
        )


def _resolver_sede_configuracion(user, raw_sede_id):
    """Resuelve la sede objetivo aplicando fail-closed en entornos multi-sede.

    Retorna ``(sede_o_none, error_response_o_none)``.
    """
    if raw_sede_id not in (None, ''):
        try:
            sede_id = int(raw_sede_id)
        except (TypeError, ValueError):
            return None, _error_400(
                'El parámetro sede debe ser un número entero.',
                {'sede': 'Debe ser un entero válido.'},
            )
        sede = Sede.objects.filter(pk=sede_id, activa=True).first()
        if sede is None:
            return None, _error_404('Sede no encontrada.')
        if not sede_permitida(user, sede.id):
            return None, _error_403()
        return sede, None

    ids = sedes_academicas_ids(user)
    if ids is None:
        sedes_activas = list(Sede.objects.filter(activa=True).order_by('id')[:2])
        if len(sedes_activas) == 1:
            return sedes_activas[0], None
        return None, None

    if len(ids) == 0:
        return None, _error_403()
    if len(ids) == 1:
        sede = Sede.objects.filter(pk=ids[0], activa=True).first()
        if sede is None:
            return None, _error_403()
        return sede, None
    return None, _error_400(
        'Debe especificar la sede para esta operación.',
        {'sede': 'Seleccione una sede.'},
    )


def _resolver_periodo_y_grado(user, periodo_id, grado_id=None, *, grado_requerido=True):
    """Resuelve ``(periodo, grado)`` verificando pertenencia y permisos de sede."""
    periodo = PeriodoEscolar.objects.select_related('sede').filter(pk=periodo_id).first()
    if periodo is None:
        return None, None, _error_404('Período escolar no encontrado.')
    if not sede_permitida(user, periodo.sede_id):
        return None, None, _error_403()

    if grado_id is None:
        if grado_requerido:
            return None, None, _error_400(
                'El parámetro grado_id es obligatorio.',
                {'grado_id': 'Este campo es obligatorio.'},
            )
        return periodo, None, None

    grado = (
        GradoSeccion.objects.select_related('periodo', 'periodo__sede')
        .filter(pk=grado_id)
        .first()
    )
    if grado is None:
        return None, None, _error_404('Grado/sección no encontrado.')
    if not sede_permitida(user, grado.periodo.sede_id):
        return None, None, _error_403()
    if grado.periodo_id != periodo.id:
        return None, None, _error_400(
            'El grado no pertenece al período escolar seleccionado.',
            {'grado_id': 'El grado no corresponde al período indicado.'},
        )
    return periodo, grado, None


def _normalizar_dt(dt):
    if dt is None:
        return None
    if timezone.is_naive(dt):
        return timezone.make_aware(dt, dt_timezone.utc)
    return dt.astimezone(dt_timezone.utc)


def _construir_respuesta_orden_materias(periodo, grado):
    materias = list(obtener_materias_activas_grado(periodo, grado))
    ordenes_map = {
        om.materia_id: om
        for om in OrdenMateriaBoletin.objects.filter(periodo=periodo, grado=grado)
    }

    configuradas = []
    no_configuradas = []
    for mat in materias:
        om = ordenes_map.get(mat.id)
        item = {
            'materia_id': mat.id,
            'codigo': mat.codigo,
            'nombre': mat.nombre,
            'tipo_evaluacion': mat.tipo_evaluacion,
            'cuenta_para_promedio': mat.cuenta_para_promedio,
            'docente_nombre': nombre_usuario(mat.docente),
            'orden': om.orden if om else 0,
            'visible': om.visible if om else True,
            'configurada': om is not None,
        }
        if om is not None:
            configuradas.append(item)
        else:
            no_configuradas.append(item)

    configuradas.sort(key=lambda x: (x['orden'], x['nombre'].lower(), x['materia_id']))
    no_configuradas.sort(key=lambda x: (x['nombre'].lower(), x['materia_id']))

    siguiente_orden = max((x['orden'] for x in configuradas), default=0) + 1
    for item in no_configuradas:
        item['orden'] = siguiente_orden
        siguiente_orden += 1

    return {
        'periodo_id': periodo.id,
        'grado_id': grado.id,
        'grado_nombre': grado.nombre,
        'materias': configuradas + no_configuradas,
    }


def _construir_respuesta_profesores_guia(periodo, grado=None):
    qs = ProfesorGuiaSeccion.objects.filter(
        periodo=periodo, activo=True
    ).select_related('docente', 'docente__user', 'grado')
    if grado is not None:
        qs = qs.filter(grado=grado)

    guias = []
    for registro in qs:
        docente = registro.docente
        guias.append({
            'id': registro.id,
            'grado_id': registro.grado_id,
            'grado_nombre': registro.grado.nombre,
            'docente_id': docente.id,
            'user_id': docente.user_id,
            'nombre_completo': nombre_usuario(docente.user),
            'especialidad': docente.especialidad,
            'es_principal': registro.es_principal,
            'activo': registro.activo,
        })

    return {
        'periodo_id': periodo.id,
        'grado_id': grado.id if grado is not None else None,
        'guias': guias,
    }


class ConfiguracionBoletinView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request):
        nivel = (request.query_params.get('nivel') or NIVEL_HABILITADO).strip()
        if nivel != NIVEL_HABILITADO:
            return _error_400(
                "Solo el nivel 'media_general' está habilitado en esta fase.",
                {'nivel': 'Nivel no habilitado para configuración.'},
            )

        raw_sede = request.query_params.get('sede')
        if raw_sede in (None, ''):
            raw_sede = request.query_params.get('sede_id')
        sede, error = _resolver_sede_configuracion(request.user, raw_sede)
        if error:
            return error

        sede_id = sede.id if sede else None
        config = (
            ConfiguracionBoletin.objects.select_related('actualizado_por')
            .filter(sede_id=sede_id, nivel=nivel)
            .first()
        )
        return Response(
            serializar_configuracion_boletin(config, sede_id=sede_id, nivel=nivel)
        )

    def patch(self, request):
        serializer = ConfiguracionBoletinPatchSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de configuración inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        nivel = (data.get('nivel') or NIVEL_HABILITADO).strip()
        if nivel != NIVEL_HABILITADO:
            return _error_400(
                "Solo el nivel 'media_general' está habilitado en esta fase.",
                {'nivel': 'Nivel no habilitado para configuración.'},
            )

        raw_sede = data.get('sede_id')
        if raw_sede is None:
            raw_sede = data.get('sede')
        if raw_sede is None:
            raw_sede = request.query_params.get('sede') or request.query_params.get('sede_id')

        sede, error = _resolver_sede_configuracion(request.user, raw_sede)
        if error:
            return error
        sede_id = sede.id if sede else None

        try:
            with transaction.atomic():
                # No encadenar select_related sobre FKs nullable (actualizado_por)
                # con select_for_update(): PostgreSQL rechaza FOR UPDATE sobre el
                # lado nullable de un LEFT OUTER JOIN con NotSupportedError.
                config = (
                    ConfiguracionBoletin.objects.select_for_update()
                    .filter(sede_id=sede_id, nivel=nivel)
                    .first()
                )

                # Control de concurrencia optimista (actualizado_en_esperado -> 409)
                if 'actualizado_en_esperado' in request.data:
                    esperado_raw = data.get('actualizado_en_esperado')
                    if esperado_raw in (None, ''):
                        if config is not None:
                            return Response(
                                {
                                    'error': 'La configuración fue creada o modificada por otro usuario.',
                                    'codigo': 'VERSION_CONFLICT',
                                    'actualizado_en_actual': config.actualizado_en.isoformat(),
                                },
                                status=status.HTTP_409_CONFLICT,
                            )
                    else:
                        esperado_dt = parse_datetime(esperado_raw)
                        if esperado_dt is None:
                            return _error_400(
                                'Formato de actualizado_en_esperado inválido.',
                                {'actualizado_en_esperado': 'Debe ser una fecha ISO-8601 válida.'},
                            )
                        if config is None or _normalizar_dt(config.actualizado_en) != _normalizar_dt(esperado_dt):
                            return Response(
                                {
                                    'error': 'La configuración fue modificada por otro usuario. Recargue antes de guardar.',
                                    'codigo': 'VERSION_CONFLICT',
                                    'actualizado_en_actual': (
                                        config.actualizado_en.isoformat() if config else None
                                    ),
                                },
                                status=status.HTTP_409_CONFLICT,
                            )

                if config is None:
                    config = ConfiguracionBoletin(sede_id=sede_id, nivel=nivel)

                for campo in ('titulo_encabezado', 'subtitulo_encabezado', 'pie_pagina'):
                    if campo in data:
                        setattr(config, campo, data[campo])

                firmante = data.get('firmante')
                if firmante is not None:
                    if 'cargo' in firmante:
                        config.firmante_cargo = firmante['cargo']
                    if 'nombres' in firmante:
                        config.firmante_nombres = firmante['nombres']
                    if 'apellidos' in firmante:
                        config.firmante_apellidos = firmante['apellidos']
                    if 'cedula' in firmante:
                        config.firmante_cedula = firmante['cedula']

                # Validar regla de firmante: cargo requerido si hay nombres o apellidos
                tiene_nombre_firmante = bool(
                    (config.firmante_nombres or '').strip()
                    or (config.firmante_apellidos or '').strip()
                )
                if tiene_nombre_firmante and not (config.firmante_cargo or '').strip():
                    return _error_400(
                        'Datos de firmante inválidos.',
                        {
                            'firmante.cargo': (
                                'El cargo del firmante es obligatorio si se indican nombres o apellidos.'
                            )
                        },
                    )

                indicadores = data.get('indicadores')
                if indicadores is not None:
                    for campo in (
                        'mostrar_inasistencias',
                        'mostrar_retardos',
                        'mostrar_observaciones',
                        'mostrar_posicion_seccion',
                        'mostrar_promedio_seccion',
                    ):
                        if campo in indicadores:
                            setattr(config, campo, indicadores[campo])

                prev_actualizado_en = config.actualizado_en if config.pk else None
                config.actualizado_por = request.user
                config.save()
                if prev_actualizado_en is not None and config.actualizado_en <= prev_actualizado_en:
                    nuevo_ts = prev_actualizado_en + timedelta(microseconds=1)
                    ConfiguracionBoletin.objects.filter(pk=config.pk).update(actualizado_en=nuevo_ts)
                    config.actualizado_en = nuevo_ts
        except IntegrityError:
            return Response(
                {
                    'error': 'La configuración fue creada o modificada por otro usuario. Recargue antes de guardar.',
                    'codigo': 'VERSION_CONFLICT',
                },
                status=status.HTTP_409_CONFLICT,
            )

        config.refresh_from_db()
        return Response(
            serializar_configuracion_boletin(config, sede_id=sede_id, nivel=nivel)
        )


class OrdenMateriasBoletinView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request):
        periodo_id, err = _parse_int_param(request.query_params.get('periodo_id'), 'periodo_id')
        if err:
            return err
        grado_id, err = _parse_int_param(request.query_params.get('grado_id'), 'grado_id')
        if err:
            return err

        periodo, grado, err = _resolver_periodo_y_grado(
            request.user, periodo_id, grado_id, grado_requerido=True
        )
        if err:
            return err

        return Response(_construir_respuesta_orden_materias(periodo, grado))

    def put(self, request):
        serializer = OrdenMateriaBoletinPutSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de orden de materias inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        periodo, grado, err = _resolver_periodo_y_grado(
            request.user, data['periodo_id'], data['grado_id'], grado_requerido=True
        )
        if err:
            return err

        items = data['materias']
        vistos = set()
        for item in items:
            mid = item['materia_id']
            if mid in vistos:
                return _error_400(
                    'No se permiten materias duplicadas en la solicitud.',
                    {'materias': f'La materia {mid} está repetida.'},
                )
            vistos.add(mid)

        materias_validas_ids = set(
            obtener_materias_activas_grado(periodo, grado).values_list('id', flat=True)
        )
        ajenas = [mid for mid in vistos if mid not in materias_validas_ids]
        if ajenas:
            # Si alguna materia pertenece a una sede no permitida -> 403
            for mat in Materia.objects.filter(pk__in=ajenas).only('id', 'sede_id'):
                if mat.sede_id is not None and not sede_permitida(request.user, mat.sede_id):
                    return _error_403()
            return _error_400(
                'Una o más materias no pertenecen al grado y período seleccionados.',
                {'materias': f'IDs inválidos para la sección: {sorted(ajenas)}'},
            )

        # Normalizar orden 1..N respetando el orden recibido
        items_ordenados = sorted(
            enumerate(items),
            key=lambda par: (
                par[1].get('orden', par[0] + 1),
                par[0],
            ),
        )

        with transaction.atomic():
            existentes = {
                om.materia_id: om
                for om in OrdenMateriaBoletin.objects.select_for_update().filter(
                    periodo=periodo, grado=grado
                )
            }
            for orden_normalizado, (_, item) in enumerate(items_ordenados, start=1):
                mid = item['materia_id']
                visible = item.get('visible', True)
                registro = existentes.get(mid)
                if registro is None:
                    OrdenMateriaBoletin.objects.create(
                        sede_id=periodo.sede_id,
                        periodo=periodo,
                        grado=grado,
                        materia_id=mid,
                        orden=orden_normalizado,
                        visible=visible,
                        actualizado_por=request.user,
                    )
                else:
                    registro.sede_id = periodo.sede_id
                    registro.orden = orden_normalizado
                    registro.visible = visible
                    registro.actualizado_por = request.user
                    registro.save()

        return Response(_construir_respuesta_orden_materias(periodo, grado))


class ProfesoresGuiaBoletinView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request):
        periodo_id, err = _parse_int_param(request.query_params.get('periodo_id'), 'periodo_id')
        if err:
            return err

        raw_grado = request.query_params.get('grado_id')
        grado_id = None
        if raw_grado not in (None, ''):
            grado_id, err = _parse_int_param(raw_grado, 'grado_id')
            if err:
                return err

        periodo, grado, err = _resolver_periodo_y_grado(
            request.user, periodo_id, grado_id, grado_requerido=False
        )
        if err:
            return err

        return Response(_construir_respuesta_profesores_guia(periodo, grado))

    def put(self, request):
        serializer = ProfesoresGuiaPutSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de profesores guía inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        periodo, grado, err = _resolver_periodo_y_grado(
            request.user, data['periodo_id'], data['grado_id'], grado_requerido=True
        )
        if err:
            return err

        principal_id = data.get('principal_docente_id')
        adicionales_ids = data.get('adicionales_docente_ids') or []

        if principal_id is None and adicionales_ids:
            return _error_400(
                'No se pueden asignar profesores guía adicionales sin un profesor guía principal.',
                {'principal_docente_id': 'Debe seleccionar un profesor guía principal.'},
            )

        if len(set(adicionales_ids)) != len(adicionales_ids):
            return _error_400(
                'Hay docentes duplicados en profesores guía adicionales.',
                {'adicionales_docente_ids': 'No se permiten docentes duplicados.'},
            )

        if principal_id is not None and principal_id in adicionales_ids:
            return _error_400(
                'El profesor guía principal no puede repetirse en los adicionales.',
                {'adicionales_docente_ids': 'El docente principal ya está incluido.'},
            )

        todos_ids = ([principal_id] if principal_id is not None else []) + list(adicionales_ids)
        if todos_ids:
            docentes = {
                d.id: d
                for d in Docente.objects.select_related('user').filter(pk__in=todos_ids)
            }
            faltantes = [did for did in todos_ids if did not in docentes]
            if faltantes:
                return _error_400(
                    'Uno o más docentes no existen.',
                    {'docentes': f'Docentes no encontrados: {sorted(faltantes)}'},
                )

            es_multisede = Sede.objects.filter(activa=True).count() > 1
            for did in todos_ids:
                doc = docentes[did]
                if doc.sede_id is not None and not sede_permitida(request.user, doc.sede_id):
                    return _error_403()
                if doc.sede_id is not None and doc.sede_id != periodo.sede_id:
                    return _error_400(
                        'El docente no pertenece a la sede del período escolar.',
                        {'docentes': f'El docente {did} pertenece a otra sede.'},
                    )
                if doc.sede_id is None and es_multisede:
                    return _error_400(
                        'El docente no tiene sede asignada para este período.',
                        {'docentes': f'El docente {did} no tiene sede asignada.'},
                    )
                if not doc.activo:
                    return _error_400(
                        'Solo se pueden asignar docentes activos como profesores guía.',
                        {'docentes': f'El docente {did} está inactivo.'},
                    )

        with transaction.atomic():
            existentes = {
                pg.docente_id: pg
                for pg in ProfesorGuiaSeccion.objects.select_for_update().filter(
                    periodo=periodo, grado=grado
                )
            }
            objetivo_set = set(todos_ids)

            # 1. Desactivar los que ya no están en la selección
            for doc_id, registro in existentes.items():
                if doc_id not in objetivo_set and (registro.activo or registro.es_principal):
                    registro.activo = False
                    registro.es_principal = False
                    registro.asignado_por = request.user
                    registro.save()

            # 2. Liberar bandera es_principal de cualquier otro registro antes de promover al nuevo principal
            for doc_id, registro in existentes.items():
                if doc_id != principal_id and registro.es_principal:
                    registro.es_principal = False
                    registro.asignado_por = request.user
                    registro.save()

            # 3. Guardar principal
            if principal_id is not None:
                reg = existentes.get(principal_id)
                if reg is None:
                    ProfesorGuiaSeccion.objects.create(
                        sede_id=periodo.sede_id,
                        periodo=periodo,
                        grado=grado,
                        docente_id=principal_id,
                        es_principal=True,
                        activo=True,
                        asignado_por=request.user,
                    )
                else:
                    reg.sede_id = periodo.sede_id
                    reg.es_principal = True
                    reg.activo = True
                    reg.asignado_por = request.user
                    reg.save()

            # 4. Guardar adicionales
            for doc_id in adicionales_ids:
                reg = existentes.get(doc_id)
                if reg is None:
                    ProfesorGuiaSeccion.objects.create(
                        sede_id=periodo.sede_id,
                        periodo=periodo,
                        grado=grado,
                        docente_id=doc_id,
                        es_principal=False,
                        activo=True,
                        asignado_por=request.user,
                    )
                else:
                    reg.sede_id = periodo.sede_id
                    reg.es_principal = False
                    reg.activo = True
                    reg.asignado_por = request.user
                    reg.save()

        return Response(_construir_respuesta_profesores_guia(periodo, grado))


# ─────────────────────────────────────────────
# BOLETINES DE MEDIA GENERAL — FASE 2
# ─────────────────────────────────────────────
def _resolver_periodo_grado_lapso(user, periodo_id, grado_id, lapso_id):
    """Resuelve ``(periodo, grado, lapso)`` verificando pertenencia y sede."""
    periodo, grado, err = _resolver_periodo_y_grado(
        user, periodo_id, grado_id, grado_requerido=True
    )
    if err:
        return None, None, None, err

    lapso = Lapso.objects.filter(pk=lapso_id).first()
    if lapso is None:
        return None, None, None, _error_404('Lapso no encontrado.')

    if lapso.periodo_id is not None and lapso.periodo_id != periodo.id:
        return None, None, None, _error_400(
            'El lapso no pertenece al período escolar seleccionado.',
            {'lapso_id': 'El lapso no corresponde al período indicado.'},
        )
    if lapso.periodo_id is None and lapso.periodo_escolar != periodo.nombre:
        return None, None, None, _error_400(
            'El lapso no pertenece al período escolar seleccionado.',
            {'lapso_id': 'El lapso no corresponde al período indicado.'},
        )

    return periodo, grado, lapso, None


def _construir_respuesta_observaciones(periodo, grado, lapso, *, puede_editar):
    alumnos = list(obtener_alumnos_seccion(periodo, grado))
    existentes = {
        obs.alumno_id: obs
        for obs in ObservacionBoletin.objects.filter(
            periodo=periodo,
            grado=grado,
            lapso=lapso,
            alumno_id__in=[a.id for a in alumnos],
        ).select_related('actualizado_por')
    }

    observaciones = []
    con_observacion = 0
    en_borrador = 0
    listas = 0

    for alumno in alumnos:
        obs = existentes.get(alumno.id)
        texto = obs.texto if obs is not None else ''
        estado = obs.estado if obs is not None else 'borrador'
        if texto.strip():
            con_observacion += 1
        if obs is not None and estado == 'listo':
            listas += 1
        elif obs is not None and estado == 'borrador':
            en_borrador += 1

        observaciones.append({
            'id': obs.id if obs is not None else None,
            'alumno_id': alumno.id,
            'alumno_nombre': f'{alumno.apellido}, {alumno.nombre}',
            'cedula_escolar': alumno.cedula_escolar or '',
            'texto': texto,
            'estado': estado,
            'version': obs.version if obs is not None else 0,
            'actualizado_por_nombre': (
                nombre_usuario(obs.actualizado_por) if obs is not None else None
            ),
            'actualizado_en': (
                obs.actualizado_en.isoformat()
                if (obs is not None and obs.actualizado_en)
                else None
            ),
        })

    total_estudiantes = len(alumnos)
    faltantes = total_estudiantes - listas
    porcentaje_listo = (
        round(listas / total_estudiantes * 100, 2) if total_estudiantes else 0.0
    )

    return {
        'periodo_id': periodo.id,
        'grado_id': grado.id,
        'grado_nombre': grado.nombre,
        'lapso_id': lapso.id,
        'lapso_nombre': lapso.nombre,
        'puede_editar': puede_editar,
        'resumen': {
            'total_estudiantes': total_estudiantes,
            'con_observacion': con_observacion,
            'en_borrador': en_borrador,
            'listas': listas,
            'faltantes': faltantes,
            'porcentaje_listo': porcentaje_listo,
        },
        'observaciones': observaciones,
    }


class MisSeccionesGuiaView(APIView):
    permission_classes = [CanObservacionesBoletin]

    def get(self, request):
        qs = (
            ProfesorGuiaSeccion.objects.filter(
                docente__user=request.user,
                docente__activo=True,
                activo=True,
            )
            .select_related('periodo', 'grado')
            .order_by('-periodo__fecha_inicio', 'grado__nombre', 'id')
        )

        raw_periodo = request.query_params.get('periodo_id')
        if raw_periodo not in (None, ''):
            periodo_id, err = _parse_int_param(raw_periodo, 'periodo_id')
            if err:
                return err
            qs = qs.filter(periodo_id=periodo_id)

        ids_sede = sedes_academicas_ids(request.user)
        if ids_sede is None:
            registros = list(qs)
        else:
            ids_sede_set = set(ids_sede)
            registros = [
                pg for pg in qs
                if pg.periodo.sede_id is not None and pg.periodo.sede_id in ids_sede_set
            ]

        periodo_ids = {pg.periodo_id for pg in registros}
        lapsos_por_periodo = {}
        if periodo_ids:
            for lapso in Lapso.objects.filter(periodo_id__in=periodo_ids).order_by(
                'fecha_inicio', 'id'
            ):
                lapsos_por_periodo.setdefault(lapso.periodo_id, []).append({
                    'id': lapso.id,
                    'nombre': lapso.nombre,
                    'activo': lapso.activo,
                })

        secciones = []
        for pg in registros:
            lapsos = lapsos_por_periodo.get(pg.periodo_id)
            if lapsos is None:
                lapsos = [
                    {'id': lap.id, 'nombre': lap.nombre, 'activo': lap.activo}
                    for lap in Lapso.objects.filter(
                        periodo__isnull=True, periodo_escolar=pg.periodo.nombre
                    ).order_by('fecha_inicio', 'id')
                ]
            secciones.append({
                'periodo_id': pg.periodo_id,
                'periodo_nombre': pg.periodo.nombre,
                'grado_id': pg.grado_id,
                'grado_nombre': pg.grado.nombre,
                'es_principal': pg.es_principal,
                'lapsos': lapsos,
            })

        return Response({'secciones': secciones})


class ObservacionesBoletinView(APIView):
    permission_classes = [CanObservacionesBoletin]

    def get(self, request):
        periodo_id, err = _parse_int_param(request.query_params.get('periodo_id'), 'periodo_id')
        if err:
            return err
        grado_id, err = _parse_int_param(request.query_params.get('grado_id'), 'grado_id')
        if err:
            return err
        lapso_id, err = _parse_int_param(request.query_params.get('lapso_id'), 'lapso_id')
        if err:
            return err

        periodo, grado, lapso, err = _resolver_periodo_grado_lapso(
            request.user, periodo_id, grado_id, lapso_id
        )
        if err:
            return err

        es_guia = es_profesor_guia_seccion(request.user, periodo.id, grado.id)
        es_gestion = tiene_rol(request.user, ROLES_BOLETINES_GESTION)
        if not es_guia and not es_gestion:
            return _error_403()

        return Response(
            _construir_respuesta_observaciones(
                periodo, grado, lapso, puede_editar=es_guia
            )
        )

    def put(self, request):
        serializer = ObservacionesBoletinPutSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de observaciones inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        periodo, grado, lapso, err = _resolver_periodo_grado_lapso(
            request.user, data['periodo_id'], data['grado_id'], data['lapso_id']
        )
        if err:
            return err

        # Exclusivamente profesor guía activo de esta sección
        if not es_profesor_guia_seccion(request.user, periodo.id, grado.id):
            return _error_403()

        items = data['observaciones']
        marcar_listo = bool(data.get('marcar_listo', False))

        vistos = set()
        for item in items:
            aid = item['alumno_id']
            if aid in vistos:
                return _error_400(
                    'No se permiten alumnos duplicados en la solicitud.',
                    {'observaciones': f'El alumno {aid} está repetido.'},
                )
            vistos.add(aid)

        alumnos_seccion = {a.id: a for a in obtener_alumnos_seccion(periodo, grado)}
        ajenos = [aid for aid in vistos if aid not in alumnos_seccion]
        if ajenos:
            return _error_400(
                'Uno o más estudiantes no pertenecen a la sección seleccionada.',
                {'observaciones': f'IDs inválidos para la sección: {sorted(ajenos)}'},
            )

        # Validar que ninguna observación marcada como lista esté vacía
        vacios = []
        for item in items:
            estado_objetivo = 'listo' if marcar_listo else item.get('estado', 'borrador')
            texto = item.get('texto', '')
            if estado_objetivo == 'listo' and not texto.strip():
                vacios.append(item['alumno_id'])
        if vacios:
            return _error_400(
                'No se pueden marcar como listas observaciones vacías.',
                {
                    'observaciones': (
                        f'Debe escribir una observación para los estudiantes: {sorted(vacios)}'
                    )
                },
            )

        with transaction.atomic():
            existentes = {
                obs.alumno_id: obs
                for obs in ObservacionBoletin.objects.select_for_update()
                .filter(periodo=periodo, grado=grado, lapso=lapso)
            }

            conflictos = []
            for item in items:
                aid = item['alumno_id']
                existente = existentes.get(aid)
                version_actual = existente.version if existente is not None else 0
                version_enviada = item.get('version', 0)
                if version_enviada != version_actual:
                    alumno = alumnos_seccion[aid]
                    conflictos.append({
                        'alumno_id': aid,
                        'alumno_nombre': f'{alumno.apellido}, {alumno.nombre}',
                        'version_enviada': version_enviada,
                        'version_actual': version_actual,
                        'texto_actual': existente.texto if existente is not None else '',
                        'estado_actual': existente.estado if existente is not None else 'borrador',
                        'actualizado_por_nombre': (
                            nombre_usuario(existente.actualizado_por)
                            if existente is not None
                            else None
                        ),
                        'actualizado_en': (
                            existente.actualizado_en.isoformat()
                            if (existente is not None and existente.actualizado_en)
                            else None
                        ),
                    })

            if conflictos:
                return Response(
                    {
                        'error': (
                            'Se detectaron conflictos de versión en una o más observaciones. '
                            'Recargue los cambios más recientes antes de guardar.'
                        ),
                        'codigo': 'VERSION_CONFLICT',
                        'conflictos': conflictos,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            for item in items:
                aid = item['alumno_id']
                texto = item.get('texto', '')
                estado_objetivo = 'listo' if marcar_listo else item.get('estado', 'borrador')
                existente = existentes.get(aid)

                if existente is None:
                    if texto.strip() != '' or estado_objetivo == 'listo':
                        ObservacionBoletin.objects.create(
                            sede_id=periodo.sede_id,
                            periodo=periodo,
                            grado=grado,
                            lapso=lapso,
                            alumno_id=aid,
                            texto=texto,
                            estado=estado_objetivo,
                            version=1,
                            creado_por=request.user,
                            actualizado_por=request.user,
                        )
                else:
                    if existente.texto != texto or existente.estado != estado_objetivo:
                        existente.sede_id = periodo.sede_id
                        existente.texto = texto
                        existente.estado = estado_objetivo
                        existente.version += 1
                        existente.actualizado_por = request.user
                        existente.save()

        return Response(
            _construir_respuesta_observaciones(
                periodo, grado, lapso, puede_editar=True
            )
        )


class ExcepcionesNoEvaluadoView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request):
        periodo_id, err = _parse_int_param(request.query_params.get('periodo_id'), 'periodo_id')
        if err:
            return err
        grado_id, err = _parse_int_param(request.query_params.get('grado_id'), 'grado_id')
        if err:
            return err
        lapso_id, err = _parse_int_param(request.query_params.get('lapso_id'), 'lapso_id')
        if err:
            return err

        periodo, grado, lapso, err = _resolver_periodo_grado_lapso(
            request.user, periodo_id, grado_id, lapso_id
        )
        if err:
            return err

        solo_activas_raw = (request.query_params.get('solo_activas') or 'true').strip().lower()
        solo_activas = solo_activas_raw not in ('false', '0', 'no')

        qs = (
            ExcepcionNoEvaluado.objects.filter(
                periodo=periodo,
                grado=grado,
                lapso=lapso,
            )
            .select_related('materia', 'alumno', 'autorizado_por', 'revocado_por')
            .order_by('-autorizado_en', 'id')
        )
        if solo_activas:
            qs = qs.filter(activa=True)

        return Response({
            'periodo_id': periodo.id,
            'grado_id': grado.id,
            'lapso_id': lapso.id,
            'excepciones': [serializar_excepcion_ne(exc) for exc in qs],
        })

    def post(self, request):
        serializer = ExcepcionNoEvaluadoCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de excepción N/E inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        motivo = (data.get('motivo') or '').strip()
        if len(motivo) < 5:
            return _error_400(
                'Debe indicar un motivo válido de al menos 5 caracteres.',
                {'motivo': 'El motivo debe tener al menos 5 caracteres.'},
            )

        periodo, grado, lapso, err = _resolver_periodo_grado_lapso(
            request.user, data['periodo_id'], data['grado_id'], data['lapso_id']
        )
        if err:
            return err

        materia_id = data['materia_id']
        materias_validas_ids = set(
            obtener_materias_activas_grado(periodo, grado).values_list('id', flat=True)
        )
        if materia_id not in materias_validas_ids:
            mat = Materia.objects.filter(pk=materia_id).only('id', 'sede_id').first()
            if mat is not None and mat.sede_id is not None and not sede_permitida(request.user, mat.sede_id):
                return _error_403()
            return _error_400(
                'La materia no pertenece al grado y período seleccionados.',
                {'materia_id': 'Materia inválida para esta sección.'},
            )

        alumno_id = data.get('alumno_id')
        if alumno_id is not None:
            alumnos_validos_ids = set(
                obtener_alumnos_seccion(periodo, grado).values_list('id', flat=True)
            )
            if alumno_id not in alumnos_validos_ids:
                from secretaria.models import Alumno

                alu = Alumno.todos.filter(pk=alumno_id).only('id', 'sede_id').first()
                if alu is not None and alu.sede_id is not None and not sede_permitida(request.user, alu.sede_id):
                    return _error_403()
                return _error_400(
                    'El estudiante no pertenece a la sección seleccionada.',
                    {'alumno_id': 'Estudiante inválido para esta sección.'},
                )

        try:
            with transaction.atomic():
                duplicada = ExcepcionNoEvaluado.objects.filter(
                    periodo=periodo,
                    grado=grado,
                    lapso=lapso,
                    materia_id=materia_id,
                    alumno_id=alumno_id,
                    activa=True,
                ).exists()
                if duplicada:
                    return Response(
                        {
                            'error': 'Ya existe una excepción N/E activa para la selección indicada.',
                            'codigo': 'DUPLICATE_EXCEPCION_NE',
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                exc = ExcepcionNoEvaluado.objects.create(
                    sede_id=periodo.sede_id,
                    periodo=periodo,
                    grado=grado,
                    lapso=lapso,
                    materia_id=materia_id,
                    alumno_id=alumno_id,
                    motivo=motivo,
                    activa=True,
                    autorizado_por=request.user,
                )
        except IntegrityError:
            return Response(
                {
                    'error': 'Ya existe una excepción N/E activa para la selección indicada.',
                    'codigo': 'EXCEPCION_DUPLICADA',
                },
                status=status.HTTP_409_CONFLICT,
            )

        exc = ExcepcionNoEvaluado.objects.select_related(
            'materia', 'alumno', 'autorizado_por', 'revocado_por'
        ).get(pk=exc.pk)
        return Response(serializar_excepcion_ne(exc), status=status.HTTP_201_CREATED)


class ExcepcionNoEvaluadoDetailView(APIView):
    permission_classes = [CanGestionBoletines]

    def delete(self, request, pk):
        exc = (
            ExcepcionNoEvaluado.objects.select_related(
                'periodo', 'materia', 'alumno', 'autorizado_por', 'revocado_por'
            )
            .filter(pk=pk)
            .first()
        )
        if exc is None:
            return _error_404('Excepción N/E no encontrada.')
        if not sede_permitida(request.user, exc.periodo.sede_id):
            return _error_403()
        if not exc.activa:
            return Response(
                {
                    'error': 'La excepción N/E ya se encuentra revocada.',
                    'codigo': 'ESTADO_INVALIDO',
                },
                status=status.HTTP_409_CONFLICT,
            )

        serializer = ExcepcionNoEvaluadoRevokeSerializer(data=request.data or {})
        if not serializer.is_valid():
            return _error_400(
                'Datos de revocación inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        motivo_revocacion = (
            serializer.validated_data.get('motivo_revocacion')
            or request.query_params.get('motivo_revocacion')
            or ''
        ).strip()

        exc.activa = False
        exc.revocado_por = request.user
        exc.revocado_en = timezone.now()
        exc.motivo_revocacion = motivo_revocacion
        exc.save()

        return Response(serializar_excepcion_ne(exc), status=status.HTTP_200_OK)


class ChecklistBoletinView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request):
        periodo_id, err = _parse_int_param(request.query_params.get('periodo_id'), 'periodo_id')
        if err:
            return err
        grado_id, err = _parse_int_param(request.query_params.get('grado_id'), 'grado_id')
        if err:
            return err
        lapso_id, err = _parse_int_param(request.query_params.get('lapso_id'), 'lapso_id')
        if err:
            return err

        periodo, grado, lapso, err = _resolver_periodo_grado_lapso(
            request.user, periodo_id, grado_id, lapso_id
        )
        if err:
            return err

        return Response(evaluar_completitud_seccion(periodo, grado, lapso))


# ─────────────────────────────────────────────
# BOLETINES DE MEDIA GENERAL — FASE 3 (LOTES)
# ─────────────────────────────────────────────
def _construir_detalle_lote(lote, checklist):
    estudiantes = list(
        lote.estudiantes.select_related('alumno', 'excluido_por').order_by(
            'alumno__apellido', 'alumno__nombre', 'id'
        )
    )
    total_incluidos = sum(1 for est in estudiantes if est.incluido)
    total_excluidos = len(estudiantes) - total_incluidos
    resumen = serializar_lote_boletin_resumen(
        lote,
        total_incluidos=total_incluidos,
        total_excluidos=total_excluidos,
    )
    resumen['checklist'] = checklist
    resumen['estudiantes'] = [
        serializar_lote_boletin_estudiante(est) for est in estudiantes
    ]
    return resumen


def _obtener_lote_con_permiso(user, pk, *, select_sede_config=False):
    related = [
        'periodo', 'grado', 'lapso', 'sede',
        'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
    ]
    if select_sede_config:
        related.append('sede__configuracion')
    lote = LoteBoletin.objects.select_related(*related).filter(pk=pk).first()
    if lote is None:
        return None, _error_404('Lote de boletines no encontrado.')
    if not sede_permitida(user, lote.periodo.sede_id):
        return None, _error_403()
    return lote, None


class LotesBoletinView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request):
        qs = (
            LoteBoletin.objects.select_related(
                'periodo', 'grado', 'lapso', 'sede',
                'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
            )
            .annotate(
                _incluidos=Count('estudiantes', filter=Q(estudiantes__incluido=True)),
                _excluidos=Count('estudiantes', filter=Q(estudiantes__incluido=False)),
            )
            .order_by('-creado_en', 'id')
        )

        ids_sede = sedes_academicas_ids(request.user)
        if ids_sede is not None:
            if not ids_sede:
                return Response({'lotes': []})
            qs = qs.filter(periodo__sede_id__in=ids_sede)

        raw_periodo = request.query_params.get('periodo_id')
        if raw_periodo not in (None, ''):
            periodo_id, err = _parse_int_param(raw_periodo, 'periodo_id')
            if err:
                return err
            periodo = PeriodoEscolar.objects.filter(pk=periodo_id).only('id', 'sede_id').first()
            if periodo is not None and not sede_permitida(request.user, periodo.sede_id):
                return _error_403()
            qs = qs.filter(periodo_id=periodo_id)

        raw_grado = request.query_params.get('grado_id')
        if raw_grado not in (None, ''):
            grado_id, err = _parse_int_param(raw_grado, 'grado_id')
            if err:
                return err
            qs = qs.filter(grado_id=grado_id)

        raw_lapso = request.query_params.get('lapso_id')
        if raw_lapso not in (None, ''):
            lapso_id, err = _parse_int_param(raw_lapso, 'lapso_id')
            if err:
                return err
            qs = qs.filter(lapso_id=lapso_id)

        raw_estado = (request.query_params.get('estado') or '').strip()
        if raw_estado:
            qs = qs.filter(estado=raw_estado)

        raw_nivel = (request.query_params.get('nivel') or '').strip()
        if raw_nivel:
            qs = qs.filter(nivel=raw_nivel)

        lotes = [
            serializar_lote_boletin_resumen(
                lote,
                total_incluidos=lote._incluidos,
                total_excluidos=lote._excluidos,
            )
            for lote in qs
        ]
        return Response({'lotes': lotes})

    def post(self, request):
        serializer = LoteBoletinCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de lote inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        nivel = (data.get('nivel') or NIVEL_HABILITADO).strip()
        if nivel != NIVEL_HABILITADO:
            return _error_400(
                "Solo el nivel 'media_general' está habilitado en esta fase.",
                {'nivel': 'Nivel no habilitado para lotes de boletines.'},
            )

        periodo, grado, lapso, err = _resolver_periodo_grado_lapso(
            request.user, data['periodo_id'], data['grado_id'], data['lapso_id']
        )
        if err:
            return err

        try:
            with transaction.atomic():
                existente = LoteBoletin.objects.filter(
                    periodo=periodo,
                    grado=grado,
                    lapso=lapso,
                    nivel=nivel,
                ).first()
                if existente is not None:
                    return Response(
                        {
                            'error': 'Ya existe un lote de boletines para esta sección y lapso.',
                            'codigo': 'DUPLICATE_LOTE',
                            'lote_id': existente.id,
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                lote = LoteBoletin.objects.create(
                    sede_id=periodo.sede_id,
                    periodo=periodo,
                    grado=grado,
                    lapso=lapso,
                    nivel=nivel,
                    estado='borrador',
                    creado_por=request.user,
                    actualizado_por=request.user,
                )

                alumnos = list(obtener_alumnos_seccion(periodo, grado))
                for alumno in alumnos:
                    LoteBoletinEstudiante.objects.create(
                        lote=lote,
                        alumno=alumno,
                        incluido=True,
                    )

                checklist = recalcular_estado_lote(lote)
                registrar_auditoria_lote(
                    lote,
                    'creado',
                    request.user,
                    detalle={
                        'total_estudiantes': len(alumnos),
                        'estado_inicial': lote.estado,
                    },
                )
        except IntegrityError:
            return Response(
                {
                    'error': 'Ya existe un lote de boletines para esta sección y lapso.',
                    'codigo': 'LOTE_DUPLICADO',
                },
                status=status.HTTP_409_CONFLICT,
            )

        lote = LoteBoletin.objects.select_related(
            'periodo', 'grado', 'lapso', 'sede',
            'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
        ).get(pk=lote.pk)
        return Response(
            _construir_detalle_lote(lote, checklist),
            status=status.HTTP_201_CREATED,
        )


class LoteBoletinDetailView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk)
        if err:
            return err

        checklist = None
        if lote.estado in ('aprobado', 'publicado') and lote.version_actual > 0:
            version_obj = (
                VersionLoteBoletin.objects.filter(
                    lote=lote, numero_version=lote.version_actual
                )
                .only('snapshot')
                .first()
            )
            if version_obj is not None and isinstance(version_obj.snapshot, dict):
                checklist = version_obj.snapshot.get('checklist')

        if checklist is None:
            checklist = recalcular_estado_lote(lote)
        return Response(_construir_detalle_lote(lote, checklist))


class LoteBoletinEstudiantesView(APIView):
    permission_classes = [CanGestionBoletines]

    def patch(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk)
        if err:
            return err

        if lote.estado in ('aprobado', 'publicado'):
            return Response(
                {
                    'error': 'No se pueden modificar los estudiantes de un lote aprobado o publicado.',
                    'codigo': 'ESTADO_INVALIDO',
                },
                status=status.HTTP_409_CONFLICT,
            )

        serializer = LoteBoletinEstudiantesPatchSerializer(data=request.data)
        if not serializer.is_valid():
            return _error_400(
                'Datos de estudiantes inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        items = serializer.validated_data['estudiantes']
        vistos = set()
        for item in items:
            aid = item['alumno_id']
            if aid in vistos:
                return _error_400(
                    'No se permiten estudiantes duplicados en la solicitud.',
                    {'estudiantes': f'El alumno {aid} está repetido.'},
                )
            vistos.add(aid)

            if not item['incluido']:
                motivo = (item.get('motivo_exclusion') or '').strip()
                if len(motivo) < 5:
                    return _error_400(
                        'Debe indicar un motivo de exclusión de al menos 5 caracteres.',
                        {
                            'motivo_exclusion': (
                                'El motivo de exclusión es obligatorio (mínimo 5 caracteres).'
                            )
                        },
                    )

        with transaction.atomic():
            lote = LoteBoletin.objects.select_for_update(of=('self',)).select_related(
                'periodo', 'grado', 'lapso', 'sede',
                'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
            ).get(pk=lote.pk)
            if lote.estado in ('aprobado', 'publicado'):
                return Response(
                    {
                        'error': 'No se pueden modificar los estudiantes de un lote aprobado o publicado.',
                        'codigo': 'ESTADO_INVALIDO',
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            sincronizar_estudiantes_lote(lote)

            registros = {
                est.alumno_id: est
                for est in LoteBoletinEstudiante.objects.select_for_update().filter(lote=lote)
            }
            ajenos = [aid for aid in vistos if aid not in registros]
            if ajenos:
                return _error_400(
                    'Uno o más estudiantes no pertenecen al lote seleccionado.',
                    {'estudiantes': f'IDs no presentes en el lote: {sorted(ajenos)}'},
                )

            ahora = timezone.now()
            excluidos_en_accion = 0
            incluidos_en_accion = 0
            for item in items:
                est = registros[item['alumno_id']]
                if item['incluido']:
                    est.incluido = True
                    est.motivo_exclusion = ''
                    est.excluido_por = None
                    est.excluido_en = None
                    incluidos_en_accion += 1
                else:
                    est.incluido = False
                    est.motivo_exclusion = (item.get('motivo_exclusion') or '').strip()
                    est.excluido_por = request.user
                    est.excluido_en = ahora
                    excluidos_en_accion += 1
                est.save()

            lote.actualizado_por = request.user
            lote.save(update_fields=['actualizado_por', 'actualizado_en'])
            checklist = recalcular_estado_lote(lote)
            registrar_auditoria_lote(
                lote,
                'estudiantes_actualizados',
                request.user,
                detalle={
                    'modificados': len(items),
                    'incluidos_en_accion': incluidos_en_accion,
                    'excluidos_en_accion': excluidos_en_accion,
                },
            )

        return Response(_construir_detalle_lote(lote, checklist))


class LoteBoletinDatosPdfView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk, select_sede_config=True)
        if err:
            return err

        raw_version = request.query_params.get('version')
        if raw_version not in (None, ''):
            version_num, err = _parse_int_param(raw_version, 'version')
            if err:
                return err
            version_obj = VersionLoteBoletin.objects.filter(
                lote=lote, numero_version=version_num
            ).first()
            if version_obj is None:
                return _error_404('Versión de lote no encontrada.')
            return Response(version_obj.snapshot)

        if lote.estado in ('aprobado', 'publicado') and lote.version_actual > 0:
            version_obj = VersionLoteBoletin.objects.filter(
                lote=lote, numero_version=lote.version_actual
            ).first()
            if version_obj is not None:
                return Response(version_obj.snapshot)

        checklist, cache_lapso_actual = recalcular_estado_lote(lote, devolver_cache=True)
        datos = construir_datos_pdf_lote(
            lote,
            checklist_override=checklist,
            cache_lapso_actual=cache_lapso_actual,
        )
        return Response(datos)


# ─────────────────────────────────────────────
# BOLETINES DE MEDIA GENERAL — FASE 4 (CICLO EDITORIAL)
# ─────────────────────────────────────────────
class LoteBoletinAprobarView(APIView):
    permission_classes = [CanAprobarPublicarBoletines]

    def post(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk, select_sede_config=True)
        if err:
            return err

        with transaction.atomic():
            lote = (
                LoteBoletin.objects.select_for_update(of=('self',))
                .select_related(
                    'periodo', 'grado', 'lapso', 'sede', 'sede__configuracion',
                    'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
                )
                .get(pk=lote.pk)
            )
            if lote.estado not in ('borrador', 'incompleto', 'listo', 'reabierto'):
                return Response(
                    {
                        'error': (
                            'El lote ya se encuentra aprobado o publicado y no puede '
                            'volver a aprobarse sin reabrirlo primero.'
                        ),
                        'codigo': 'ESTADO_INVALIDO',
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            sincronizar_estudiantes_lote(lote)
            alumnos_incluidos = _obtener_alumnos_incluidos_lote(lote)
            checklist, cache_lapso_actual = evaluar_completitud_seccion(
                lote.periodo,
                lote.grado,
                lote.lapso,
                alumnos_override=alumnos_incluidos,
                devolver_cache=True,
            )
            if not checklist['listo_para_boletin'] or len(alumnos_incluidos) == 0:
                return Response(
                    {
                        'error': (
                            'El lote no cumple todos los requisitos del checklist '
                            'para ser aprobado.'
                        ),
                        'codigo': 'LOTE_INCOMPLETO',
                        'checklist': checklist,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            ahora = timezone.now()
            lote.version_actual += 1
            snapshot = construir_datos_pdf_lote(
                lote,
                checklist_override=checklist,
                cache_lapso_actual=cache_lapso_actual,
            )
            snapshot['lote']['estado'] = 'aprobado'
            snapshot['lote']['version_actual'] = lote.version_actual

            version = VersionLoteBoletin.objects.create(
                lote=lote,
                numero_version=lote.version_actual,
                snapshot=snapshot,
                aprobado_por=request.user,
                publicada=False,
            )

            lote.estado = 'aprobado'
            lote.aprobado_por = request.user
            lote.aprobado_en = ahora
            lote.actualizado_por = request.user
            lote.save(update_fields=[
                'estado',
                'version_actual',
                'aprobado_por',
                'aprobado_en',
                'actualizado_por',
                'actualizado_en',
            ])

            registrar_auditoria_lote(
                lote,
                'aprobado',
                request.user,
                version=version,
                detalle={
                    'numero_version': version.numero_version,
                    'total_estudiantes': len(alumnos_incluidos),
                },
            )

        payload = _construir_detalle_lote(lote, checklist)
        payload['version_creada'] = serializar_version_lote_boletin(version)
        return Response(payload, status=status.HTTP_200_OK)


class LoteBoletinPublicarView(APIView):
    permission_classes = [CanAprobarPublicarBoletines]

    def post(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk)
        if err:
            return err

        with transaction.atomic():
            lote = (
                LoteBoletin.objects.select_for_update(of=('self',))
                .select_related(
                    'periodo', 'grado', 'lapso', 'sede',
                    'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
                )
                .get(pk=lote.pk)
            )
            if lote.estado != 'aprobado':
                return Response(
                    {
                        'error': 'Solo se puede publicar un lote que se encuentre aprobado.',
                        'codigo': 'ESTADO_INVALIDO',
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            version = (
                VersionLoteBoletin.objects.select_for_update()
                .filter(lote=lote, numero_version=lote.version_actual)
                .first()
            )
            if version is None:
                return Response(
                    {
                        'error': 'No existe una versión aprobada vigente para publicar.',
                        'codigo': 'ESTADO_INVALIDO',
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            ahora = timezone.now()
            VersionLoteBoletin.objects.filter(
                lote=lote, publicada=True
            ).exclude(pk=version.pk).update(publicada=False)

            version.publicada = True
            version.publicada_por = request.user
            version.publicada_en = ahora
            version.suspendida_por = None
            version.suspendida_en = None
            version.save(update_fields=[
                'publicada',
                'publicada_por',
                'publicada_en',
                'suspendida_por',
                'suspendida_en',
            ])

            lote.estado = 'publicado'
            lote.publicado_por = request.user
            lote.publicado_en = ahora
            lote.actualizado_por = request.user
            lote.save(update_fields=[
                'estado',
                'publicado_por',
                'publicado_en',
                'actualizado_por',
                'actualizado_en',
            ])

            registrar_auditoria_lote(
                lote,
                'publicado',
                request.user,
                version=version,
                detalle={'numero_version': version.numero_version},
            )

        checklist = (version.snapshot or {}).get('checklist') or recalcular_estado_lote(lote)
        return Response(_construir_detalle_lote(lote, checklist), status=status.HTTP_200_OK)


class LoteBoletinReabrirView(APIView):
    permission_classes = [CanAprobarPublicarBoletines]

    def post(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk)
        if err:
            return err

        serializer = LoteBoletinReabrirSerializer(data=request.data or {})
        if not serializer.is_valid():
            return _error_400(
                'Debe indicar un motivo válido de reapertura.',
                aplanar_errores_serializer(serializer.errors),
            )

        motivo = (serializer.validated_data.get('motivo') or '').strip()
        if len(motivo) < 5:
            return _error_400(
                'Debe indicar un motivo de reapertura de al menos 5 caracteres.',
                {'motivo': 'El motivo debe tener al menos 5 caracteres.'},
            )

        with transaction.atomic():
            lote = (
                LoteBoletin.objects.select_for_update(of=('self',))
                .select_related(
                    'periodo', 'grado', 'lapso', 'sede',
                    'creado_por', 'actualizado_por', 'aprobado_por', 'publicado_por',
                )
                .get(pk=lote.pk)
            )
            if lote.estado not in ('aprobado', 'publicado'):
                return Response(
                    {
                        'error': 'Solo se puede reabrir un lote aprobado o publicado.',
                        'codigo': 'ESTADO_INVALIDO',
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            estado_anterior = lote.estado
            ahora = timezone.now()
            versiones_publicadas = list(
                VersionLoteBoletin.objects.select_for_update().filter(
                    lote=lote, publicada=True
                )
            )
            for ver in versiones_publicadas:
                ver.publicada = False
                ver.suspendida_por = request.user
                ver.suspendida_en = ahora
                ver.motivo_reapertura = motivo
                ver.save(update_fields=[
                    'publicada',
                    'suspendida_por',
                    'suspendida_en',
                    'motivo_reapertura',
                ])

            version_actual_obj = VersionLoteBoletin.objects.filter(
                lote=lote, numero_version=lote.version_actual
            ).first()

            lote.estado = 'reabierto'
            lote.actualizado_por = request.user
            lote.save(update_fields=['estado', 'actualizado_por', 'actualizado_en'])

            registrar_auditoria_lote(
                lote,
                'reabierto',
                request.user,
                version=version_actual_obj,
                motivo=motivo,
                detalle={
                    'estado_anterior': estado_anterior,
                    'versiones_suspendidas': [v.numero_version for v in versiones_publicadas],
                },
            )
            checklist = recalcular_estado_lote(lote)

        return Response(_construir_detalle_lote(lote, checklist), status=status.HTTP_200_OK)


class LoteBoletinVersionesView(APIView):
    permission_classes = [CanGestionBoletines]

    def get(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk)
        if err:
            return err

        versiones = (
            VersionLoteBoletin.objects.filter(lote=lote)
            .select_related('aprobado_por', 'publicada_por', 'suspendida_por')
            .order_by('-numero_version')
        )
        auditoria = (
            AuditoriaLoteBoletin.objects.filter(lote=lote)
            .select_related('usuario', 'version')
            .order_by('-creado_en', '-id')
        )

        return Response({
            'lote_id': lote.id,
            'estado': lote.estado,
            'version_actual': lote.version_actual,
            'versiones': [serializar_version_lote_boletin(v) for v in versiones],
            'auditoria': [serializar_auditoria_lote_boletin(a) for a in auditoria],
        })


class LoteBoletinRegistrarDescargaView(APIView):
    permission_classes = [CanGestionBoletines]

    def post(self, request, pk):
        lote, err = _obtener_lote_con_permiso(request.user, pk)
        if err:
            return err

        serializer = LoteBoletinRegistrarDescargaSerializer(data=request.data or {})
        if not serializer.is_valid():
            return _error_400(
                'Datos de registro de descarga inválidos.',
                aplanar_errores_serializer(serializer.errors),
            )

        data = serializer.validated_data
        version_num = data.get('version')
        if version_num is not None:
            version_obj = VersionLoteBoletin.objects.filter(
                lote=lote, numero_version=version_num
            ).first()
            if version_obj is None:
                return _error_404('Versión de lote no encontrada.')
        elif lote.version_actual > 0:
            version_obj = VersionLoteBoletin.objects.filter(
                lote=lote, numero_version=lote.version_actual
            ).first()
        else:
            version_obj = None

        origen = (data.get('origen') or 'panel_boletines').strip() or 'panel_boletines'
        detalle = dict(data.get('detalle') or {})
        detalle['origen'] = origen

        evento = registrar_auditoria_lote(
            lote,
            'descarga_interna',
            request.user,
            version=version_obj,
            detalle=detalle,
        )
        evento = AuditoriaLoteBoletin.objects.select_related('usuario', 'version').get(
            pk=evento.pk
        )
        return Response(
            serializar_auditoria_lote_boletin(evento),
            status=status.HTTP_201_CREATED,
        )
