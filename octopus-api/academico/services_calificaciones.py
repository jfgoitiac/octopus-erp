"""Servicio canónico de lectura, escritura y auditoría de calificaciones.

Concentra en un solo lugar la resolución de contexto, permisos, control de
concurrencia optimista, escritura atómica (legacy y plan) y trazabilidad de
intervenciones administrativas sin impersonación.
"""

from decimal import Decimal, InvalidOperation

from django.db import transaction

from secretaria.models import Alumno

from .calificaciones import (
    calcular_calificaciones_para_alumnos,
    resolver_fuente,
    validar_captura,
    validar_configuracion,
)
from .models import (
    ConfiguracionCalificacion,
    IntervencionCalificacion,
    ItemEvaluacion,
    Lapso,
    Materia,
    Nota,
    NotaItemEvaluacion,
    ObservacionCalificacion,
    PlanEvaluacion,
)
from .permissions import (
    ROLES_ACADEMICOS_GESTION,
    ROLES_SECRETARIA_O_SUPERIOR,
    alumno_queryset_para,
    rol_usuario,
    sede_permitida,
    tiene_rol,
)
from .serializers import PlanEvaluacionSerializer


ETIQUETAS_ROL = {
    'director': 'Director',
    'directivo_red': 'Directivo de Red',
    'sistemas': 'Sistemas',
    'administrador': 'Administrador',
    'secretaria': 'Secretaría',
    'coordinador': 'Coordinador',
    'docente': 'Docente',
}


class ErrorCalificacion(Exception):
    """Error de dominio/autorización serializable en las vistas."""

    def __init__(self, mensaje, *, status_code=400, codigo=None, detalle=None):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.status_code = status_code
        self.codigo = codigo
        self.detalle = detalle or {}

    def to_dict(self):
        payload = {'error': self.mensaje}
        if self.codigo:
            payload['codigo'] = self.codigo
        if self.detalle:
            payload.update(self.detalle)
        return payload


def nombre_usuario(user):
    if user is None:
        return None
    full = f'{user.first_name} {user.last_name}'.strip()
    return full or user.username


def etiqueta_rol(rol):
    if not rol:
        return 'Usuario'
    return ETIQUETAS_ROL.get(rol, rol.replace('_', ' ').title())


def _serializar_usuario(user):
    if user is None:
        return None
    rol = rol_usuario(user)
    return {
        'id': user.id,
        'nombre': nombre_usuario(user),
        'rol': rol,
        'rol_label': etiqueta_rol(rol),
    }


def serializar_intervencion(intervencion):
    if intervencion is None:
        return None
    actor = _serializar_usuario(intervencion.actor)
    docente = _serializar_usuario(intervencion.docente_responsable)
    es_asistencia = (
        intervencion.origen == 'panel_administrativo'
        or (
            intervencion.docente_responsable_id is not None
            and intervencion.actor_id != intervencion.docente_responsable_id
        )
    )
    if es_asistencia:
        if docente:
            descripcion = (
                f"Cargado por {actor['rol_label']} ({actor['nombre']}) "
                f"en apoyo a {docente['nombre']}"
            )
        else:
            descripcion = f"Cargado por {actor['rol_label']} ({actor['nombre']})"
    else:
        descripcion = f"Cargado por {actor['nombre']}"

    return {
        'id': intervencion.id,
        'actor': actor,
        'docente_responsable': docente,
        'motor': intervencion.motor,
        'origen': intervencion.origen,
        'motivo': intervencion.motivo,
        'cantidad_cambios': intervencion.cantidad_cambios,
        'metadata': intervencion.metadata,
        'creado_en': intervencion.creado_en.isoformat(),
        'es_asistencia': es_asistencia,
        'descripcion_asistencia': descripcion,
    }


def resolver_materia_y_lapso(user, materia_id, lapso_id):
    """Resuelve y autoriza (materia, lapso) con scoping de sede, período y rol."""
    if not materia_id or not lapso_id:
        raise ErrorCalificacion(
            'Se requieren los parámetros materia_id y lapso_id.',
            status_code=400,
            codigo='PARAMETROS_REQUERIDOS',
        )

    try:
        materia = Materia.objects.select_related(
            'docente', 'docente__perfil', 'grado', 'periodo', 'sede'
        ).get(pk=materia_id)
    except (Materia.DoesNotExist, TypeError, ValueError):
        raise ErrorCalificacion('Materia no encontrada.', status_code=404, codigo='MATERIA_NO_ENCONTRADA') from None

    rol = rol_usuario(user)
    if rol == 'docente' and not user.is_superuser:
        if not sede_permitida(user, materia.sede_id) or materia.docente_id != user.id or not materia.activa:
            raise ErrorCalificacion(
                'No tienes permisos para acceder a las calificaciones de esta materia.',
                status_code=403,
                codigo='SIN_PERMISO',
            )
    elif tiene_rol(user, ROLES_SECRETARIA_O_SUPERIOR):
        if not sede_permitida(user, materia.sede_id):
            raise ErrorCalificacion('Materia no encontrada.', status_code=404, codigo='MATERIA_NO_ENCONTRADA')
    else:
        raise ErrorCalificacion(
            'No tienes permisos para acceder a las calificaciones de esta materia.',
            status_code=403,
            codigo='SIN_PERMISO',
        )

    try:
        lapso = Lapso.objects.select_related('periodo', 'periodo__sede').get(pk=lapso_id)
    except (Lapso.DoesNotExist, TypeError, ValueError):
        raise ErrorCalificacion('Lapso no encontrado.', status_code=404, codigo='LAPSO_NO_ENCONTRADO') from None

    if lapso.periodo_id:
        if not sede_permitida(user, lapso.periodo.sede_id):
            raise ErrorCalificacion('Lapso no encontrado.', status_code=404, codigo='LAPSO_NO_ENCONTRADO')
        if materia.periodo_id and materia.periodo_id != lapso.periodo_id:
            raise ErrorCalificacion('Lapso no encontrado.', status_code=404, codigo='LAPSO_NO_ENCONTRADO')
        if materia.sede_id and materia.sede_id != lapso.periodo.sede_id:
            raise ErrorCalificacion('Lapso no encontrado.', status_code=404, codigo='LAPSO_NO_ENCONTRADO')
    elif materia.periodo_id:
        raise ErrorCalificacion('Lapso no encontrado.', status_code=404, codigo='LAPSO_NO_ENCONTRADO')

    return materia, lapso


def _resolver_motor_efectivo(materia, lapso, config, plan):
    """Determina el motor efectivo sin permitir que un plan sombra desplace legacy.
    Las materias literales (A/B/C) siempre operan sobre el motor de plan de evaluación."""
    if materia.tipo_evaluacion == 'literal':
        return 'plan'
    if config is not None:
        return config.motor
    if plan is None:
        return 'legacy'
    return None


def construir_contexto(user, materia, lapso):
    """Devuelve el contexto canónico neutral al portal para una materia y lapso."""
    config = resolver_fuente(materia, lapso)
    plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso).prefetch_related(
        'bloques__items'
    ).first()
    inconsistencias = validar_configuracion(materia, lapso)
    motor_activo = _resolver_motor_efectivo(materia, lapso, config, plan)

    es_docente_dueno = materia.docente_id == user.id
    es_admin = tiene_rol(user, ROLES_SECRETARIA_O_SUPERIOR) and not es_docente_dueno
    puede_editar_plan = bool(
        lapso.activo and (es_docente_dueno or tiene_rol(user, ROLES_ACADEMICOS_GESTION))
    )

    tiene_items_plan = bool(plan and any(b.items.all() for b in plan.bloques.all()))
    if motor_activo == 'plan':
        motor_editable = tiene_items_plan
        estructura = {
            'tipo': 'plan',
            'plan_id': plan.id if plan else None,
            'plan_version': plan.version if plan else None,
            'bloques': PlanEvaluacionSerializer(plan).data['bloques'] if plan else [],
        }
    elif motor_activo == 'legacy':
        motor_editable = True
        esperadas = config.evaluaciones_esperadas if config else 4
        estructura = {
            'tipo': 'legacy',
            'evaluaciones_esperadas': esperadas,
            'columnas': [f'evaluacion_{i}' for i in range(1, min(esperadas, 4) + 1)],
        }
    else:
        motor_editable = False
        estructura = {'tipo': None, 'bloques': []}

    ultima_intervencion = IntervencionCalificacion.objects.filter(
        materia=materia, lapso=lapso
    ).select_related(
        'actor', 'actor__perfil', 'docente_responsable', 'docente_responsable__perfil'
    ).first()

    return {
        'materia': {
            'id': materia.id,
            'nombre': materia.nombre,
            'tipo_evaluacion': materia.tipo_evaluacion,
            'docente': {
                'id': materia.docente.id,
                'nombre': nombre_usuario(materia.docente),
            } if materia.docente else None,
            'seccion': {
                'id': materia.grado_id,
                'nombre': materia.grado.nombre if materia.grado else materia.grado_seccion,
            },
            'grado_seccion': materia.grado_seccion,
            'sede_id': materia.sede_id,
            'periodo_id': materia.periodo_id,
        },
        'lapso': {
            'id': lapso.id,
            'nombre': lapso.nombre,
            'periodo_escolar': lapso.periodo_escolar,
            'fecha_inicio': lapso.fecha_inicio.isoformat() if lapso.fecha_inicio else None,
            'fecha_fin': lapso.fecha_fin.isoformat() if lapso.fecha_fin else None,
            'activo': lapso.activo,
        },
        'motor_activo': motor_activo,
        'motor_explicito': bool(config and config.motor is not None),
        'puede_consultar': True,
        'puede_editar': bool(lapso.activo and motor_editable),
        'puede_editar_plan': puede_editar_plan,
        'requiere_motivo_asistencia': bool(es_admin),
        'origen_sugerido': 'portal_docente' if es_docente_dueno and rol_usuario(user) == 'docente' else 'panel_administrativo',
        'estructura': estructura,
        'version': config.version if config else 0,
        'inconsistencias': inconsistencias,
        'ultima_intervencion': serializar_intervencion(ultima_intervencion),
    }


def _alumnos_de_materia(user, materia):
    qs = alumno_queryset_para(user, Alumno.objects).filter(grado_seccion=materia.grado_seccion)
    if materia.sede_id:
        qs = qs.filter(sede_id=materia.sede_id)
    return list(qs.order_by('apellido', 'nombre'))


def obtener_calificaciones(user, materia, lapso):
    """Devuelve el contrato uniforme de lectura de calificaciones para ambos motores."""
    contexto = construir_contexto(user, materia, lapso)
    motor = contexto['motor_activo']
    alumnos = _alumnos_de_materia(user, materia)

    obs_map = {
        o.alumno_id: o.texto
        for o in ObservacionCalificacion.objects.filter(materia=materia, lapso=lapso)
    }

    canonicos_map = calcular_calificaciones_para_alumnos(materia, lapso, alumnos)

    filas = []
    if motor == 'plan':
        plan_id = contexto['estructura'].get('plan_id')
        notas_items = NotaItemEvaluacion.objects.filter(
            item__bloque__plan_id=plan_id,
            alumno__in=alumnos,
        ) if plan_id else []
        valores_por_alumno = {}
        for ni in notas_items:
            bucket = valores_por_alumno.setdefault(ni.alumno_id, {})
            bucket[str(ni.item_id)] = (
                str(ni.valor_numerico) if ni.valor_numerico is not None else ni.valor_letra
            )

        for alumno in alumnos:
            canonico = canonicos_map[alumno.id]
            filas.append({
                'alumno_id': alumno.id,
                'alumno_nombre': f'{alumno.nombre} {alumno.apellido}',
                'valores': valores_por_alumno.get(alumno.id, {}),
                'observaciones': obs_map.get(alumno.id, ''),
                'resultado': canonico,
            })
    else:
        notas_map = {
            n.alumno_id: n
            for n in Nota.objects.filter(materia=materia, lapso=lapso, alumno__in=alumnos)
        }
        for alumno in alumnos:
            nota = notas_map.get(alumno.id)
            canonico = canonicos_map[alumno.id]
            filas.append({
                'id': nota.id if nota else None,
                'alumno_id': alumno.id,
                'alumno_nombre': f'{alumno.nombre} {alumno.apellido}',
                'evaluacion_1': nota.evaluacion_1 if nota else None,
                'evaluacion_2': nota.evaluacion_2 if nota else None,
                'evaluacion_3': nota.evaluacion_3 if nota else None,
                'evaluacion_4': nota.evaluacion_4 if nota else None,
                'observaciones': nota.observaciones if nota else obs_map.get(alumno.id, ''),
                'valores': {
                    'evaluacion_1': nota.evaluacion_1 if nota else None,
                    'evaluacion_2': nota.evaluacion_2 if nota else None,
                    'evaluacion_3': nota.evaluacion_3 if nota else None,
                    'evaluacion_4': nota.evaluacion_4 if nota else None,
                },
                'resultado': canonico,
            })

    return {
        'contexto': contexto,
        'motor_activo': motor,
        'version': contexto['version'],
        'estructura': contexto['estructura'],
        'alumnos': filas,
        'ultima_intervencion': contexto['ultima_intervencion'],
    }


def _parse_decimal_legacy(valor, campo):
    if valor in (None, ''):
        return None
    try:
        dec = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'{campo}: valor numérico inválido.') from None
    if dec < Decimal('0') or dec > Decimal('20'):
        raise ValueError(f'{campo}: debe estar entre 0 y 20.')
    return dec


def guardar_calificaciones(
    user,
    materia,
    lapso,
    *,
    motor_esperado,
    cambios,
    version_esperada=None,
    motivo_asistencia='',
    origen=None,
    exigir_motivo=True,
):
    """Guarda calificaciones de forma atómica bajo el motor canónico activo."""
    if motor_esperado not in ('legacy', 'plan'):
        raise ErrorCalificacion(
            'motor_esperado debe ser "legacy" o "plan".',
            status_code=400,
            codigo='MOTOR_INVALIDO',
        )

    if not lapso.activo:
        raise ErrorCalificacion(
            'El lapso está cerrado — no se pueden registrar ni editar notas.',
            status_code=409,
            codigo='LAPSO_CERRADO',
        )

    if materia.periodo_id and lapso.periodo_id and materia.periodo_id != lapso.periodo_id:
        raise ErrorCalificacion(
            'La materia y el lapso pertenecen a períodos distintos.',
            status_code=409,
            codigo='PERIODO_INCOMPATIBLE',
        )

    es_docente_dueno = materia.docente_id == user.id
    motivo_limpio = (motivo_asistencia or '').strip()
    if exigir_motivo and not es_docente_dueno and not motivo_limpio:
        raise ErrorCalificacion(
            'Debes indicar un motivo de asistencia para modificar calificaciones desde administración.',
            status_code=400,
            codigo='MOTIVO_ASISTENCIA_REQUERIDO',
        )

    if origen not in ('portal_docente', 'panel_administrativo'):
        origen = (
            'portal_docente'
            if es_docente_dueno and rol_usuario(user) == 'docente'
            else 'panel_administrativo'
        )

    # Validar forma de payload contra motor_esperado antes de abrir lock
    if motor_esperado == 'legacy':
        if any('item_id' in c for c in cambios):
            raise ErrorCalificacion(
                'La materia usa motor legacy y no acepta cambios por ítem de plan.',
                status_code=400,
                codigo='PAYLOAD_MOTOR_INCOMPATIBLE',
            )
    else:
        campos_legacy = {'evaluacion_1', 'evaluacion_2', 'evaluacion_3', 'evaluacion_4'}
        if any(any(k in c for k in campos_legacy) and 'item_id' not in c for c in cambios):
            raise ErrorCalificacion(
                'La materia usa plan de evaluación y no acepta captura legacy.',
                status_code=400,
                codigo='PAYLOAD_MOTOR_INCOMPATIBLE',
            )

    with transaction.atomic():
        lapso_locked = Lapso.objects.select_for_update().get(pk=lapso.pk)
        if not lapso_locked.activo:
            raise ErrorCalificacion(
                'El lapso fue cerrado mientras se preparaba la captura.',
                status_code=409,
                codigo='LAPSO_CERRADO',
            )

        if materia.tipo_evaluacion == 'literal' and motor_esperado == 'legacy':
            raise ErrorCalificacion(
                'Las materias con evaluación literal requieren un Plan de Evaluación.',
                status_code=400,
                codigo='LITERAL_REQUIERE_PLAN',
            )

        config = ConfiguracionCalificacion.objects.select_for_update().filter(
            materia=materia, lapso=lapso_locked
        ).first()
        tiene_plan = PlanEvaluacion.objects.filter(materia=materia, lapso=lapso_locked).exists()
        tiene_legacy = Nota.objects.filter(materia=materia, lapso=lapso_locked).exists()
        if config is None:
            if motor_esperado == 'legacy' and not tiene_plan:
                config = ConfiguracionCalificacion.objects.create(
                    materia=materia,
                    lapso=lapso_locked,
                    motor='legacy',
                    evaluaciones_esperadas=4,
                    origen='captura_legacy',
                    version=0,
                )
            elif motor_esperado == 'plan' and tiene_plan and (not tiene_legacy or materia.tipo_evaluacion == 'literal'):
                config = ConfiguracionCalificacion.objects.create(
                    materia=materia,
                    lapso=lapso_locked,
                    motor='plan',
                    origen='captura_plan',
                    version=0,
                )
            else:
                raise ErrorCalificacion(
                    'La fuente de calificaciones no está activada para esta materia y lapso.',
                    status_code=409,
                    codigo='MOTOR_NO_ACTIVADO',
                )
        elif materia.tipo_evaluacion == 'literal' and motor_esperado == 'plan' and config.motor != 'plan' and tiene_plan:
            config.motor = 'plan'
            config.save(update_fields=['motor'])

        if config.motor != motor_esperado:
            raise ErrorCalificacion(
                f'El motor activo es "{config.motor}" y no coincide con "{motor_esperado}".',
                status_code=409,
                codigo='MOTOR_CONFLICT',
                detalle={
                    'motor_esperado': motor_esperado,
                    'motor_actual': config.motor,
                    'version_actual': config.version,
                },
            )

        if version_esperada is not None and config.version != version_esperada:
            raise ErrorCalificacion(
                'Las calificaciones o el plan cambiaron desde que se cargó la pantalla.',
                status_code=409,
                codigo='VERSION_CONFLICT',
                detalle={
                    'version_esperada': version_esperada,
                    'version_actual': config.version,
                    'motor_actual': config.motor,
                },
            )

        alumno_ids = [c.get('alumno_id') for c in cambios if c.get('alumno_id') is not None]
        alumnos_qs = alumno_queryset_para(user, Alumno.objects).filter(pk__in=alumno_ids)
        if materia.sede_id:
            alumnos_qs = alumnos_qs.filter(sede_id=materia.sede_id)
        alumnos_map = {a.id: a for a in alumnos_qs}

        guardadas = []
        errores = []
        alumnos_afectados = set()
        items_afectados = set()

        if config.motor == 'legacy':
            capturas_validas = []
            for item in cambios:
                alumno_id = item.get('alumno_id')
                alumno = alumnos_map.get(alumno_id)
                if alumno is None:
                    errores.append({'alumno_id': alumno_id, 'error': 'Alumno no encontrado.'})
                    continue
                if alumno.grado_seccion != materia.grado_seccion:
                    errores.append({'alumno_id': alumno_id, 'error': 'El alumno no pertenece a esta materia.'})
                    continue
                try:
                    e1 = _parse_decimal_legacy(item.get('evaluacion_1'), 'evaluacion_1')
                    e2 = _parse_decimal_legacy(item.get('evaluacion_2'), 'evaluacion_2')
                    e3 = _parse_decimal_legacy(item.get('evaluacion_3'), 'evaluacion_3')
                    e4 = _parse_decimal_legacy(item.get('evaluacion_4'), 'evaluacion_4')
                except ValueError as exc:
                    errores.append({'alumno_id': alumno_id, 'error': str(exc)})
                    continue
                capturas_validas.append((alumno, e1, e2, e3, e4, item.get('observaciones', '')))

            if errores:
                raise ErrorCalificacion(
                    'Hay errores de validación en las calificaciones enviadas.',
                    status_code=400,
                    codigo='VALIDACION_FALLIDA',
                    detalle={'guardadas': [], 'errores': errores},
                )

            notas_existentes = {
                n.alumno_id: n
                for n in Nota.objects.filter(
                    materia=materia,
                    lapso=lapso_locked,
                    alumno_id__in=alumno_ids,
                )
            }
            obs_existentes = {
                o.alumno_id: o
                for o in ObservacionCalificacion.objects.filter(
                    materia=materia,
                    lapso=lapso_locked,
                    alumno_id__in=alumno_ids,
                )
            }
            nuevo_periodo_id = lapso_locked.periodo_id or materia.periodo_id
            for alumno, e1, e2, e3, e4, observaciones in capturas_validas:
                obs_texto = observaciones or ''
                nota = notas_existentes.get(alumno.id)
                creada = nota is None
                if creada:
                    nota = Nota(alumno=alumno, materia=materia, lapso=lapso_locked)
                nota.alumno = alumno
                nota.materia = materia
                nota.lapso = lapso_locked
                if (
                    creada
                    or nota.periodo_id != nuevo_periodo_id
                    or nota.evaluacion_1 != e1
                    or nota.evaluacion_2 != e2
                    or nota.evaluacion_3 != e3
                    or nota.evaluacion_4 != e4
                    or nota.observaciones != obs_texto
                ):
                    nota.periodo_id = nuevo_periodo_id
                    nota.evaluacion_1 = e1
                    nota.evaluacion_2 = e2
                    nota.evaluacion_3 = e3
                    nota.evaluacion_4 = e4
                    nota.observaciones = obs_texto
                    # Asignación explícita para asegurar actor real bajo JWT/DRF
                    nota._history_user = user
                    nota.save()
                    notas_existentes[alumno.id] = nota

                obs_obj = obs_existentes.get(alumno.id)
                if obs_obj is None:
                    obs_existentes[alumno.id] = ObservacionCalificacion.objects.create(
                        alumno=alumno,
                        materia=materia,
                        lapso=lapso_locked,
                        texto=obs_texto,
                        origen='captura_legacy',
                    )
                elif obs_obj.texto != obs_texto or obs_obj.origen != 'captura_legacy':
                    obs_obj.texto = obs_texto
                    obs_obj.origen = 'captura_legacy'
                    obs_obj.save()

                alumnos_afectados.add(alumno.id)
                guardadas.append({
                    'id': nota.id,
                    'alumno_id': alumno.id,
                    'evaluacion_1': nota.evaluacion_1,
                    'evaluacion_2': nota.evaluacion_2,
                    'evaluacion_3': nota.evaluacion_3,
                    'evaluacion_4': nota.evaluacion_4,
                    'observaciones': nota.observaciones,
                })
        else:
            item_ids = [c.get('item_id') for c in cambios if c.get('item_id') is not None]
            items_map = {
                i.id: i
                for i in ItemEvaluacion.objects.filter(pk__in=item_ids).select_related('bloque__plan')
            }
            capturas_validas = []
            for item_data in cambios:
                item_id = item_data.get('item_id')
                alumno_id = item_data.get('alumno_id')
                item = items_map.get(item_id)
                alumno = alumnos_map.get(alumno_id)
                eliminar = bool(item_data.get('eliminar'))
                error = None
                if item is None:
                    error = 'Ítem no encontrado.'
                elif alumno is None:
                    error = 'Alumno no encontrado.'
                elif alumno.grado_seccion != materia.grado_seccion:
                    error = 'El alumno no pertenece a la sección de esta materia.'
                elif item.bloque.plan.materia_id != materia.id or item.bloque.plan.lapso_id != lapso_locked.id:
                    error = 'El ítem no pertenece al plan de evaluación de esta materia/lapso.'
                elif not eliminar:
                    errores_captura = validar_captura(
                        item,
                        alumno,
                        valor_numerico=item_data.get('valor_numerico'),
                        valor_letra=item_data.get('valor_letra'),
                    )
                    if errores_captura:
                        error = ', '.join(errores_captura)
                if error:
                    errores.append({'item_id': item_id, 'alumno_id': alumno_id, 'error': error})
                else:
                    capturas_validas.append((item_data, item, alumno, eliminar))

            if errores:
                raise ErrorCalificacion(
                    'Hay errores de validación en las calificaciones enviadas.',
                    status_code=400,
                    codigo='VALIDACION_FALLIDA',
                    detalle={'guardadas': [], 'errores': errores},
                )

            notas_item_existentes = {
                (n.item_id, n.alumno_id): n
                for n in NotaItemEvaluacion.objects.filter(
                    item_id__in=item_ids,
                    alumno_id__in=alumno_ids,
                )
            }
            for item_data, item, alumno, eliminar in capturas_validas:
                clave = (item.id, alumno.id)
                nota_item = notas_item_existentes.get(clave)
                if eliminar:
                    if nota_item is not None:
                        nota_item._history_user = user
                        nota_item.delete()
                        notas_item_existentes.pop(clave, None)
                        alumnos_afectados.add(alumno.id)
                        items_afectados.add(item.id)
                        guardadas.append({
                            'item_id': item.id,
                            'alumno_id': alumno.id,
                            'valor_numerico': None,
                            'valor_letra': None,
                            'eliminado': True,
                        })
                    continue

                nuevo_num = item_data.get('valor_numerico')
                nuevo_num_dec = Decimal(str(nuevo_num)) if nuevo_num is not None else None
                nueva_letra = item_data.get('valor_letra')
                if nota_item is None:
                    nota_item = NotaItemEvaluacion(
                        item=item,
                        alumno=alumno,
                        valor_numerico=nuevo_num_dec,
                        valor_letra=nueva_letra,
                    )
                    # Asignación explícita para asegurar actor real bajo JWT/DRF
                    nota_item._history_user = user
                    nota_item.save()
                    notas_item_existentes[clave] = nota_item
                elif nota_item.valor_numerico != nuevo_num_dec or nota_item.valor_letra != nueva_letra:
                    nota_item.valor_numerico = nuevo_num_dec
                    nota_item.valor_letra = nueva_letra
                    nota_item._history_user = user
                    nota_item.save()
                alumnos_afectados.add(alumno.id)
                items_afectados.add(item.id)
                guardadas.append({
                    'item_id': item.id,
                    'alumno_id': alumno.id,
                    'valor_numerico': nota_item.valor_numerico,
                    'valor_letra': nota_item.valor_letra,
                })

        config.version += 1
        config.save(update_fields=['version', 'actualizado_en'])

        intervencion = IntervencionCalificacion.objects.create(
            actor=user,
            docente_responsable=materia.docente,
            materia=materia,
            lapso=lapso_locked,
            motor=config.motor,
            origen=origen,
            motivo=motivo_limpio,
            cantidad_cambios=len(guardadas),
            metadata={
                'alumnos_ids': sorted(alumnos_afectados),
                'items_ids': sorted(items_afectados),
            },
        )

    respuesta = obtener_calificaciones(user, materia, lapso)
    respuesta['guardadas'] = guardadas
    respuesta['errores'] = []
    respuesta['intervencion'] = serializar_intervencion(intervencion)
    return respuesta


def obtener_historial_calificaciones(user, materia, lapso, alumno_id=None):
    """Retorna el historial de intervenciones y cambios granulares de una materia/lapso."""
    intervenciones_qs = IntervencionCalificacion.objects.filter(
        materia=materia, lapso=lapso
    ).select_related(
        'actor', 'actor__perfil', 'docente_responsable', 'docente_responsable__perfil'
    )
    intervenciones = []
    for interv in intervenciones_qs[:50]:
        if alumno_id is not None:
            ids_meta = (interv.metadata or {}).get('alumnos_ids') or []
            if int(alumno_id) not in ids_meta:
                continue
        intervenciones.append(serializar_intervencion(interv))

    config = resolver_fuente(materia, lapso)
    motor = config.motor if config else 'legacy'
    cambios_celdas = []

    if motor == 'plan':
        hist_qs = NotaItemEvaluacion.history.filter(
            item__bloque__plan__materia=materia,
            item__bloque__plan__lapso=lapso,
        ).select_related('history_user', 'history_user__perfil', 'alumno', 'item').order_by('-history_date')
        if alumno_id is not None:
            hist_qs = hist_qs.filter(alumno_id=alumno_id)
        for h in hist_qs[:100]:
            cambios_celdas.append({
                'history_id': str(h.history_id),
                'fecha': h.history_date.isoformat(),
                'tipo': h.history_type,
                'actor': _serializar_usuario(h.history_user),
                'docente_responsable': _serializar_usuario(materia.docente),
                'alumno_id': h.alumno_id,
                'alumno_nombre': f'{h.alumno.nombre} {h.alumno.apellido}' if h.alumno else None,
                'item_id': h.item_id,
                'item_nombre': h.item.nombre if h.item else None,
                'valor_numerico': h.valor_numerico,
                'valor_letra': h.valor_letra,
            })
    else:
        hist_qs = Nota.history.filter(
            materia=materia, lapso=lapso
        ).select_related('history_user', 'history_user__perfil', 'alumno').order_by('-history_date')
        if alumno_id is not None:
            hist_qs = hist_qs.filter(alumno_id=alumno_id)
        for h in hist_qs[:100]:
            cambios_celdas.append({
                'history_id': str(h.history_id),
                'fecha': h.history_date.isoformat(),
                'tipo': h.history_type,
                'actor': _serializar_usuario(h.history_user),
                'docente_responsable': _serializar_usuario(materia.docente),
                'alumno_id': h.alumno_id,
                'alumno_nombre': f'{h.alumno.nombre} {h.alumno.apellido}' if h.alumno else None,
                'evaluacion_1': h.evaluacion_1,
                'evaluacion_2': h.evaluacion_2,
                'evaluacion_3': h.evaluacion_3,
                'evaluacion_4': h.evaluacion_4,
                'definitiva': h.definitiva,
                'observaciones': h.observaciones,
            })

    return {
        'materia_id': materia.id,
        'materia_nombre': materia.nombre,
        'lapso_id': lapso.id,
        'lapso_nombre': lapso.nombre,
        'motor_activo': motor,
        'docente_responsable': _serializar_usuario(materia.docente),
        'intervenciones': intervenciones,
        'cambios': cambios_celdas,
    }
