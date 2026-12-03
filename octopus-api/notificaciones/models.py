from django.conf import settings
from django.db import models

from .crypto_fields import EncryptedTextField

PROVEEDORES_WA = [
    ('', 'No configurado'),
    ('twilio', 'Twilio'),
    ('meta', 'Meta Business API'),
]


class ConfiguracionNotificaciones(models.Model):
    """Singleton — siempre usar .objects.first() o get_or_create(pk=1)."""

    # ── Email SMTP ──────────────────────────────────────────────────────────────
    email_activo      = models.BooleanField(default=False, verbose_name='Email activo')
    email_host        = models.CharField(max_length=200, blank=True, default='smtp.gmail.com')
    email_port        = models.PositiveIntegerField(default=587)
    email_use_tls     = models.BooleanField(default=True)
    email_host_user   = models.CharField(max_length=200, blank=True, default='')
    email_host_password = EncryptedTextField(blank=True, default='')
    email_from        = models.CharField(max_length=200, blank=True, default='',
                                         help_text='Ej: Colegio <noreply@colegio.edu.ve>')
    director_email    = models.EmailField(blank=True, default='')

    # ── WhatsApp ────────────────────────────────────────────────────────────────
    whatsapp_activo    = models.BooleanField(default=False, verbose_name='WhatsApp activo')
    whatsapp_proveedor = models.CharField(max_length=10, choices=PROVEEDORES_WA, blank=True, default='')
    twilio_account_sid   = models.CharField(max_length=100, blank=True, default='')
    twilio_auth_token    = EncryptedTextField(blank=True, default='')
    twilio_whatsapp_from = models.CharField(max_length=30, blank=True, default='',
                                             help_text='Ej: +14155238886')
    meta_whatsapp_token    = EncryptedTextField(blank=True, default='')
    meta_whatsapp_phone_id = models.CharField(max_length=50, blank=True, default='')
    # Webhook de mensajes ENTRANTES (Meta): se configuran desde la app, no en el .env.
    meta_webhook_verify_token = models.CharField(
        max_length=100, blank=True, default='',
        help_text='Token que se pega en Meta al registrar el webhook (se genera solo).')
    meta_app_secret = EncryptedTextField(blank=True, default='')
    director_whatsapp = models.CharField(max_length=30, blank=True, default='',
                                          help_text='Número del director para alertas de mora día 15')

    # ── Cronograma de recordatorios de mora ────────────────────────────────────
    # Días desde el vencimiento de la mensualidad. El día 0 (factura generada)
    # es fijo; estos tres hitos son configurables sin necesidad de deploy.
    dias_recordatorio_1  = models.PositiveIntegerField(
        default=5, verbose_name='Días — primer recordatorio')
    dias_recordatorio_2  = models.PositiveIntegerField(
        default=10, verbose_name='Días — segundo aviso')
    dias_alerta_director = models.PositiveIntegerField(
        default=15, verbose_name='Días — alerta al director')

    class Meta:
        verbose_name = 'Configuración de Notificaciones'

    def __str__(self):
        return 'Configuración de Notificaciones'


class PerfilEmailRemitente(models.Model):
    """Credenciales SMTP por área — cada módulo envía con su propio remitente
    (ej. cobranza@clhma.com para pagos, controldeestudios@clhma.com para
    comprobantes de inscripción)."""

    AREAS = (
        ('cobranza', 'Cobranza'),
        ('control_estudios', 'Control de Estudios'),
    )

    area                 = models.CharField(max_length=20, choices=AREAS, unique=True)
    email_activo         = models.BooleanField(default=False, verbose_name='Email activo')
    email_host           = models.CharField(max_length=200, blank=True, default='smtp.hostinger.com')
    email_port           = models.PositiveIntegerField(default=465)
    email_use_tls        = models.BooleanField(default=True)
    email_host_user      = models.CharField(max_length=200, blank=True, default='')
    email_host_password  = models.CharField(max_length=500, blank=True, default='')
    email_from           = models.CharField(max_length=200, blank=True, default='',
                                            help_text='Ej: Cobranza <cobranza@colegio.edu.ve>')

    class Meta:
        verbose_name = 'Perfil de Email por Área'
        verbose_name_plural = 'Perfiles de Email por Área'

    def __str__(self):
        return f'Perfil email — {self.get_area_display()}'


def _tipos_push_default():
    return ['circular', 'nota', 'factura', 'mensaje']


class SuscripcionPush(models.Model):
    """Suscripción Web Push de un representante del portal. Un mismo
    representante puede tener varias (uno por dispositivo/navegador)."""

    usuario_portal = models.ForeignKey(
        'portal.RepresentanteUser', on_delete=models.CASCADE, related_name='suscripciones_push',
    )
    endpoint      = models.URLField(max_length=500, unique=True)
    p256dh        = models.TextField()
    auth          = models.TextField()
    activa        = models.BooleanField(default=True)
    tipos_activos = models.JSONField(default=_tipos_push_default)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Suscripción Push'
        verbose_name_plural = 'Suscripciones Push'

    def __str__(self):
        return f'Push {self.usuario_portal} ({"activa" if self.activa else "inactiva"})'


def _tipos_push_usuario_default():
    return ['mensaje', 'comprobante']


class SuscripcionPushUsuario(models.Model):
    """Suscripción Web Push de un usuario del panel (administrativo o docente).
    Equivalente a SuscripcionPush, que es exclusiva de representantes. Un
    usuario puede tener varias (una por dispositivo/navegador)."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='suscripciones_push',
    )
    endpoint      = models.URLField(max_length=500, unique=True)
    p256dh        = models.TextField()
    auth          = models.TextField()
    activa        = models.BooleanField(default=True)
    tipos_activos = models.JSONField(default=_tipos_push_usuario_default)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Suscripción Push (usuario del panel)'
        verbose_name_plural = 'Suscripciones Push (usuarios del panel)'

    def __str__(self):
        return f'Push {self.usuario} ({"activa" if self.activa else "inactiva"})'


class NotificacionLog(models.Model):
    CANALES = (('email', 'Email'), ('whatsapp', 'WhatsApp'), ('push', 'Push'))
    ESTADOS = (('enviado', 'Enviado'), ('fallido', 'Fallido'), ('pendiente', 'Pendiente'))
    MODOS = (('', ''), ('manual', 'Enlace manual (wa.me)'), ('automatico', 'API automática'))
    TIPOS = (
        ('mora_dia_0',   'Aviso factura (Dia 0)'),
        ('mora_dia_5',   'Recordatorio (Dia 5)'),
        ('mora_dia_10',  'Segundo aviso (Dia 10)'),
        ('mora_dia_15',  'Alerta director (Dia 15)'),
        ('comprobante',  'Comprobante subido'),
        ('comprobante_inscripcion', 'Comprobante de inscripción'),
        ('bienvenida',   'Bienvenida portal'),
        ('reset_password', 'Recuperación de contraseña'),
        ('pago_exitoso', 'Pago confirmado'),
        ('comprobante_aprobado', 'Comprobante del portal aprobado'),
        ('comprobante_rechazado', 'Comprobante del portal rechazado'),
        ('prueba',       'Mensaje de prueba'),
        ('cobro_whatsapp', 'Cobro por WhatsApp'),
        ('cobro_cxc_whatsapp', 'Cobro CxC por WhatsApp'),
        ('otro',         'Otro'),
    )

    canal                = models.CharField(max_length=10, choices=CANALES)
    tipo                 = models.CharField(max_length=30, choices=TIPOS, default='otro')
    destinatario         = models.CharField(max_length=200)
    asunto               = models.CharField(max_length=255, blank=True)
    mensaje              = models.TextField(blank=True)
    estado               = models.CharField(max_length=10, choices=ESTADOS, default='pendiente')
    error_detalle        = models.TextField(blank=True)
    fecha_envio          = models.DateTimeField(auto_now_add=True)
    representante_cedula = models.CharField(max_length=20, blank=True)
    alumno_nombre        = models.CharField(max_length=200, blank=True)
    proveedor            = models.CharField(max_length=20, blank=True)
    # Solo aplica a canal='whatsapp': si el envío fue un enlace wa.me abierto
    # manualmente por la secretaria (Modo A) o una llamada de API con
    # plantilla aprobada (Modo B). Vacío para el resto de canales/tipos.
    modo                 = models.CharField(max_length=10, choices=MODOS, blank=True, default='')
    # Solo mensajes ENTRANTES de WhatsApp: foto, audio o documento que mandó el
    # representante. Se sirve por una vista autenticada, nunca por URL pública.
    adjunto              = models.FileField(upload_to='whatsapp_entrante/%Y/%m/', blank=True)
    adjunto_tipo         = models.CharField(max_length=100, blank=True, default='')

    class Meta:
        ordering = ['-fecha_envio']
        verbose_name = 'Log de Notificacion'
        verbose_name_plural = 'Logs de Notificaciones'

    def __str__(self):
        return f'[{self.canal}] {self.tipo} - {self.destinatario} ({self.estado})'


class PlantillaWhatsApp(models.Model):
    """Plantilla de mensaje de cobranza por WhatsApp, en texto plano con
    tokens `{{grupo.campo}}` (ver notificaciones/cobro_whatsapp.py para el
    renderizado). Los campos de Modo B (`nombre_plantilla_meta` etc.) solo
    se usan si se activa el envío automático vía API con plantilla aprobada
    por Meta; el envío manual (Modo A, enlace wa.me) no los necesita."""

    TIPOS = (
        ('recordatorio',  'Recordatorio amable'),
        ('segundo_aviso', 'Segundo aviso'),
        ('aviso_final',   'Aviso final'),
        ('personalizada', 'Personalizada'),
    )
    AMBITOS = (
        ('cobranza_escolar', 'Cobranza escolar'),
        ('cantina_libreria', 'Cantina y librería'),
    )
    AREAS_CXC = (
        ('todas', 'Cantina y librería'),
        ('cantina', 'Solo cantina'),
        ('libreria', 'Solo librería'),
    )

    nombre         = models.CharField(max_length=100)
    tipo           = models.CharField(max_length=20, choices=TIPOS, default='personalizada')
    cuerpo         = models.TextField(
        help_text='Texto plano con tokens {{grupo.campo}}. Máximo recomendado ~1000 caracteres.')
    predeterminada = models.BooleanField(default=False)
    activa         = models.BooleanField(default=True)
    ambito         = models.CharField(max_length=24, choices=AMBITOS, default='cobranza_escolar', db_index=True)
    area_cxc       = models.CharField(max_length=10, choices=AREAS_CXC, default='todas')

    # ── Modo B (opcional) ──────────────────────────────────────────────────
    nombre_plantilla_meta = models.CharField(max_length=100, blank=True, default='')
    idioma_meta           = models.CharField(max_length=10, blank=True, default='es')
    orden_parametros_meta = models.JSONField(default=list, blank=True)

    creada_en      = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-predeterminada', 'nombre']
        verbose_name = 'Plantilla de WhatsApp'
        verbose_name_plural = 'Plantillas de WhatsApp'

    def __str__(self):
        return f'{self.nombre}{" (predeterminada)" if self.predeterminada else ""}'

    def save(self, *args, **kwargs):
        if self.predeterminada:
            PlantillaWhatsApp.objects.filter(
                ambito=self.ambito, area_cxc=self.area_cxc,
            ).exclude(pk=self.pk).update(predeterminada=False)
        super().save(*args, **kwargs)


class PlantillaAviso(models.Model):
    """Texto personalizable de los avisos al representante (bandeja del
    portal, push y email). Las claves las siembra una migración y no se crean
    ni se borran desde la UI. Tokens `{{grupo.campo}}`: ver
    notificaciones/plantillas_aviso.py. Si la plantilla falta o está
    inactiva se usa el texto por defecto del código."""

    clave          = models.CharField(max_length=50, unique=True)
    nombre         = models.CharField(max_length=100)
    asunto         = models.CharField(max_length=255)
    cuerpo         = models.TextField()
    activa         = models.BooleanField(default=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['clave']
        verbose_name = 'Plantilla de aviso al representante'
        verbose_name_plural = 'Plantillas de aviso al representante'

    def __str__(self):
        return self.nombre
