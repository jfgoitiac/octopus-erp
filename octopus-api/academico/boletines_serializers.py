from rest_framework import serializers

from .models import ConfiguracionBoletin


def aplanar_errores_serializer(errors, prefijo=''):
    """Convierte errores anidados de DRF en dict plano ``campo: mensaje``."""
    plano = {}
    if isinstance(errors, dict):
        for clave, valor in errors.items():
            ruta = f'{prefijo}.{clave}' if prefijo else str(clave)
            if isinstance(valor, dict):
                plano.update(aplanar_errores_serializer(valor, ruta))
            elif isinstance(valor, list):
                mensajes = []
                for idx, item in enumerate(valor):
                    if isinstance(item, dict):
                        plano.update(aplanar_errores_serializer(item, f'{ruta}[{idx}]'))
                    else:
                        mensajes.append(str(item))
                if mensajes:
                    plano[ruta] = ' '.join(mensajes)
            else:
                plano[ruta] = str(valor)
    elif isinstance(errors, list):
        plano[prefijo or 'detail'] = ' '.join(str(x) for x in errors)
    else:
        plano[prefijo or 'detail'] = str(errors)
    return plano


def nombre_usuario(user):
    if not user:
        return None
    completo = f'{user.first_name} {user.last_name}'.strip()
    return completo or user.username


def serializar_configuracion_boletin(config, *, sede_id, nivel='media_general'):
    """Serializa ``ConfiguracionBoletin`` (o valores por defecto si no persiste aún)."""
    if config is None:
        defaults = ConfiguracionBoletin(sede_id=sede_id, nivel=nivel)
        return {
            'id': None,
            'persistida': False,
            'sede_id': sede_id,
            'nivel': nivel,
            'titulo_encabezado': defaults.titulo_encabezado,
            'subtitulo_encabezado': defaults.subtitulo_encabezado,
            'pie_pagina': defaults.pie_pagina,
            'firmante': {
                'cargo': defaults.firmante_cargo,
                'nombres': defaults.firmante_nombres,
                'apellidos': defaults.firmante_apellidos,
                'cedula': defaults.firmante_cedula,
            },
            'indicadores': {
                'mostrar_inasistencias': defaults.mostrar_inasistencias,
                'mostrar_retardos': defaults.mostrar_retardos,
                'mostrar_observaciones': defaults.mostrar_observaciones,
                'mostrar_posicion_seccion': defaults.mostrar_posicion_seccion,
                'mostrar_promedio_seccion': defaults.mostrar_promedio_seccion,
            },
            'actualizado_por_nombre': None,
            'actualizado_en': None,
            'version_timestamp': None,
        }

    actualizado_iso = config.actualizado_en.isoformat() if config.actualizado_en else None
    return {
        'id': config.id,
        'persistida': True,
        'sede_id': config.sede_id,
        'nivel': config.nivel,
        'titulo_encabezado': config.titulo_encabezado,
        'subtitulo_encabezado': config.subtitulo_encabezado,
        'pie_pagina': config.pie_pagina,
        'firmante': {
            'cargo': config.firmante_cargo,
            'nombres': config.firmante_nombres,
            'apellidos': config.firmante_apellidos,
            'cedula': config.firmante_cedula,
        },
        'indicadores': {
            'mostrar_inasistencias': config.mostrar_inasistencias,
            'mostrar_retardos': config.mostrar_retardos,
            'mostrar_observaciones': config.mostrar_observaciones,
            'mostrar_posicion_seccion': config.mostrar_posicion_seccion,
            'mostrar_promedio_seccion': config.mostrar_promedio_seccion,
        },
        'actualizado_por_nombre': nombre_usuario(config.actualizado_por),
        'actualizado_en': actualizado_iso,
        'version_timestamp': actualizado_iso,
    }


class FirmanteBoletinInputSerializer(serializers.Serializer):
    cargo = serializers.CharField(max_length=120, required=False, allow_blank=True)
    nombres = serializers.CharField(max_length=120, required=False, allow_blank=True)
    apellidos = serializers.CharField(max_length=120, required=False, allow_blank=True)
    cedula = serializers.CharField(max_length=30, required=False, allow_blank=True)


class IndicadoresBoletinInputSerializer(serializers.Serializer):
    mostrar_inasistencias = serializers.BooleanField(required=False)
    mostrar_retardos = serializers.BooleanField(required=False)
    mostrar_observaciones = serializers.BooleanField(required=False)
    mostrar_posicion_seccion = serializers.BooleanField(required=False)
    mostrar_promedio_seccion = serializers.BooleanField(required=False)


class ConfiguracionBoletinPatchSerializer(serializers.Serializer):
    sede_id = serializers.IntegerField(required=False, allow_null=True)
    sede = serializers.IntegerField(required=False, allow_null=True)
    nivel = serializers.CharField(max_length=20, required=False, default='media_general')
    titulo_encabezado = serializers.CharField(max_length=200, required=False, allow_blank=True)
    subtitulo_encabezado = serializers.CharField(max_length=255, required=False, allow_blank=True)
    pie_pagina = serializers.CharField(required=False, allow_blank=True)
    firmante = FirmanteBoletinInputSerializer(required=False)
    indicadores = IndicadoresBoletinInputSerializer(required=False)
    actualizado_en_esperado = serializers.CharField(
        required=False, allow_null=True, allow_blank=True
    )


class OrdenMateriaItemInputSerializer(serializers.Serializer):
    materia_id = serializers.IntegerField()
    orden = serializers.IntegerField(required=False, min_value=0)
    visible = serializers.BooleanField(required=False, default=True)


class OrdenMateriaBoletinPutSerializer(serializers.Serializer):
    periodo_id = serializers.IntegerField()
    grado_id = serializers.IntegerField()
    materias = OrdenMateriaItemInputSerializer(many=True)


class ProfesoresGuiaPutSerializer(serializers.Serializer):
    periodo_id = serializers.IntegerField()
    grado_id = serializers.IntegerField()
    principal_docente_id = serializers.IntegerField(
        required=False, allow_null=True, default=None
    )
    adicionales_docente_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
    )


def serializar_excepcion_ne(exc):
    alumno_nombre = (
        f'{exc.alumno.apellido}, {exc.alumno.nombre}'
        if exc.alumno_id and exc.alumno is not None
        else None
    )
    return {
        'id': exc.id,
        'periodo_id': exc.periodo_id,
        'grado_id': exc.grado_id,
        'lapso_id': exc.lapso_id,
        'materia_id': exc.materia_id,
        'materia_nombre': exc.materia.nombre if exc.materia_id else None,
        'alumno_id': exc.alumno_id,
        'alumno_nombre': alumno_nombre,
        'alcance': 'seccion' if exc.alumno_id is None else 'alumno',
        'motivo': exc.motivo,
        'activa': exc.activa,
        'autorizado_por_nombre': nombre_usuario(exc.autorizado_por),
        'autorizado_en': exc.autorizado_en.isoformat() if exc.autorizado_en else None,
        'revocado_por_nombre': nombre_usuario(exc.revocado_por) if exc.revocado_por_id else None,
        'revocado_en': exc.revocado_en.isoformat() if exc.revocado_en else None,
        'motivo_revocacion': exc.motivo_revocacion,
    }


class ObservacionItemInputSerializer(serializers.Serializer):
    alumno_id = serializers.IntegerField()
    texto = serializers.CharField(required=False, allow_blank=True, default='')
    estado = serializers.ChoiceField(
        choices=('borrador', 'listo'),
        required=False,
        default='borrador',
    )
    version = serializers.IntegerField(required=False, min_value=0, default=0)


class ObservacionesBoletinPutSerializer(serializers.Serializer):
    periodo_id = serializers.IntegerField()
    grado_id = serializers.IntegerField()
    lapso_id = serializers.IntegerField()
    marcar_listo = serializers.BooleanField(required=False, default=False)
    observaciones = ObservacionItemInputSerializer(many=True)


class ExcepcionNoEvaluadoCreateSerializer(serializers.Serializer):
    periodo_id = serializers.IntegerField()
    grado_id = serializers.IntegerField()
    lapso_id = serializers.IntegerField()
    materia_id = serializers.IntegerField()
    alumno_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    motivo = serializers.CharField(allow_blank=True)


class ExcepcionNoEvaluadoRevokeSerializer(serializers.Serializer):
    motivo_revocacion = serializers.CharField(required=False, allow_blank=True, default='')


def serializar_lote_boletin_resumen(lote, *, total_incluidos=None, total_excluidos=None):
    if total_incluidos is None:
        total_incluidos = lote.estudiantes.filter(incluido=True).count()
    if total_excluidos is None:
        total_excluidos = lote.estudiantes.filter(incluido=False).count()
    return {
        'id': lote.id,
        'sede_id': lote.sede_id,
        'periodo_id': lote.periodo_id,
        'periodo_nombre': lote.periodo.nombre,
        'grado_id': lote.grado_id,
        'grado_nombre': lote.grado.nombre,
        'lapso_id': lote.lapso_id,
        'lapso_nombre': lote.lapso.nombre,
        'nivel': lote.nivel,
        'estado': lote.estado,
        'version_actual': lote.version_actual,
        'total_incluidos': total_incluidos,
        'total_excluidos': total_excluidos,
        'incluidos_count': total_incluidos,
        'excluidos_count': total_excluidos,
        'total_estudiantes': total_incluidos + total_excluidos,
        'creado_por_nombre': nombre_usuario(lote.creado_por),
        'actualizado_por_nombre': nombre_usuario(lote.actualizado_por),
        'aprobado_por_nombre': (
            nombre_usuario(lote.aprobado_por) if lote.aprobado_por_id else None
        ),
        'aprobado_en': lote.aprobado_en.isoformat() if lote.aprobado_en else None,
        'publicado_por_nombre': (
            nombre_usuario(lote.publicado_por) if lote.publicado_por_id else None
        ),
        'publicado_en': lote.publicado_en.isoformat() if lote.publicado_en else None,
        'creado_en': lote.creado_en.isoformat() if lote.creado_en else None,
        'actualizado_en': lote.actualizado_en.isoformat() if lote.actualizado_en else None,
    }


def serializar_lote_boletin_estudiante(est):
    nombre_completo = f'{est.alumno.apellido}, {est.alumno.nombre}'
    return {
        'id': est.id,
        'alumno_id': est.alumno_id,
        'nombre': est.alumno.nombre,
        'apellido': est.alumno.apellido,
        'nombre_completo': nombre_completo,
        'alumno_nombre': nombre_completo,
        'cedula_escolar': est.alumno.cedula_escolar or '',
        'incluido': est.incluido,
        'motivo_exclusion': est.motivo_exclusion,
        'excluido_por_nombre': (
            nombre_usuario(est.excluido_por) if est.excluido_por_id else None
        ),
        'excluido_en': est.excluido_en.isoformat() if est.excluido_en else None,
    }


class LoteBoletinCreateSerializer(serializers.Serializer):
    periodo_id = serializers.IntegerField()
    grado_id = serializers.IntegerField()
    lapso_id = serializers.IntegerField()
    nivel = serializers.CharField(max_length=20, required=False, default='media_general')


class LoteBoletinEstudiantePatchItemSerializer(serializers.Serializer):
    alumno_id = serializers.IntegerField()
    incluido = serializers.BooleanField()
    motivo_exclusion = serializers.CharField(required=False, allow_blank=True, default='')


class LoteBoletinEstudiantesPatchSerializer(serializers.Serializer):
    estudiantes = LoteBoletinEstudiantePatchItemSerializer(many=True)


def serializar_version_lote_boletin(version):
    estudiantes = (version.snapshot or {}).get('estudiantes') or []
    return {
        'id': version.id,
        'numero_version': version.numero_version,
        'publicada': version.publicada,
        'aprobado_por_nombre': (
            nombre_usuario(version.aprobado_por) if version.aprobado_por_id else None
        ),
        'aprobado_en': version.aprobado_en.isoformat() if version.aprobado_en else None,
        'publicada_por_nombre': (
            nombre_usuario(version.publicada_por) if version.publicada_por_id else None
        ),
        'publicada_en': version.publicada_en.isoformat() if version.publicada_en else None,
        'suspendida_por_nombre': (
            nombre_usuario(version.suspendida_por) if version.suspendida_por_id else None
        ),
        'suspendida_en': version.suspendida_en.isoformat() if version.suspendida_en else None,
        'motivo_reapertura': version.motivo_reapertura,
        'total_estudiantes': len(estudiantes),
    }


def serializar_auditoria_lote_boletin(evento):
    return {
        'id': evento.id,
        'accion': evento.accion,
        'usuario_nombre': nombre_usuario(evento.usuario) if evento.usuario_id else None,
        'motivo': evento.motivo,
        'version_numero': (
            evento.version.numero_version
            if (evento.version_id and evento.version is not None)
            else None
        ),
        'detalle': evento.detalle or {},
        'creado_en': evento.creado_en.isoformat() if evento.creado_en else None,
    }


class LoteBoletinReabrirSerializer(serializers.Serializer):
    motivo = serializers.CharField(allow_blank=True)


class LoteBoletinRegistrarDescargaSerializer(serializers.Serializer):
    origen = serializers.CharField(
        max_length=60,
        required=False,
        allow_blank=True,
        default='panel_boletines',
    )
    version = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    detalle = serializers.DictField(required=False, default=dict)
