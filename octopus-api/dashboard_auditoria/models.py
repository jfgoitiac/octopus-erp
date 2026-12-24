from django.conf import settings
from django.db import models


class FeedbackDashboard(models.Model):
    TIPO_CHOICES = (
        ('confirmacion', 'Confirmación'),
        ('reporte', 'Reporte'),
        ('revision', 'Revisión'),
    )

    ESTADO_CHOICES = (
        ('pendiente', 'Pendiente'),
        ('revisado', 'Revisado'),
        ('resuelto', 'Resuelto'),
        ('descartado', 'Descartado'),
    )

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='feedbacks_dashboard',
    )
    sede = models.ForeignKey(
        'multisede.Sede',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='feedbacks_dashboard',
    )
    dashboard = models.CharField(max_length=64)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES)
    contexto = models.JSONField(default=dict, blank=True)
    estado = models.CharField(
        max_length=20,
        choices=ESTADO_CHOICES,
        default='pendiente',
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    revisado_en = models.DateTimeField(null=True, blank=True)
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='feedbacks_dashboard_revisados',
    )

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'Feedback de Dashboard'
        verbose_name_plural = 'Feedbacks de Dashboards'
        indexes = [
            models.Index(
                fields=['sede', 'dashboard', 'creado_en'],
                name='dash_fb_sede_dash_creado_idx',
            ),
            models.Index(
                fields=['estado', 'creado_en'],
                name='dash_fb_estado_creado_idx',
            ),
        ]

    def __str__(self):
        return f"[{self.dashboard}] {self.tipo} ({self.estado}) - {self.usuario}"
