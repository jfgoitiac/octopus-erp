from datetime import timezone as dt_timezone

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from multisede.models import Sede

from .boletines_serializers import (
    ConfiguracionBoletinPatchSerializer,
    OrdenMateriaBoletinPutSerializer,
    ProfesoresGuiaPutSerializer,
    aplanar_errores_serializer,
    nombre_usuario,
    serializar_configuracion_boletin,
)
from .models import (
    ConfiguracionBoletin,
    Docente,
    GradoSeccion,
    Materia,
    OrdenMateriaBoletin,
    PeriodoEscolar,
    ProfesorGuiaSeccion,
)
from .permissions import (
    CanGestionBoletines,
    sede_permitida,
    sedes_academicas_ids,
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


def _obtener_materias_activas_grado(periodo, grado):
    """Lista materias activas del grado combinando FK ``grado`` y ``grado_seccion`` legacy."""
    es_multisede = Sede.objects.filter(activa=True).count() > 1
    q_fk = Q(grado=grado)
    q_sede_legacy = (
        Q(sede_id=periodo.sede_id)
        if es_multisede
        else (Q(sede_id=periodo.sede_id) | Q(sede__isnull=True))
    )
    q_legacy = (
        Q(grado__isnull=True)
        & Q(grado_seccion__iexact=grado.nombre)
        & (Q(periodo=periodo) | Q(periodo__isnull=True))
        & q_sede_legacy
    )
    return (
        Materia.objects.filter(activa=True)
        .filter(q_fk | q_legacy)
        .select_related('docente')
        .order_by('nombre', 'id')
    )


def _normalizar_dt(dt):
    if dt is None:
        return None
    if timezone.is_naive(dt):
        return timezone.make_aware(dt, dt_timezone.utc)
    return dt.astimezone(dt_timezone.utc)


def _construir_respuesta_orden_materias(periodo, grado):
    materias = list(_obtener_materias_activas_grado(periodo, grado))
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

        with transaction.atomic():
            config = (
                ConfiguracionBoletin.objects.select_for_update()
                .select_related('actualizado_por')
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

            config.actualizado_por = request.user
            config.save()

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
            _obtener_materias_activas_grado(periodo, grado).values_list('id', flat=True)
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
