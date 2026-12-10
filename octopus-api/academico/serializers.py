from django.contrib.auth import get_user_model
from rest_framework import serializers
from secretaria.models import Alumno
from .models import (
    Materia, Lapso, Nota, Asistencia, HorarioClase, IncidenteDisciplinario,
    MaterialEstudio, EventoCalendario,
    PlanEvaluacion, BloqueEvaluacion, ItemEvaluacion, NotaItemEvaluacion, Docente,
    PaqueteHorario, PaqueteHorarioGrado, BloqueHorario, DisponibilidadDocente,
    PeriodoEscolar, GradoSeccion, IncidenciaMigracionAcademica,
)
from .services import calcular_rendimiento_seccion


class PeriodoEscolarSerializer(serializers.ModelSerializer):
    sede_nombre = serializers.CharField(source='sede.nombre', read_only=True)

    class Meta:
        model = PeriodoEscolar
        fields = [
            'id', 'sede', 'sede_nombre', 'nombre', 'fecha_inicio', 'fecha_fin',
            'estado', 'creado_en',
        ]
        # El ciclo de vida solo cambia mediante los endpoints auditados
        # /activar/ y /cerrar/. Aceptarlo en el CRUD permitiría saltarse sus
        # validaciones y la bitácora.
        read_only_fields = ['estado', 'creado_en']

    def validate(self, attrs):
        sede = attrs.get('sede', getattr(self.instance, 'sede', None))
        fecha_inicio = attrs.get('fecha_inicio', getattr(self.instance, 'fecha_inicio', None))
        fecha_fin = attrs.get('fecha_fin', getattr(self.instance, 'fecha_fin', None))

        if self.instance and sede and sede.pk != self.instance.sede_id:
            raise serializers.ValidationError({
                'sede': 'La sede de un período existente no se puede cambiar.',
            })
        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            raise serializers.ValidationError({
                'fecha_fin': 'La fecha de fin no puede preceder al inicio.',
            })
        if sede and fecha_inicio and fecha_fin:
            solapado = PeriodoEscolar.objects.filter(
                sede=sede,
                fecha_inicio__lte=fecha_fin,
                fecha_fin__gte=fecha_inicio,
            )
            if self.instance:
                solapado = solapado.exclude(pk=self.instance.pk)
            if solapado.exists():
                raise serializers.ValidationError({
                    'fecha_inicio': 'Las fechas se solapan con otro período de esta sede.',
                })
        return attrs


class GradoSeccionSerializer(serializers.ModelSerializer):
    periodo_id = serializers.PrimaryKeyRelatedField(
        source='periodo', queryset=PeriodoEscolar.objects.select_related('sede').all()
    )
    periodo_nombre = serializers.CharField(source='periodo.nombre', read_only=True)
    sede = serializers.IntegerField(source='periodo.sede_id', read_only=True)

    class Meta:
        model = GradoSeccion
        fields = [
            'id', 'periodo_id', 'periodo_nombre', 'sede', 'nombre', 'codigo', 'activo',
        ]


class IncidenciaMigracionAcademicaSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidenciaMigracionAcademica
        fields = ['id', 'tipo', 'modelo', 'objeto_id', 'detalle', 'resuelta', 'creada_en']
        read_only_fields = fields


# ─────────────────────────────────────────────
# MATERIA
# ─────────────────────────────────────────────
class MateriaSerializer(serializers.ModelSerializer):
    # Mostrar id y username del docente en GET; aceptar id (o null) en escritura
    docente_id       = serializers.PrimaryKeyRelatedField(
        source='docente', queryset=get_user_model().objects.all(),
        required=False, allow_null=True,
    )
    docente_username = serializers.SerializerMethodField()
    docente_nombre = serializers.SerializerMethodField()
    periodo_id = serializers.PrimaryKeyRelatedField(
        source='periodo', queryset=PeriodoEscolar.objects.select_related('sede').all(),
        required=False, allow_null=True,
    )
    seccion_id = serializers.PrimaryKeyRelatedField(
        source='grado', queryset=GradoSeccion.objects.select_related('periodo').all(),
        required=False, allow_null=True,
    )
    grado_id = serializers.IntegerField(read_only=True)

    class Meta:
        model  = Materia
        fields = [
            'id', 'nombre', 'codigo', 'grado_seccion', 'docente_id', 'docente_username',
            'docente_nombre',
            'activa', 'horas_academicas', 'sede', 'periodo_id', 'seccion_id', 'grado_id',
            # Plan de Evaluación (sistema nuevo) — editables solo por admin/control de estudios
            'tipo_evaluacion', 'aporta_a_todas_las_materias', 'puntos_aporte_externo', 'cuenta_para_promedio',
        ]
        # Desactivamos los UniqueTogetherValidator auto-generados por DRF para
        # UniqueConstraint condicionales: DRF fuerza required=True en sede/periodo_id/
        # seccion_id antes de validate(), rompiendo el alta cuando se deriva el
        # contexto desde seccion_id o desde grado_seccion. La unicidad se valida
        # explícitamente en validate().
        validators = []
        extra_kwargs = {
            'grado_seccion': {'required': False, 'allow_blank': True},
        }

    def get_docente_username(self, obj):
        if obj.docente:
            return obj.docente.username
        return None

    def get_docente_nombre(self, obj):
        return obj.docente.nombre_completo if obj.docente else None

    def validate_puntos_aporte_externo(self, value):
        if value is None:
            return None
        if value <= 0 or value > 20:
            raise serializers.ValidationError('Los puntos de aporte externo deben ser mayores que 0 y hasta 20.')
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        tipo = attrs.get('tipo_evaluacion', getattr(self.instance, 'tipo_evaluacion', 'numerica'))
        aporta = attrs.get(
            'aporta_a_todas_las_materias',
            getattr(self.instance, 'aporta_a_todas_las_materias', False),
        )
        if tipo != 'numerica':
            attrs['aporta_a_todas_las_materias'] = False
            attrs['puntos_aporte_externo'] = None
        elif not aporta:
            attrs['puntos_aporte_externo'] = None
        return attrs

    def validate_docente_id(self, value):
        # Solo se puede asignar como docente a un usuario cuyo perfil tenga rol 'docente'.
        if value is None:
            return value
        rol = getattr(getattr(value, 'perfil', None), 'rol', None)
        if rol != 'docente':
            raise serializers.ValidationError(
                'El usuario seleccionado no tiene rol "docente" y no puede ser asignado como docente de una materia.'
            )
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        periodo = attrs.get('periodo', getattr(self.instance, 'periodo', None))
        grado = attrs.get('grado', getattr(self.instance, 'grado', None))
        sede = attrs.get('sede', getattr(self.instance, 'sede', None))
        if grado:
            if periodo and grado.periodo_id != periodo.id:
                raise serializers.ValidationError({'seccion_id': 'La sección pertenece a otro período.'})
            if sede and grado.periodo.sede_id != sede.id:
                raise serializers.ValidationError({'seccion_id': 'La sección pertenece a otra sede.'})
            attrs['grado_seccion'] = grado.nombre
            attrs['periodo'] = grado.periodo
            attrs['sede'] = grado.periodo.sede
            periodo = grado.periodo
            sede = grado.periodo.sede
        else:
            grado_txt = (attrs.get('grado_seccion', getattr(self.instance, 'grado_seccion', '')) or '').strip()
            if not grado_txt:
                raise serializers.ValidationError({'grado_seccion': 'Debes indicar el grado / sección.'})
            attrs['grado_seccion'] = grado_txt

        nombre = (attrs.get('nombre', getattr(self.instance, 'nombre', '')) or '').strip()
        if nombre:
            duplicadas = Materia.objects.all()
            if self.instance:
                duplicadas = duplicadas.exclude(pk=self.instance.pk)
            if grado and sede and periodo:
                existe = duplicadas.filter(sede=sede, periodo=periodo, grado=grado, nombre=nombre).exists()
            elif not grado:
                existe = duplicadas.filter(grado__isnull=True, nombre=nombre, grado_seccion=attrs.get('grado_seccion', '')).exists()
            else:
                existe = False
            if existe:
                raise serializers.ValidationError({
                    'nombre': 'Ya existe una materia con ese nombre en este grado.',
                })
        return attrs


# ─────────────────────────────────────────────
# DOCENTE
# ─────────────────────────────────────────────
class DisponibilidadDocenteSerializer(serializers.ModelSerializer):
    dia_semana_label = serializers.SerializerMethodField()

    class Meta:
        model  = DisponibilidadDocente
        fields = ['id', 'docente', 'dia_semana', 'dia_semana_label', 'hora_inicio', 'hora_fin']
        extra_kwargs = {'docente': {'required': False}}

    def get_dia_semana_label(self, obj):
        return obj.get_dia_semana_display()


class DocenteSerializer(serializers.ModelSerializer):
    user_id         = serializers.IntegerField(source='user.id', read_only=True)
    username        = serializers.CharField(source='user.username', read_only=True)
    nombre_completo = serializers.SerializerMethodField()
    rol             = serializers.SerializerMethodField()
    materias        = serializers.SerializerMethodField()
    disponibilidades = DisponibilidadDocenteSerializer(many=True, read_only=True)

    class Meta:
        model  = Docente
        fields = [
            'id', 'user', 'empleado',
            'user_id', 'username', 'nombre_completo', 'rol',
            'titulo_academico', 'especialidad', 'fecha_ingreso', 'telefono',
            'email_institucional', 'observaciones', 'activo', 'sede',
            'materias', 'horas_semanales_tope', 'horas_semanales_objetivo',
            'disponibilidades',
        ]
        extra_kwargs = {
            'user': {'write_only': True},
        }

    def get_nombre_completo(self, obj):
        nombre = f"{obj.user.first_name} {obj.user.last_name}".strip()
        return nombre or obj.user.username

    def get_rol(self, obj):
        return getattr(getattr(obj.user, 'perfil', None), 'rol', None)

    def get_materias(self, obj):
        return [
            {
                'id': m.id,
                'nombre': m.nombre,
                'grado_seccion': m.grado_seccion,
                'horas_academicas': m.horas_academicas,
            }
            for m in obj.materias_asignadas
        ]


# ─────────────────────────────────────────────
# LAPSO
# ─────────────────────────────────────────────
class LapsoSerializer(serializers.ModelSerializer):
    periodo_id = serializers.PrimaryKeyRelatedField(
        source='periodo', queryset=PeriodoEscolar.objects.all(), required=False, allow_null=True
    )
    periodo_detalle = PeriodoEscolarSerializer(source='periodo', read_only=True)

    class Meta:
        model  = Lapso
        fields = [
            'id', 'nombre', 'periodo_escolar', 'periodo_id', 'periodo_detalle',
            'fecha_inicio', 'fecha_fin', 'activo',
        ]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        periodo = attrs.get('periodo', getattr(self.instance, 'periodo', None))
        if periodo:
            attrs['periodo_escolar'] = periodo.nombre
        return attrs


# ─────────────────────────────────────────────
# NOTA
# ─────────────────────────────────────────────
class NotaSerializer(serializers.ModelSerializer):
    alumno_nombre  = serializers.SerializerMethodField()
    materia_nombre = serializers.SerializerMethodField()
    lapso_nombre   = serializers.SerializerMethodField()
    aprobado       = serializers.SerializerMethodField()

    class Meta:
        model  = Nota
        fields = [
            'id',
            'alumno_id', 'alumno_nombre',
            'materia_id', 'materia_nombre',
            'lapso_id', 'lapso_nombre',
            'evaluacion_1', 'evaluacion_2', 'evaluacion_3', 'evaluacion_4',
            'definitiva', 'aprobado',
            'observaciones',
        ]

    def get_alumno_nombre(self, obj):
        return f"{obj.alumno.nombre} {obj.alumno.apellido}"

    def get_materia_nombre(self, obj):
        return obj.materia.nombre

    def get_lapso_nombre(self, obj):
        return str(obj.lapso)

    def get_aprobado(self, obj):
        return obj.aprobado


# ─────────────────────────────────────────────
# NOTA — escritura individual (usado internamente)
# ─────────────────────────────────────────────
class NotaWriteSerializer(serializers.Serializer):
    """Serializer para una sola nota dentro del bulk de NotasGradoView."""
    alumno_id     = serializers.IntegerField()
    evaluacion_1  = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    evaluacion_2  = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    evaluacion_3  = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    evaluacion_4  = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    observaciones = serializers.CharField(required=False, allow_blank=True, default='')

    def validate(self, data):
        # Validar rango 0-20 para cada evaluación presente
        for campo in ['evaluacion_1', 'evaluacion_2', 'evaluacion_3', 'evaluacion_4']:
            valor = data.get(campo)
            if valor is not None and not (0 <= valor <= 20):
                raise serializers.ValidationError(
                    {campo: 'La nota debe estar entre 0 y 20.'}
                )
        return data


# ─────────────────────────────────────────────
# NOTA — BULK (lista de notas para un grado)
# ─────────────────────────────────────────────
class NotaBulkSerializer(serializers.Serializer):
    """
    Recibe {materia_id, lapso_id, notas: [{alumno_id, eval_1..4, observaciones}]}
    y guarda/actualiza todas las notas del grado en una sola llamada.
    """
    materia_id = serializers.IntegerField()
    lapso_id   = serializers.IntegerField()
    notas      = NotaWriteSerializer(many=True)


# ─────────────────────────────────────────────
# ASISTENCIA
# ─────────────────────────────────────────────
def estado_a_booleanos(estado):
    """'R' cuenta como presente (llegó tarde, pero asistió)."""
    if estado in ('P', 'R'):
        return True, False
    if estado == 'J':
        return False, True
    return False, False  # 'A'


class AsistenciaSerializer(serializers.ModelSerializer):
    alumno_nombre = serializers.SerializerMethodField()

    class Meta:
        model  = Asistencia
        fields = ['id', 'alumno_id', 'alumno_nombre', 'fecha', 'presente', 'justificada', 'estado', 'observacion', 'actualizado_en', 'periodo_id', 'grado_id', 'sede_id', 'jornada_id']

    def get_alumno_nombre(self, obj):
        return f"{obj.alumno.nombre} {obj.alumno.apellido}"


# ─────────────────────────────────────────────
# ASISTENCIA — registro individual dentro del bulk
# ─────────────────────────────────────────────
class AsistenciaRegistroSerializer(serializers.Serializer):
    alumno_id   = serializers.IntegerField()
    # 'estado' es la fuente de verdad para escrituras nuevas (incluye 'R').
    # presente/justificada quedan como fallback opcional para no romper
    # integraciones que aún no migraron al campo nuevo.
    estado      = serializers.ChoiceField(choices=Asistencia.ESTADOS, required=False, allow_null=True)
    presente    = serializers.BooleanField(required=False)
    justificada = serializers.BooleanField(required=False, default=False)
    observacion = serializers.CharField(required=False, allow_blank=True, default='')
    # `actualizado_en` del registro tal como lo cargó el cliente (null si aún
    # no existía). Si viene y no coincide con el actual, alguien más lo
    # modificó entretanto y el guardado se rechaza (409). Si no viene, no se
    # verifica (clientes que aún no lo envían).
    actualizado_en = serializers.DateTimeField(required=False, allow_null=True)

    def validate(self, data):
        if 'estado' not in data or data.get('estado') is None:
            if 'presente' not in data:
                raise serializers.ValidationError('Se requiere "estado" o "presente".')
            return data
        data['presente'], data['justificada'] = estado_a_booleanos(data['estado'])
        return data


# ─────────────────────────────────────────────
# ASISTENCIA — BULK (asistencia de un grado completo en un día)
# ─────────────────────────────────────────────
class AsistenciaBulkSerializer(serializers.Serializer):
    """
    Recibe {fecha, grado_seccion, registros: [{alumno_id, presente, justificada, observacion}]}
    y guarda/actualiza la asistencia de todos los alumnos de un grado en un solo request.
    """
    fecha         = serializers.DateField()
    grado_seccion = serializers.CharField(max_length=50)
    periodo_id     = serializers.IntegerField(required=False, allow_null=True)
    seccion_id     = serializers.IntegerField(required=False, allow_null=True)
    jornada_id     = serializers.IntegerField(required=False, allow_null=True)
    version        = serializers.IntegerField(min_value=0)
    registros     = AsistenciaRegistroSerializer(many=True)


# ─────────────────────────────────────────────
# HORARIO DE CLASE
# ─────────────────────────────────────────────
class MateriaMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Materia
        fields = ['id', 'nombre', 'grado_seccion']


class HorarioClaseSerializer(serializers.ModelSerializer):
    materia      = MateriaMiniSerializer(read_only=True)
    materia_id   = serializers.PrimaryKeyRelatedField(
        queryset=Materia.objects.all(), source='materia', write_only=True
    )
    # No es write_only: el frontend (GrillaHorario/useHorarios) necesita
    # leer de vuelta a qué bloque pertenece cada clase para ubicarla en la
    # grilla y detectar conflictos.
    bloque_id    = serializers.PrimaryKeyRelatedField(
        queryset=BloqueHorario.objects.all(), source='bloque',
        required=False, allow_null=True,
    )
    dia_semana_label = serializers.SerializerMethodField()
    periodo_id = serializers.PrimaryKeyRelatedField(
        source='periodo', queryset=PeriodoEscolar.objects.all(), required=False, allow_null=True,
    )
    seccion_id = serializers.PrimaryKeyRelatedField(
        source='grado', queryset=GradoSeccion.objects.all(), required=False, allow_null=True,
    )

    class Meta:
        model  = HorarioClase
        fields = [
            'id', 'materia', 'materia_id',
            'dia_semana', 'dia_semana_label',
            'hora_inicio', 'hora_fin', 'aula',
            'bloque_id', 'pineado', 'periodo_id', 'seccion_id',
        ]
        extra_kwargs = {
            # Se derivan de `bloque` en validate() cuando se manda bloque_id
            # (flujo nuevo desde la grilla). Siguen siendo obligatorios si no
            # se manda ningún bloque.
            'hora_inicio': {'required': False},
            'hora_fin': {'required': False},
            'dia_semana': {'required': False},
        }

    def get_dia_semana_label(self, obj):
        return obj.get_dia_semana_display()

    def validate(self, attrs):
        bloque = attrs.get('bloque', getattr(self.instance, 'bloque', None))
        materia = attrs.get('materia', getattr(self.instance, 'materia', None))
        grado = attrs.get('grado', getattr(self.instance, 'grado', None))
        periodo = attrs.get('periodo', getattr(self.instance, 'periodo', None))
        grado = grado or getattr(materia, 'grado', None)
        if bloque is not None:
            if bloque.tipo != 'clase':
                raise serializers.ValidationError({'bloque_id': 'Solo se pueden usar bloques de tipo clase.'})
            if materia and not materia.activa:
                raise serializers.ValidationError({'materia_id': 'No se puede programar una materia inactiva.'})
            if materia and materia.sede_id != bloque.paquete.sede_id:
                raise serializers.ValidationError({'materia_id': 'La materia y el bloque pertenecen a sedes distintas.'})
            if periodo and bloque.paquete.periodo_id and bloque.paquete.periodo_id != periodo.id:
                raise serializers.ValidationError({'bloque_id': 'El bloque pertenece a otro período escolar.'})
            if grado and not bloque.paquete.grados.filter(grado_id=grado.id).exists():
                raise serializers.ValidationError({'seccion_id': 'La sección no pertenece al paquete del bloque.'})
            attrs['dia_semana'] = bloque.dia_semana
            attrs['hora_inicio'] = bloque.hora_inicio
            attrs['hora_fin'] = bloque.hora_fin
        else:
            actuales = self.instance
            if attrs.get('dia_semana') is None and not (actuales and actuales.dia_semana):
                raise serializers.ValidationError({
                    'dia_semana': 'Este campo es requerido si no se especifica un bloque.'
                })
            faltantes = [
                campo for campo in ('hora_inicio', 'hora_fin')
                if attrs.get(campo) is None and not (actuales and getattr(actuales, campo, None))
            ]
            if faltantes:
                raise serializers.ValidationError({
                    campo: 'Este campo es requerido si no se especifica un bloque.'
                    for campo in faltantes
                })
        return attrs


# ─────────────────────────────────────────────
# PAQUETE DE HORARIO / BLOQUE / DISPONIBILIDAD (rediseño 2026-09)
# ─────────────────────────────────────────────
class PaqueteHorarioGradoSerializer(serializers.ModelSerializer):
    seccion_id = serializers.PrimaryKeyRelatedField(
        source='grado', queryset=GradoSeccion.objects.all(), required=False, allow_null=True,
    )
    class Meta:
        model  = PaqueteHorarioGrado
        fields = ['id', 'paquete', 'grado_seccion', 'seccion_id']
        extra_kwargs = {'paquete': {'required': False}}

    def validate(self, attrs):
        attrs = super().validate(attrs)
        grado = attrs.get('grado', getattr(self.instance, 'grado', None))
        paquete = attrs.get('paquete', getattr(self.instance, 'paquete', None))
        if grado:
            if paquete and paquete.periodo_id and grado.periodo_id != paquete.periodo_id:
                raise serializers.ValidationError({'seccion_id': 'La sección pertenece a otro período.'})
            attrs['grado_seccion'] = grado.nombre
        return attrs


class BloqueHorarioSerializer(serializers.ModelSerializer):
    dia_semana_label = serializers.SerializerMethodField()

    class Meta:
        model  = BloqueHorario
        fields = [
            'id', 'paquete', 'dia_semana', 'dia_semana_label',
            'orden', 'hora_inicio', 'hora_fin', 'tipo',
        ]
        extra_kwargs = {'paquete': {'required': False}}

    def get_dia_semana_label(self, obj):
        return obj.get_dia_semana_display()


class PaqueteHorarioSerializer(serializers.ModelSerializer):
    grados = serializers.SerializerMethodField()
    creado_por_username = serializers.SerializerMethodField()
    periodo_id = serializers.PrimaryKeyRelatedField(
        source='periodo', queryset=PeriodoEscolar.objects.all(), required=False, allow_null=True,
    )

    class Meta:
        model  = PaqueteHorario
        fields = [
            'id', 'nombre', 'periodo_escolar', 'periodo_id', 'sede', 'estado',
            'creado_por', 'creado_por_username', 'creado_en', 'actualizado_en',
            'grados',
        ]
        read_only_fields = ['estado', 'creado_por', 'creado_en', 'actualizado_en']

    def get_grados(self, obj):
        return list(obj.grados.values_list('grado_seccion', flat=True))

    def get_creado_por_username(self, obj):
        return obj.creado_por.username if obj.creado_por else None

    def validate(self, attrs):
        attrs = super().validate(attrs)
        periodo = attrs.get('periodo', getattr(self.instance, 'periodo', None))
        sede = attrs.get('sede', getattr(self.instance, 'sede', None))
        if periodo:
            if sede and periodo.sede_id != sede.id:
                raise serializers.ValidationError({'periodo_id': 'El período pertenece a otra sede.'})
            attrs['sede'] = periodo.sede
            attrs['periodo_escolar'] = periodo.nombre
        return attrs


# ─────────────────────────────────────────────
# INCIDENTE DISCIPLINARIO
# ─────────────────────────────────────────────
class IncidenteDisciplinarioSerializer(serializers.ModelSerializer):
    alumno_id        = serializers.PrimaryKeyRelatedField(source='alumno', queryset=Alumno.objects.all())
    alumno_nombre    = serializers.SerializerMethodField()
    severidad_label  = serializers.SerializerMethodField()
    registrado_por_username = serializers.SerializerMethodField()
    registrado_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model  = IncidenteDisciplinario
        fields = [
            'id', 'alumno_id', 'alumno_nombre', 'fecha', 'descripcion',
            'severidad', 'severidad_label', 'adjunto',
            'registrado_por_username', 'registrado_por_nombre', 'created_at',
        ]
        read_only_fields = ['fecha', 'created_at']

    def get_alumno_nombre(self, obj):
        return f"{obj.alumno.nombre} {obj.alumno.apellido}"

    def get_severidad_label(self, obj):
        return obj.get_severidad_display()

    def get_registrado_por_username(self, obj):
        return obj.registrado_por.username if obj.registrado_por else None

    def get_registrado_por_nombre(self, obj):
        return obj.registrado_por.nombre_completo if obj.registrado_por else None


# ─────────────────────────────────────────────
# MATERIA — MINI (para "mis materias" del docente)
# ─────────────────────────────────────────────
class MateriaDocenteSerializer(serializers.ModelSerializer):
    cantidad_alumnos = serializers.SerializerMethodField()
    porcentaje_aprobados = serializers.SerializerMethodField()

    class Meta:
        model  = Materia
        fields = ['id', 'nombre', 'codigo', 'grado_seccion', 'tipo_evaluacion', 'cantidad_alumnos', 'porcentaje_aprobados']

    def get_cantidad_alumnos(self, obj):
        if not obj.grado_seccion:
            return 0
        return Alumno.objects.filter(grado_seccion__iexact=obj.grado_seccion).count()

    def get_porcentaje_aprobados(self, obj):
        # Cache por grado_seccion dentro del propio serializer: un docente
        # puede tener varias materias en la misma sección (evita recalcular
        # el rendimiento de esa sección más de una vez en la misma lista).
        cache = self.context.setdefault('_rendimiento_cache', {})
        if obj.grado_seccion not in cache:
            cache[obj.grado_seccion] = calcular_rendimiento_seccion(obj.grado_seccion)
        rendimiento = cache[obj.grado_seccion]
        for entrada in rendimiento['por_materia']:
            if entrada['materia_id'] == obj.id:
                return entrada['porcentaje_aprobados']
        return None


# ─────────────────────────────────────────────
# MATERIAL DE ESTUDIO
# ─────────────────────────────────────────────
class MaterialEstudioSerializer(serializers.ModelSerializer):
    materia_id       = serializers.PrimaryKeyRelatedField(source='materia', queryset=Materia.objects.all())
    materia_nombre   = serializers.SerializerMethodField()
    publicado_por_username = serializers.SerializerMethodField()
    publicado_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model  = MaterialEstudio
        fields = [
            'id', 'materia_id', 'materia_nombre', 'titulo', 'descripcion',
            'archivo', 'enlace', 'publicado_por_username', 'publicado_por_nombre', 'fecha',
        ]
        read_only_fields = ['fecha']

    def get_materia_nombre(self, obj):
        return obj.materia.nombre

    def get_publicado_por_username(self, obj):
        return obj.publicado_por.username if obj.publicado_por else None

    def get_publicado_por_nombre(self, obj):
        return obj.publicado_por.nombre_completo if obj.publicado_por else None

    def validate_enlace(self, value):
        # El campo es opcional (blank=True); solo se valida el esquema si
        # trae contenido, para evitar XSS vía "javascript:" u otros esquemas
        # no http(s) que el frontend renderiza directo en un <a href>.
        if value:
            value = value.strip()
            if value and not (value.startswith('http://') or value.startswith('https://')):
                raise serializers.ValidationError(
                    'El enlace debe comenzar con http:// o https://.'
                )
        return value


# ─────────────────────────────────────────────
# EVENTO DE CALENDARIO
# ─────────────────────────────────────────────
class EventoCalendarioSerializer(serializers.ModelSerializer):
    tipo_label = serializers.SerializerMethodField()

    class Meta:
        model  = EventoCalendario
        fields = ['id', 'titulo', 'fecha', 'hora', 'descripcion', 'tipo', 'tipo_label']

    def get_tipo_label(self, obj):
        return obj.get_tipo_display()


# ─────────────────────────────────────────────
# PLAN DE EVALUACIÓN — lectura (GET, respuesta anidada)
# ─────────────────────────────────────────────
class ItemEvaluacionSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ItemEvaluacion
        fields = ['id', 'nombre', 'fecha', 'valor_maximo', 'orden']


class BloqueEvaluacionSerializer(serializers.ModelSerializer):
    items = ItemEvaluacionSerializer(many=True, read_only=True)

    class Meta:
        model  = BloqueEvaluacion
        fields = ['id', 'nombre', 'total_puntos', 'modo', 'orden', 'items']


class PlanEvaluacionSerializer(serializers.ModelSerializer):
    # Django crea automáticamente el atributo <fk>_id para cada ForeignKey,
    # por eso alcanza con IntegerField(read_only=True) sin declarar source.
    materia_id = serializers.IntegerField(read_only=True)
    lapso_id   = serializers.IntegerField(read_only=True)
    bloques    = BloqueEvaluacionSerializer(many=True, read_only=True)

    class Meta:
        model  = PlanEvaluacion
        fields = ['id', 'materia_id', 'lapso_id', 'version', 'bloques']


# ─────────────────────────────────────────────
# PLAN DE EVALUACIÓN — escritura (POST/PATCH, payload anidado)
# ─────────────────────────────────────────────
class ItemEvaluacionInputSerializer(serializers.Serializer):
    # 'id' es opcional: si viene y coincide con un ítem existente del bloque,
    # se actualiza en lugar de recrearse (preserva las notas ya cargadas,
    # que están ligadas al item_id vía NotaItemEvaluacion).
    id           = serializers.IntegerField(required=False)
    nombre       = serializers.CharField(max_length=150)
    fecha        = serializers.DateField(required=False, allow_null=True)
    valor_maximo = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    orden        = serializers.IntegerField(required=False, default=0)


class BloqueEvaluacionInputSerializer(serializers.Serializer):
    id           = serializers.IntegerField(required=False)
    nombre       = serializers.CharField(max_length=100)
    total_puntos = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    modo         = serializers.ChoiceField(choices=BloqueEvaluacion.MODO_CHOICES, required=False, default='puntos')
    orden        = serializers.IntegerField(required=False, default=0)
    items        = ItemEvaluacionInputSerializer(many=True)


class PlanEvaluacionInputSerializer(serializers.Serializer):
    """Payload compartido por POST y PATCH de PlanEvaluacionView.
    materia_id/lapso_id NO van aquí: se toman de los query params
    (?materia_id=&lapso_id=), igual en los 3 métodos del endpoint."""
    expected_version = serializers.IntegerField(required=False, min_value=1, write_only=True)
    bloques = BloqueEvaluacionInputSerializer(many=True)


# ─────────────────────────────────────────────
# NOTAS DEL PLAN DE EVALUACIÓN — bulk (POST)
# ─────────────────────────────────────────────
class NotaItemInputSerializer(serializers.Serializer):
    item_id        = serializers.IntegerField()
    alumno_id      = serializers.IntegerField()
    valor_numerico = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, allow_null=True)
    valor_letra    = serializers.ChoiceField(choices=NotaItemEvaluacion.LETRA_CHOICES, required=False, allow_null=True)


class NotaItemBulkSerializer(serializers.Serializer):
    """
    Recibe {materia_id, lapso_id, notas: [{item_id, alumno_id, valor_numerico|valor_letra}]}
    y guarda/actualiza las notas por ítem del plan de evaluación en una sola llamada.
    Mismo estilo que NotaBulkSerializer (sistema de Nota clásico).
    """
    materia_id = serializers.IntegerField()
    lapso_id   = serializers.IntegerField()
    notas      = NotaItemInputSerializer(many=True)
