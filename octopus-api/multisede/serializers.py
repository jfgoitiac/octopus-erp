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
    deuda_total_usd            = serializers.SerializerMethodField()
    pagos_mes_actual           = serializers.SerializerMethodField()
    pagos_mes_anterior         = serializers.SerializerMethodField()
    variacion_pagos_pct        = serializers.SerializerMethodField()
    morosos                    = serializers.SerializerMethodField()
    porcentaje_morosidad       = serializers.SerializerMethodField()
    recaudacion_por_alumno_usd = serializers.SerializerMethodField()

    class Meta:
        model = Sede
        fields = [
            'id', 'nombre', 'activa',
            'alumnos_activos', 'alumnos_cobrables', 'alumnos_becados',
            'deuda_total_usd', 'pagos_mes_actual', 'pagos_mes_anterior',
            'variacion_pagos_pct', 'morosos', 'porcentaje_morosidad',
            'recaudacion_por_alumno_usd',
        ]

    def _total_sedes(self):
        # OJO: dict.get(key, default) evalúa el default siempre, aunque la
        # clave ya exista — con `.get('total_sedes', Sede.objects...count())`
        # se disparaba la query de conteo en cada llamada, ignorando el valor
        # ya calculado en el contexto.
        total = self.context.get('total_sedes')
        if total is None:
            total = Sede.objects.filter(activa=True).count()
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
        cache = getattr(self, '_metricas_cache', None)
        if cache is None:
            cache = {}
            self._metricas_cache = cache
        if obj.pk in cache:
            return cache[obj.pk]

        from cobranza.models import Mensualidad
        from cobranza.mora import annotate_en_mora
        from .views import _get_alumnos_de_sede, _get_pagos_de_sede

        total_sedes = self._total_sedes()
        ahora_local = self._fecha_corte()
        hoy = ahora_local.date()
        mes_actual, anio_actual = ahora_local.month, ahora_local.year
        mes_anterior, anio_anterior = (
            (12, anio_actual - 1) if mes_actual == 1 else (mes_actual - 1, anio_actual)
        )

        # Query 1: alumnos_activos, alumnos_becados, alumnos_cobrables y morosos
        # en una sola consulta usando el criterio canónico de mora.
        alumnos_qs = _get_alumnos_de_sede(obj, total_sedes)
        alumno_stats = annotate_en_mora(alumnos_qs, hoy=hoy).aggregate(
            alumnos_activos=Count('id'),
            alumnos_becados=Count('id', filter=Q(estatus_financiero='becado')),
            morosos=Count('id', filter=~Q(estatus_financiero='becado') & Q(en_mora=True)),
        )
        alumnos_activos = alumno_stats['alumnos_activos'] or 0
        alumnos_becados = alumno_stats['alumnos_becados'] or 0
        alumnos_cobrables = alumnos_activos - alumnos_becados
        morosos = alumno_stats['morosos'] or 0

        # Query 2: deuda total USD
        deuda_res = Mensualidad.objects.filter(
            alumno__in=alumnos_qs, pagado=False
        ).aggregate(total=Sum('monto_usd'))
        deuda_total_usd = float(deuda_res['total']) if deuda_res['total'] else 0.0

        # Query 3: pagos mes actual
        pagos_mes_res = _get_pagos_de_sede(
            obj, total_sedes, mes=mes_actual, anio=anio_actual
        ).aggregate(total=Sum('monto_usd'))
        pagos_mes_actual = float(pagos_mes_res['total']) if pagos_mes_res['total'] else 0.0

        # Query 4: pagos mes calendario anterior
        pagos_ant_res = _get_pagos_de_sede(
            obj, total_sedes, mes=mes_anterior, anio=anio_anterior
        ).aggregate(total=Sum('monto_usd'))
        pagos_mes_anterior = float(pagos_ant_res['total']) if pagos_ant_res['total'] else 0.0

        porcentaje_morosidad = (
            round(morosos / alumnos_cobrables * 100, 2) if alumnos_cobrables > 0 else None
        )
        recaudacion_por_alumno_usd = (
            round(float(pagos_mes_actual) / alumnos_cobrables, 2) if alumnos_cobrables > 0 else None
        )
        variacion_pagos_pct = (
            round((pagos_mes_actual - pagos_mes_anterior) / pagos_mes_anterior * 100, 2)
            if pagos_mes_anterior > 0
            else None
        )

        metricas = {
            'alumnos_activos': alumnos_activos,
            'alumnos_cobrables': alumnos_cobrables,
            'alumnos_becados': alumnos_becados,
            'deuda_total_usd': deuda_total_usd,
            'pagos_mes_actual': pagos_mes_actual,
            'pagos_mes_anterior': pagos_mes_anterior,
            'variacion_pagos_pct': variacion_pagos_pct,
            'morosos': morosos,
            'porcentaje_morosidad': porcentaje_morosidad,
            'recaudacion_por_alumno_usd': recaudacion_por_alumno_usd,
        }
        cache[obj.pk] = metricas
        return metricas

    def get_alumnos_activos(self, obj):
        return self._metricas(obj)['alumnos_activos']

    def get_alumnos_cobrables(self, obj):
        return self._metricas(obj)['alumnos_cobrables']

    def get_alumnos_becados(self, obj):
        return self._metricas(obj)['alumnos_becados']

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

    def get_recaudacion_por_alumno_usd(self, obj):
        return self._metricas(obj)['recaudacion_por_alumno_usd']


# ─────────────────────────────────────────────
# DASHBOARD CONSOLIDADO
# ─────────────────────────────────────────────
class DashboardConsolidadoSerializer(serializers.Serializer):
    sedes   = SedeResumenSerializer(many=True)
    totales = serializers.DictField()
