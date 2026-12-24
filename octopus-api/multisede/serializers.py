from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import serializers

from .models import Sede, PermisoSede


# ─────────────────────────────────────────────
# SEDE
# ─────────────────────────────────────────────
class SedeSerializer(serializers.ModelSerializer):
    usuarios_count = serializers.SerializerMethodField()

    class Meta:
        model = Sede
        fields = [
            'id', 'nombre', 'rif', 'direccion', 'telefono', 'correo',
            'municipio', 'estado', 'activa', 'fecha_creacion',
            'configuracion', 'usuarios_count',
        ]

    def get_usuarios_count(self, obj):
        return obj.permisos.filter(activo=True).count()


# ─────────────────────────────────────────────
# PERMISO DE SEDE
# ─────────────────────────────────────────────
class PermisoSedeSerializer(serializers.ModelSerializer):
    username   = serializers.CharField(source='user.username', read_only=True)
    sede_nombre = serializers.CharField(source='sede.nombre', read_only=True)

    class Meta:
        model = PermisoSede
        fields = [
            'id', 'user_id', 'username', 'rol', 'activo',
            'fecha_asignacion', 'sede_id', 'sede_nombre',
        ]


# ─────────────────────────────────────────────
# SEDE RESUMEN (para dashboard consolidado)
# ─────────────────────────────────────────────
class SedeResumenSerializer(serializers.ModelSerializer):
    alumnos_activos            = serializers.SerializerMethodField()
    alumnos_cobrables          = serializers.SerializerMethodField()
    alumnos_becados            = serializers.SerializerMethodField()
    becados                    = serializers.SerializerMethodField()
    base_cobrable              = serializers.SerializerMethodField()
    deuda_total_usd            = serializers.SerializerMethodField()
    pagos_mes_actual           = serializers.SerializerMethodField()
    pagos_mes_anterior         = serializers.SerializerMethodField()
    variacion_pagos_pct        = serializers.SerializerMethodField()
    morosos                    = serializers.SerializerMethodField()
    porcentaje_morosidad       = serializers.SerializerMethodField()
    tasa_morosidad_pct         = serializers.SerializerMethodField()
    tasa_solvencia_pct         = serializers.SerializerMethodField()
    deuda_por_alumno_usd       = serializers.SerializerMethodField()
    recaudacion_por_alumno_usd = serializers.SerializerMethodField()
    exigible_mes_usd           = serializers.SerializerMethodField()
    cumplimiento_mes_pct       = serializers.SerializerMethodField()
    comprobantes_pendientes    = serializers.SerializerMethodField()

    class Meta:
        model = Sede
        fields = [
            'id', 'nombre', 'activa',
            'alumnos_activos', 'alumnos_cobrables', 'alumnos_becados',
            'becados', 'base_cobrable',
            'deuda_total_usd', 'pagos_mes_actual', 'pagos_mes_anterior',
            'variacion_pagos_pct', 'morosos', 'porcentaje_morosidad',
            'tasa_morosidad_pct', 'tasa_solvencia_pct',
            'deuda_por_alumno_usd', 'recaudacion_por_alumno_usd',
            'exigible_mes_usd', 'cumplimiento_mes_pct',
            'comprobantes_pendientes',
        ]

    def _total_sedes(self):
        # OJO: dict.get(key, default) evalúa el default siempre, aunque la
        # clave ya exista — con `.get('total_sedes', Sede.objects...count())`
        # se disparaba la query de conteo en cada llamada, ignorando por
        # completo el valor ya calculado en el contexto.
        total = self.context.get('total_sedes')
        if total is None:
            total = Sede.objects.filter(activa=True).count()
            self.context['total_sedes'] = total
        return total

    def _fecha_corte(self):
        fecha_corte = self.context.get('fecha_corte')
        if fecha_corte is None:
            fecha_corte = timezone.localtime()
        elif timezone.is_aware(fecha_corte):
            fecha_corte = timezone.localtime(fecha_corte)
        else:
            fecha_corte = timezone.localtime(timezone.make_aware(fecha_corte))
        return fecha_corte

    def _metricas(self, obj):
        cache = self.context.get('metricas_cache')
        if cache is None:
            cache = {}
            self.context['metricas_cache'] = cache
        if obj.pk not in cache:
            from .views import _calcular_metricas_sede
            ahora_local = self._fecha_corte()
            hoy = self.context.get('hoy') or ahora_local.date()
            mes = self.context.get('mes') or hoy.month
            anio = self.context.get('anio') or hoy.year
            cache[obj.pk] = _calcular_metricas_sede(
                obj, self._total_sedes(), mes, anio, hoy
            )
        return cache[obj.pk]

    def get_alumnos_activos(self, obj):
        return self._metricas(obj)['alumnos_activos']

    def get_alumnos_cobrables(self, obj):
        return self._metricas(obj)['alumnos_cobrables']

    def get_alumnos_becados(self, obj):
        return self._metricas(obj)['alumnos_becados']

    def get_becados(self, obj):
        return self._metricas(obj)['becados']

    def get_base_cobrable(self, obj):
        return self._metricas(obj)['base_cobrable']
    def get_deuda_total_usd(self, obj):
        return self._metricas(obj)['deuda_total_usd']

    def get_pagos_mes_actual(self, obj):
        return self._metricas(obj)['pagos_mes_actual']

    def get_pagos_mes_anterior(self, obj):
        return self._metricas(obj)['pagos_mes_anterior']

    def get_variacion_pagos_pct(self, obj):
        return self._metricas(obj)['variacion_pagos_pct']

    def get_morosos(self, obj):
        return self._metricas(obj)['morosos']

    def get_porcentaje_morosidad(self, obj):
        return self._metricas(obj)['porcentaje_morosidad']

    def get_tasa_morosidad_pct(self, obj):
        return self._metricas(obj)['tasa_morosidad_pct']

    def get_tasa_solvencia_pct(self, obj):
        return self._metricas(obj)['tasa_solvencia_pct']

    def get_deuda_por_alumno_usd(self, obj):
        return self._metricas(obj)['deuda_por_alumno_usd']

    def get_recaudacion_por_alumno_usd(self, obj):
        return self._metricas(obj)['recaudacion_por_alumno_usd']

    def get_exigible_mes_usd(self, obj):
        return self._metricas(obj)['exigible_mes_usd']

    def get_cumplimiento_mes_pct(self, obj):
        return self._metricas(obj)['cumplimiento_mes_pct']

    def get_comprobantes_pendientes(self, obj):
        return self._metricas(obj)['comprobantes_pendientes']


# ─────────────────────────────────────────────
# DASHBOARD CONSOLIDADO
# ─────────────────────────────────────────────
class DashboardConsolidadoSerializer(serializers.Serializer):
    sedes   = SedeResumenSerializer(many=True)
    totales = serializers.DictField()
