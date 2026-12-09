"""Modelos de dominio del Consejo de Evaluación Digital.

Invariantes no negociables:
- Ninguna regla académica (escala, umbral, redondeo, topes, elegibilidad) se
  hardcodea en lógica de negocio: viven en ``CouncilConfiguration`` versionada
  por sede y se congelan en ``EvaluationCouncil.configuracion_snapshot`` al
  iniciar sesión.
- Las notas originales (``academico.Nota`` y ``academico.NotaItemEvaluacion``)
  nunca se alteran durante la preparación, simulación o ejecución del consejo.
- Separación explícita entre snapshot (``GradeSnapshot``), propuesta
  (``AdjustmentProposal``), aprobación (``AdjustmentApproval``), ajuste
  consolidado (``GradeAdjustment``) y acta (``CouncilMinutes``).
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from simple_history.models import HistoricalRecords


class CouncilConfiguration(models.Model):
    """Configuración institucional versionada del Consejo de Evaluación."""

    METODOS_REDONDEO = (
        ('ROUND_HALF_UP', 'Mitad hacia arriba (estándar)'),
        ('ROUND_HALF_EVEN', 'Mitad al par (bancario)'),
        ('ROUND_DOWN', 'Truncamiento hacia abajo'),
        ('ROUND_UP', 'Redondeo hacia arriba'),
    )
    ORDENES_DISCUSION = (
        ('apellido', 'Alfabético por apellido'),
        ('promedio_asc', 'Menor a mayor promedio'),
        ('promedio_desc', 'Mayor a menor promedio'),
        ('reprobadas_desc', 'Mayor número de materias reprobadas'),
    )
    POLITICAS_APROBACION = (
        ('coordinador_o_docente', 'Gestión académica (director, coordinador, secretaría) o docente titular'),
        ('docente_requerido', 'Docente titular o gestión académica'),
        ('doble_confirmacion', 'Doble confirmación (dos usuarios autorizados)'),
    )

    sede = models.ForeignKey(
        'multisede.Sede',
        on_delete=models.PROTECT,
        related_name='configuraciones_consejo',
    )
    version = models.PositiveIntegerField(default=1)
    nombre = models.CharField(max_length=120)
    activa = models.BooleanField(default=True)
    vigente_desde = models.DateField(null=True, blank=True)
    vigente_hasta = models.DateField(null=True, blank=True)

    # Escala, umbral y redondeo (obligatorios y validados)
    escala_minima = models.DecimalField(max_digits=5, decimal_places=2)
    escala_maxima = models.DecimalField(max_digits=5, decimal_places=2)
    umbral_aprobatorio = models.DecimalField(max_digits=5, decimal_places=2)
    decimales_calculo = models.PositiveSmallIntegerField(default=2)
    metodo_redondeo = models.CharField(
        max_length=20, choices=METODOS_REDONDEO, default='ROUND_HALF_UP',
    )
    redondeo_promedio = models.CharField(
        max_length=20, choices=METODOS_REDONDEO, default='ROUND_HALF_UP',
    )

    # Topes y elegibilidad de ajustes
    max_ajuste_por_materia = models.DecimalField(max_digits=5, decimal_places=2)
    max_ajuste_por_estudiante = models.DecimalField(max_digits=5, decimal_places=2)
    permitir_ajustes_negativos = models.BooleanField(default=False)
    incluir_materias_literales = models.BooleanField(default=False)
    solo_materias_para_promedio = models.BooleanField(default=True)
    requiere_fundamento_academico = models.BooleanField(default=True)
    criterios_elegibilidad = models.JSONField(default=dict, blank=True)

    # Operación, UX y motor de sugerencias
    semaforo_habilitado = models.BooleanField(default=True)
    semaforo_umbrales = models.JSONField(default=dict, blank=True)
    orden_discusion = models.CharField(
        max_length=20, choices=ORDENES_DISCUSION, default='apellido',
    )
    politica_aprobacion = models.CharField(
        max_length=25, choices=POLITICAS_APROBACION, default='coordinador_o_docente',
    )
    permitir_inicio_incompleto = models.BooleanField(default=False)
    permitir_reapertura = models.BooleanField(default=True)
    presupuesto_motor_sugerencias = models.JSONField(default=dict, blank=True)

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='configuraciones_consejo_creadas',
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ['sede_id', '-version']
        constraints = [
            models.UniqueConstraint(
                fields=('sede', 'version'),
                name='consejo_config_sede_version_unica',
            ),
            models.CheckConstraint(
                condition=models.Q(escala_maxima__gt=models.F('escala_minima')),
                name='consejo_config_escala_valida',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(umbral_aprobatorio__gte=models.F('escala_minima'))
                    & models.Q(umbral_aprobatorio__lte=models.F('escala_maxima'))
                ),
                name='consejo_config_umbral_en_rango',
            ),
            models.CheckConstraint(
                condition=models.Q(max_ajuste_por_materia__gte=0),
                name='consejo_config_max_materia_no_negativo',
            ),
            models.CheckConstraint(
                condition=models.Q(max_ajuste_por_estudiante__gte=0),
                name='consejo_config_max_estudiante_no_negativo',
            ),
            models.CheckConstraint(
                condition=models.Q(decimales_calculo__lte=4),
                name='consejo_config_decimales_acotados',
            ),
        ]
        verbose_name = 'Configuración de Consejo'
        verbose_name_plural = 'Configuraciones de Consejo'

    def clean(self):
        super().clean()
        if (
            self.escala_minima is not None
            and self.escala_maxima is not None
            and self.escala_maxima <= self.escala_minima
        ):
            raise ValidationError({
                'escala_maxima': 'La escala máxima debe ser mayor a la escala mínima.',
            })
        if (
            self.umbral_aprobatorio is not None
            and self.escala_minima is not None
            and self.escala_maxima is not None
            and not (self.escala_minima <= self.umbral_aprobatorio <= self.escala_maxima)
        ):
            raise ValidationError({
                'umbral_aprobatorio': 'El umbral aprobatorio debe estar dentro de la escala.',
            })
        if self.vigente_desde and self.vigente_hasta and self.vigente_hasta < self.vigente_desde:
            raise ValidationError({
                'vigente_hasta': 'La fecha de fin de vigencia no puede preceder al inicio.',
            })
        if (
            self.max_ajuste_por_materia is not None
            and self.max_ajuste_por_estudiante is not None
            and self.max_ajuste_por_estudiante < self.max_ajuste_por_materia
        ):
            raise ValidationError({
                'max_ajuste_por_estudiante': (
                    'El máximo ajustable por estudiante no puede ser menor al máximo por materia.'
                ),
            })

    def to_snapshot_dict(self):
        """Representación serializable inmutable para congelar al iniciar sesión."""
        return {
            'id': self.id,
            'sede_id': self.sede_id,
            'version': self.version,
            'nombre': self.nombre,
            'vigente_desde': self.vigente_desde.isoformat() if self.vigente_desde else None,
            'vigente_hasta': self.vigente_hasta.isoformat() if self.vigente_hasta else None,
            'escala_minima': str(self.escala_minima),
            'escala_maxima': str(self.escala_maxima),
            'umbral_aprobatorio': str(self.umbral_aprobatorio),
            'decimales_calculo': self.decimales_calculo,
            'metodo_redondeo': self.metodo_redondeo,
            'redondeo_promedio': self.redondeo_promedio,
            'max_ajuste_por_materia': str(self.max_ajuste_por_materia),
            'max_ajuste_por_estudiante': str(self.max_ajuste_por_estudiante),
            'permitir_ajustes_negativos': self.permitir_ajustes_negativos,
            'incluir_materias_literales': self.incluir_materias_literales,
            'solo_materias_para_promedio': self.solo_materias_para_promedio,
            'requiere_fundamento_academico': self.requiere_fundamento_academico,
            'criterios_elegibilidad': self.criterios_elegibilidad or {},
            'semaforo_habilitado': self.semaforo_habilitado,
            'semaforo_umbrales': self.semaforo_umbrales or {},
            'orden_discusion': self.orden_discusion,
            'politica_aprobacion': self.politica_aprobacion,
            'permitir_inicio_incompleto': self.permitir_inicio_incompleto,
            'permitir_reapertura': self.permitir_reapertura,
            'presupuesto_motor_sugerencias': self.presupuesto_motor_sugerencias or {},
        }

    def __str__(self):
        return f'{self.nombre} (v{self.version} — {self.sede})'


class EvaluationCouncil(models.Model):
    """Instancia de Consejo de Evaluación para una sección y lapso."""

    ESTADOS = (
        ('borrador', 'Borrador'),
        ('preparado', 'Preparado'),
        ('en_sesion', 'En sesión'),
        ('suspendido', 'Suspendido'),
        ('cerrado', 'Cerrado'),
        ('anulado', 'Anulado'),
    )

    sede = models.ForeignKey(
        'multisede.Sede',
        on_delete=models.PROTECT,
        related_name='consejos_evaluacion',
    )
    periodo = models.ForeignKey(
        'academico.PeriodoEscolar',
        on_delete=models.PROTECT,
        related_name='consejos_evaluacion',
    )
    grado = models.ForeignKey(
        'academico.GradoSeccion',
        on_delete=models.PROTECT,
        related_name='consejos_evaluacion',
    )
    lapso = models.ForeignKey(
        'academico.Lapso',
        on_delete=models.PROTECT,
        related_name='consejos_evaluacion',
    )
    configuracion = models.ForeignKey(
        CouncilConfiguration,
        on_delete=models.PROTECT,
        related_name='consejos',
    )
    # Congelado al iniciar sesión para garantizar reproducibilidad histórica
    configuracion_snapshot = models.JSONField(default=dict, blank=True)

    estado = models.CharField(max_length=15, choices=ESTADOS, default='borrador')
    version = models.PositiveIntegerField(default=1)

    notas_faltantes_override = models.BooleanField(default=False)
    justificacion_override = models.TextField(blank=True)

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='consejos_creados',
    )
    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='consejos_cerrados',
    )
    cerrado_en = models.DateTimeField(null=True, blank=True)
    reabierto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='consejos_reabiertos',
    )
    reabierto_en = models.DateTimeField(null=True, blank=True)
    motivo_reapertura = models.TextField(blank=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ['-creado_en']
        constraints = [
            models.UniqueConstraint(
                fields=('sede', 'periodo', 'grado', 'lapso'),
                condition=models.Q(estado__in=('borrador', 'preparado', 'en_sesion', 'suspendido')),
                name='consejo_activo_unico_por_seccion_lapso',
            ),
        ]
        verbose_name = 'Consejo de Evaluación'
        verbose_name_plural = 'Consejos de Evaluación'

    def clean(self):
        super().clean()
        if self.periodo_id and self.sede_id and self.periodo.sede_id != self.sede_id:
            raise ValidationError({'periodo': 'El período escolar no pertenece a la sede.'})
        if self.grado_id and self.periodo_id and self.grado.periodo_id != self.periodo_id:
            raise ValidationError({'grado': 'La sección no pertenece al período escolar.'})
        if self.lapso_id and self.lapso.periodo_id and self.periodo_id:
            if self.lapso.periodo_id != self.periodo_id:
                raise ValidationError({'lapso': 'El lapso no pertenece al período escolar.'})
        if self.configuracion_id and self.sede_id and self.configuracion.sede_id != self.sede_id:
            raise ValidationError({'configuracion': 'La configuración no pertenece a la sede.'})

    @property
    def configuracion_efectiva(self):
        """Retorna el snapshot congelado si existe, o la configuración referenciada."""
        return self.configuracion_snapshot or self.configuracion.to_snapshot_dict()

    def __str__(self):
        return f'Consejo {self.grado.nombre} — {self.lapso.nombre} ({self.estado})'


class CouncilSession(models.Model):
    """Sesión operativa dentro de un consejo (soporta suspender/reanudar y proyección)."""

    ESTADOS = (
        ('abierta', 'Abierta'),
        ('suspendida', 'Suspendida'),
        ('finalizada', 'Finalizada'),
    )

    council = models.ForeignKey(
        EvaluationCouncil,
        on_delete=models.CASCADE,
        related_name='sessions',
    )
    numero = models.PositiveIntegerField(default=1)
    estado = models.CharField(max_length=15, choices=ESTADOS, default='abierta')
    iniciada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='sesiones_consejo_iniciadas',
    )
    iniciada_en = models.DateTimeField(auto_now_add=True)
    suspendida_en = models.DateTimeField(null=True, blank=True)
    finalizada_en = models.DateTimeField(null=True, blank=True)
    estudiante_activo = models.ForeignKey(
        'CouncilStudent',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    modo_proyeccion = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['council_id', '-numero']
        constraints = [
            models.UniqueConstraint(
                fields=('council', 'numero'),
                name='consejo_sesion_numero_unico',
            ),
        ]
        verbose_name = 'Sesión de Consejo'
        verbose_name_plural = 'Sesiones de Consejo'

    def __str__(self):
        return f'Sesión #{self.numero} — {self.council}'


class CouncilParticipant(models.Model):
    """Participante autorizado en un Consejo de Evaluación."""

    ROLES_CONSEJO = (
        ('coordinador', 'Coordinador'),
        ('docente', 'Docente'),
        ('director', 'Director'),
        ('observador', 'Observador'),
    )

    council = models.ForeignKey(
        EvaluationCouncil,
        on_delete=models.CASCADE,
        related_name='participants',
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='participaciones_consejo',
    )
    rol_consejo = models.CharField(max_length=20, choices=ROLES_CONSEJO)
    presente = models.BooleanField(default=False)
    materias_autorizadas = models.ManyToManyField(
        'academico.Materia',
        blank=True,
        related_name='participantes_consejo',
    )
    invitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='participaciones_consejo_invitadas',
    )
    invitado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['rol_consejo', 'usuario__last_name', 'usuario__first_name']
        constraints = [
            models.UniqueConstraint(
                fields=('council', 'usuario'),
                name='consejo_participante_unico',
            ),
        ]
        verbose_name = 'Participante de Consejo'
        verbose_name_plural = 'Participantes de Consejo'

    def __str__(self):
        return f'{self.usuario} ({self.rol_consejo}) — {self.council_id}'


class CouncilStudent(models.Model):
    """Estudiante evaluado dentro del Consejo de Evaluación."""

    ESTADOS = (
        ('pendiente', 'Pendiente'),
        ('en_discusion', 'En discusión'),
        ('pendiente_aprobacion', 'Pendiente de aprobación'),
        ('revisado_sin_cambios', 'Revisado sin cambios'),
        ('revisado_con_ajustes', 'Revisado con ajustes'),
    )

    council = models.ForeignKey(
        EvaluationCouncil,
        on_delete=models.CASCADE,
        related_name='students',
    )
    alumno = models.ForeignKey(
        'secretaria.Alumno',
        on_delete=models.PROTECT,
        related_name='participaciones_consejo',
    )
    orden = models.PositiveIntegerField(default=0)
    estado = models.CharField(max_length=25, choices=ESTADOS, default='pendiente')

    promedio_original = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    promedio_ajustado = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    materias_reprobadas_original = models.PositiveSmallIntegerField(default=0)
    materias_reprobadas_ajustado = models.PositiveSmallIntegerField(default=0)
    asistencia_porcentaje = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    observacion_consejo = models.TextField(blank=True)

    version = models.PositiveIntegerField(default=1)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='estudiantes_consejo_actualizados',
    )
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['orden', 'alumno__apellido', 'alumno__nombre']
        constraints = [
            models.UniqueConstraint(
                fields=('council', 'alumno'),
                name='consejo_estudiante_unico',
            ),
        ]
        verbose_name = 'Estudiante en Consejo'
        verbose_name_plural = 'Estudiantes en Consejo'

    def __str__(self):
        return f'{self.alumno} — {self.estado}'


class GradeSnapshot(models.Model):
    """Registro inmutable de la calificación original antes de ajustes del consejo."""

    council_student = models.ForeignKey(
        CouncilStudent,
        on_delete=models.CASCADE,
        related_name='snapshots',
    )
    materia = models.ForeignKey(
        'academico.Materia',
        on_delete=models.PROTECT,
        related_name='snapshots_consejo',
    )
    fuente = models.CharField(max_length=20, blank=True)
    tipo_evaluacion = models.CharField(max_length=15, default='numerica')
    cuenta_para_promedio = models.BooleanField(default=True)
    estado_origen = models.CharField(max_length=30, default='sin_datos')

    nota_original = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    nota_literal_original = models.CharField(max_length=2, null=True, blank=True)
    progreso = models.JSONField(default=dict, blank=True)
    inconsistencias = models.JSONField(default=list, blank=True)
    desglose_origen = models.JSONField(default=list, blank=True)

    bloqueada_por_docente = models.BooleanField(default=False)
    bloqueada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='snapshots_consejo_bloqueados',
    )
    motivo_bloqueo = models.CharField(max_length=255, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['materia__nombre']
        constraints = [
            models.UniqueConstraint(
                fields=('council_student', 'materia'),
                name='consejo_snapshot_estudiante_materia_unico',
            ),
        ]
        verbose_name = 'Snapshot de Calificación'
        verbose_name_plural = 'Snapshots de Calificaciones'

    def __str__(self):
        return f'{self.council_student.alumno} / {self.materia.nombre}: {self.nota_original}'


class AdjustmentProposal(models.Model):
    """Propuesta de ajuste sujeta a validación de reglas y aprobación."""

    ESTADOS = (
        ('borrador', 'Borrador'),
        ('propuesta', 'Propuesta'),
        ('aprobada', 'Aprobada'),
        ('rechazada', 'Rechazada'),
        ('retirada', 'Retirada'),
    )

    council_student = models.ForeignKey(
        CouncilStudent,
        on_delete=models.CASCADE,
        related_name='proposals',
    )
    snapshot = models.ForeignKey(
        GradeSnapshot,
        on_delete=models.PROTECT,
        related_name='proposals',
    )
    materia = models.ForeignKey(
        'academico.Materia',
        on_delete=models.PROTECT,
        related_name='propuestas_consejo',
    )
    nota_original = models.DecimalField(max_digits=5, decimal_places=2)
    nota_propuesta = models.DecimalField(max_digits=5, decimal_places=2)
    diferencia = models.DecimalField(max_digits=5, decimal_places=2)
    fundamento_academico = models.TextField(blank=True)
    origen_sugerencia = models.BooleanField(default=False)
    estado = models.CharField(max_length=15, choices=ESTADOS, default='propuesta')

    propuesto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='propuestas_consejo_creadas',
    )
    propuesto_en = models.DateTimeField(auto_now_add=True)
    idempotency_key = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['-propuesto_en', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=('council_student', 'idempotency_key'),
                condition=models.Q(idempotency_key__isnull=False),
                name='consejo_propuesta_idempotency_unica',
            ),
        ]
        verbose_name = 'Propuesta de Ajuste'
        verbose_name_plural = 'Propuestas de Ajuste'

    def save(self, *args, **kwargs):
        if self.nota_original is not None and self.nota_propuesta is not None:
            self.diferencia = Decimal(str(self.nota_propuesta)) - Decimal(str(self.nota_original))
        super().save(*args, **kwargs)


class AdjustmentApproval(models.Model):
    """Decisión explícita y auditable sobre una propuesta de ajuste."""

    DECISIONES = (
        ('aprobada', 'Aprobada'),
        ('rechazada', 'Rechazada'),
    )

    proposal = models.ForeignKey(
        AdjustmentProposal,
        on_delete=models.CASCADE,
        related_name='approvals',
    )
    decision = models.CharField(max_length=15, choices=DECISIONES)
    comentario = models.TextField(blank=True)
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='aprobaciones_consejo',
    )
    rol_decisor = models.CharField(max_length=30)
    decidido_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-decidido_en']
        verbose_name = 'Aprobación de Ajuste'
        verbose_name_plural = 'Aprobaciones de Ajuste'


class GradeAdjustment(models.Model):
    """Ajuste aprobado y vigente sobre un GradeSnapshot (nunca muta la nota original)."""

    council_student = models.ForeignKey(
        CouncilStudent,
        on_delete=models.CASCADE,
        related_name='adjustments',
    )
    snapshot = models.OneToOneField(
        GradeSnapshot,
        on_delete=models.PROTECT,
        related_name='adjustment',
    )
    proposal = models.ForeignKey(
        AdjustmentProposal,
        on_delete=models.PROTECT,
        related_name='grade_adjustments',
    )
    nota_original = models.DecimalField(max_digits=5, decimal_places=2)
    nota_ajustada = models.DecimalField(max_digits=5, decimal_places=2)
    diferencia = models.DecimalField(max_digits=5, decimal_places=2)
    fundamento_academico = models.TextField(blank=True)

    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='ajustes_consejo_aprobados',
    )
    aprobado_en = models.DateTimeField(auto_now_add=True)
    publicado = models.BooleanField(default=False)
    publicado_en = models.DateTimeField(null=True, blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ['snapshot__materia__nombre']
        verbose_name = 'Ajuste de Calificación'
        verbose_name_plural = 'Ajustes de Calificaciones'


class CouncilMinutes(models.Model):
    """Acta del Consejo de Evaluación con generación reintentable e idempotente."""

    ESTADOS_GENERACION = (
        ('pendiente', 'Pendiente'),
        ('generando', 'Generando'),
        ('generada', 'Generada'),
        ('error', 'Error'),
    )

    council = models.ForeignKey(
        EvaluationCouncil,
        on_delete=models.PROTECT,
        related_name='minutes',
    )
    version = models.PositiveIntegerField(default=1)
    codigo_acta = models.CharField(max_length=60, unique=True)
    estado_generacion = models.CharField(
        max_length=15, choices=ESTADOS_GENERACION, default='pendiente',
    )
    contenido_estructurado = models.JSONField(default=dict, blank=True)
    resumen_estadistico = models.JSONField(default=dict, blank=True)
    archivo_pdf = models.FileField(
        upload_to='consejo_evaluacion/actas/', null=True, blank=True,
    )
    error_generacion = models.TextField(blank=True)
    generado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='actas_consejo_generadas',
    )
    generado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['council_id', '-version']
        constraints = [
            models.UniqueConstraint(
                fields=('council', 'version'),
                name='consejo_acta_version_unica',
            ),
        ]
        verbose_name = 'Acta de Consejo'
        verbose_name_plural = 'Actas de Consejo'


class CouncilAuditLog(models.Model):
    """Bitácora inmutable y secuencia de eventos del consejo (soporta SSE/delta sync)."""

    council = models.ForeignKey(
        EvaluationCouncil,
        on_delete=models.CASCADE,
        related_name='audit_logs',
    )
    secuencia = models.PositiveBigIntegerField(db_index=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='auditorias_consejo',
    )
    accion = models.CharField(max_length=80)
    entidad = models.CharField(max_length=60)
    entidad_id = models.PositiveBigIntegerField(null=True, blank=True)
    datos_anteriores = models.JSONField(default=dict, blank=True)
    datos_nuevos = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['council_id', 'secuencia']
        constraints = [
            models.UniqueConstraint(
                fields=('council', 'secuencia'),
                name='consejo_audit_secuencia_unica',
            ),
        ]
        verbose_name = 'Auditoría de Consejo'
        verbose_name_plural = 'Auditorías de Consejo'


class CouncilIdempotencyRecord(models.Model):
    """Registro de idempotencia para mutaciones REST y sincronización offline."""

    sede = models.ForeignKey(
        'multisede.Sede',
        on_delete=models.CASCADE,
        related_name='idempotency_consejo',
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='idempotency_consejo',
    )
    idempotency_key = models.CharField(max_length=128)
    endpoint = models.CharField(max_length=120)
    request_hash = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField()
    response_body = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado_en']
        constraints = [
            models.UniqueConstraint(
                fields=('usuario', 'idempotency_key', 'endpoint'),
                name='consejo_idempotency_unica',
            ),
        ]
        verbose_name = 'Registro de Idempotencia'
        verbose_name_plural = 'Registros de Idempotencia'
