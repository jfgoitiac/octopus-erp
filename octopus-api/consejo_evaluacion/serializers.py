"""Serializers DRF del Consejo de Evaluación Digital (F1)."""

from decimal import Decimal
from rest_framework import serializers

from .models import (
    AdjustmentApproval,
    AdjustmentProposal,
    CouncilAuditLog,
    CouncilConfiguration,
    CouncilMinutes,
    CouncilParticipant,
    CouncilSession,
    CouncilStudent,
    EvaluationCouncil,
    GradeAdjustment,
    GradeSnapshot,
)


class CouncilConfigurationSerializer(serializers.ModelSerializer):
    sede_nombre = serializers.CharField(source='sede.nombre', read_only=True)

    class Meta:
        model = CouncilConfiguration
        fields = [
            'id', 'sede', 'sede_nombre', 'version', 'nombre', 'activa',
            'vigente_desde', 'vigente_hasta',
            'escala_minima', 'escala_maxima', 'umbral_aprobatorio',
            'decimales_calculo', 'metodo_redondeo', 'redondeo_promedio',
            'max_ajuste_por_materia', 'max_ajuste_por_estudiante',
            'permitir_ajustes_negativos', 'incluir_materias_literales',
            'solo_materias_para_promedio', 'requiere_fundamento_academico',
            'criterios_elegibilidad', 'semaforo_habilitado', 'semaforo_umbrales',
            'orden_discusion', 'politica_aprobacion',
            'permitir_inicio_incompleto', 'permitir_reapertura',
            'presupuesto_motor_sugerencias',
            'creado_por', 'creado_en', 'actualizado_en',
        ]
        read_only_fields = ['id', 'version', 'creado_por', 'creado_en', 'actualizado_en']
        validators = []

    def validate(self, attrs):
        escala_min = attrs.get('escala_minima', getattr(self.instance, 'escala_minima', None))
        escala_max = attrs.get('escala_maxima', getattr(self.instance, 'escala_maxima', None))
        umbral = attrs.get('umbral_aprobatorio', getattr(self.instance, 'umbral_aprobatorio', None))
        max_mat = attrs.get('max_ajuste_por_materia', getattr(self.instance, 'max_ajuste_por_materia', None))
        max_est = attrs.get('max_ajuste_por_estudiante', getattr(self.instance, 'max_ajuste_por_estudiante', None))
        v_desde = attrs.get('vigente_desde', getattr(self.instance, 'vigente_desde', None))
        v_hasta = attrs.get('vigente_hasta', getattr(self.instance, 'vigente_hasta', None))

        if escala_min is not None and escala_max is not None and escala_max <= escala_min:
            raise serializers.ValidationError({
                'escala_maxima': 'La escala máxima debe ser mayor a la escala mínima.',
            })
        if umbral is not None and escala_min is not None and escala_max is not None:
            if not (escala_min <= umbral <= escala_max):
                raise serializers.ValidationError({
                    'umbral_aprobatorio': 'El umbral aprobatorio debe estar dentro de la escala.',
                })
        if max_mat is not None and max_mat < Decimal('0'):
            raise serializers.ValidationError({
                'max_ajuste_por_materia': 'El máximo ajustable por materia no puede ser negativo.',
            })
        if max_est is not None and max_mat is not None and max_est < max_mat:
            raise serializers.ValidationError({
                'max_ajuste_por_estudiante': (
                    'El máximo ajustable por estudiante no puede ser menor al máximo por materia.'
                ),
            })
        if v_desde and v_hasta and v_hasta < v_desde:
            raise serializers.ValidationError({
                'vigente_hasta': 'La fecha de fin de vigencia no puede preceder al inicio.',
            })
        return attrs


class CouncilParticipantSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.CharField(source='usuario.nombre_completo', read_only=True)
    usuario_username = serializers.CharField(source='usuario.username', read_only=True)

    class Meta:
        model = CouncilParticipant
        fields = [
            'id', 'usuario', 'usuario_nombre', 'usuario_username',
            'rol_consejo', 'presente', 'materias_autorizadas',
            'invitado_por', 'invitado_en',
        ]
        read_only_fields = ['id', 'invitado_por', 'invitado_en']


class CouncilSessionSerializer(serializers.ModelSerializer):
    iniciada_por_nombre = serializers.CharField(source='iniciada_por.nombre_completo', read_only=True)

    class Meta:
        model = CouncilSession
        fields = [
            'id', 'numero', 'estado', 'iniciada_por', 'iniciada_por_nombre',
            'iniciada_en', 'suspendida_en', 'finalizada_en',
            'estudiante_activo', 'modo_proyeccion', 'version',
        ]
        read_only_fields = ['id', 'numero', 'iniciada_por', 'iniciada_en', 'version']


class EvaluationCouncilSerializer(serializers.ModelSerializer):
    sede_nombre = serializers.CharField(source='sede.nombre', read_only=True)
    periodo_nombre = serializers.CharField(source='periodo.nombre', read_only=True)
    grado_nombre = serializers.CharField(source='grado.nombre', read_only=True)
    lapso_nombre = serializers.CharField(source='lapso.nombre', read_only=True)
    configuracion_efectiva = serializers.SerializerMethodField()
    participants = CouncilParticipantSerializer(many=True, read_only=True)
    sesion_activa = serializers.SerializerMethodField()

    class Meta:
        model = EvaluationCouncil
        fields = [
            'id', 'sede', 'sede_nombre', 'periodo', 'periodo_nombre',
            'grado', 'grado_nombre', 'lapso', 'lapso_nombre',
            'configuracion', 'configuracion_snapshot', 'configuracion_efectiva',
            'estado', 'version',
            'notas_faltantes_override', 'justificacion_override',
            'creado_por', 'cerrado_por', 'cerrado_en',
            'reabierto_por', 'reabierto_en', 'motivo_reapertura',
            'creado_en', 'actualizado_en',
            'participants', 'sesion_activa',
        ]
        read_only_fields = [
            'id', 'configuracion_snapshot', 'estado', 'version',
            'notas_faltantes_override', 'justificacion_override',
            'creado_por', 'cerrado_por', 'cerrado_en',
            'reabierto_por', 'reabierto_en', 'motivo_reapertura',
            'creado_en', 'actualizado_en',
        ]

    def get_configuracion_efectiva(self, obj):
        return obj.configuracion_efectiva

    def get_sesion_activa(self, obj):
        sesion = obj.sessions.filter(estado__in=('abierta', 'suspendida')).order_by('-numero').first()
        return CouncilSessionSerializer(sesion).data if sesion else None


class GradeAdjustmentSerializer(serializers.ModelSerializer):
    aprobado_por_nombre = serializers.CharField(source='aprobado_por.nombre_completo', read_only=True)

    class Meta:
        model = GradeAdjustment
        fields = [
            'id', 'proposal', 'nota_original', 'nota_ajustada', 'diferencia',
            'fundamento_academico', 'aprobado_por', 'aprobado_por_nombre',
            'aprobado_en', 'publicado', 'publicado_en',
        ]


class GradeSnapshotSerializer(serializers.ModelSerializer):
    materia_nombre = serializers.CharField(source='materia.nombre', read_only=True)
    materia_codigo = serializers.CharField(source='materia.codigo', read_only=True)
    docente_id = serializers.IntegerField(source='materia.docente_id', read_only=True)
    adjustment = GradeAdjustmentSerializer(read_only=True)

    class Meta:
        model = GradeSnapshot
        fields = [
            'id', 'materia', 'materia_nombre', 'materia_codigo', 'docente_id',
            'fuente', 'tipo_evaluacion', 'cuenta_para_promedio', 'estado_origen',
            'nota_original', 'nota_literal_original', 'progreso', 'inconsistencias',
            'bloqueada_por_docente', 'bloqueada_por', 'motivo_bloqueo',
            'adjustment', 'creado_en',
        ]


class AdjustmentApprovalSerializer(serializers.ModelSerializer):
    decidido_por_nombre = serializers.CharField(source='decidido_por.nombre_completo', read_only=True)

    class Meta:
        model = AdjustmentApproval
        fields = ['id', 'decision', 'comentario', 'decidido_por', 'decidido_por_nombre', 'rol_decisor', 'decidido_en']


class AdjustmentProposalSerializer(serializers.ModelSerializer):
    propuesto_por_nombre = serializers.CharField(source='propuesto_por.nombre_completo', read_only=True)
    materia_nombre = serializers.CharField(source='materia.nombre', read_only=True)
    approvals = AdjustmentApprovalSerializer(many=True, read_only=True)

    class Meta:
        model = AdjustmentProposal
        fields = [
            'id', 'council_student', 'snapshot', 'materia', 'materia_nombre',
            'nota_original', 'nota_propuesta', 'diferencia',
            'fundamento_academico', 'origen_sugerencia', 'estado',
            'propuesto_por', 'propuesto_por_nombre', 'propuesto_en',
            'idempotency_key', 'version', 'approvals',
        ]
        read_only_fields = ['id', 'nota_original', 'diferencia', 'estado', 'propuesto_por', 'propuesto_en', 'version']


class CouncilStudentSerializer(serializers.ModelSerializer):
    alumno_nombre = serializers.SerializerMethodField()
    alumno_cedula = serializers.CharField(source='alumno.cedula_escolar', read_only=True)
    snapshots = GradeSnapshotSerializer(many=True, read_only=True)

    class Meta:
        model = CouncilStudent
        fields = [
            'id', 'alumno', 'alumno_nombre', 'alumno_cedula', 'orden', 'estado',
            'promedio_original', 'promedio_ajustado',
            'materias_reprobadas_original', 'materias_reprobadas_ajustado',
            'asistencia_porcentaje', 'observacion_consejo',
            'version', 'actualizado_por', 'actualizado_en', 'snapshots',
        ]

    def get_alumno_nombre(self, obj):
        return f'{obj.alumno.apellido}, {obj.alumno.nombre}'


class CouncilAuditLogSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.CharField(source='usuario.nombre_completo', read_only=True)

    class Meta:
        model = CouncilAuditLog
        fields = [
            'id', 'secuencia', 'usuario', 'usuario_nombre', 'accion',
            'entidad', 'entidad_id', 'datos_anteriores', 'datos_nuevos',
            'creado_en',
        ]


class CouncilMinutesSerializer(serializers.ModelSerializer):
    generado_por_nombre = serializers.CharField(source='generado_por.nombre_completo', read_only=True)

    class Meta:
        model = CouncilMinutes
        fields = [
            'id', 'version', 'codigo_acta', 'estado_generacion',
            'contenido_estructurado', 'resumen_estadistico',
            'archivo_pdf', 'error_generacion',
            'generado_por', 'generado_por_nombre', 'generado_en', 'creado_en',
        ]
