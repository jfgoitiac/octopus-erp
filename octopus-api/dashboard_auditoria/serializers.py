from rest_framework import serializers

from .models import FeedbackDashboard


class FeedbackDashboardSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.SerializerMethodField()
    sede_nombre = serializers.SerializerMethodField()

    class Meta:
        model = FeedbackDashboard
        fields = (
            'id',
            'usuario',
            'usuario_nombre',
            'sede',
            'sede_nombre',
            'dashboard',
            'tipo',
            'contexto',
            'estado',
            'creado_en',
            'revisado_en',
            'revisado_por',
        )
        read_only_fields = (
            'id',
            'usuario',
            'usuario_nombre',
            'sede',
            'sede_nombre',
            'estado',
            'creado_en',
            'revisado_en',
            'revisado_por',
        )

    def get_usuario_nombre(self, obj):
        if obj.usuario is None:
            return None
        return getattr(obj.usuario, 'nombre_completo', str(obj.usuario))

    def get_sede_nombre(self, obj):
        if obj.sede is None:
            return None
        return obj.sede.nombre

    def validate_dashboard(self, value):
        cleaned = (value or '').strip()
        if not cleaned:
            raise serializers.ValidationError('El campo dashboard es requerido.')
        return cleaned

    def validate_contexto(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError('El campo contexto debe ser un objeto JSON.')
        return value
