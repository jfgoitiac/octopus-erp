import datetime
import random
import logging
from django.core.mail import EmailMessage
from django.conf import settings
from secretaria.models import Alumno
from usuarios.models import LogAuditoria
from .configuracion_institucional import (
    construir_datos_colegio,
    obtener_configuracion_sistema,
    resolver_configuracion_institucional,
)

# Configuración del logger para rastrear fallos en envíos
logger = logging.getLogger(__name__)


class NotificadorService:
    @staticmethod
    def enviar_correo(destinatario, asunto, cuerpo, attachment=None):
        """
        Servicio base para el envío de correos electrónicos.
        Soporta parámetros clave y archivos adjuntos opcionales.
        """
        try:
            email = EmailMessage(
                subject=asunto,
                body=cuerpo,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[destinatario],
            )

            # Si se proporciona un adjunto, se espera una tupla: (nombre, contenido, mimetype)
            if attachment:
                email.attach(*attachment)

            # El método send() utiliza automáticamente EMAIL_HOST, EMAIL_PORT, etc. de settings.py
            email.send(fail_silently=False)
            return True

        except Exception as e:
            # Registramos el error en el logger sin detener la ejecución del hilo principal
            logger.error(f"Error crítico al enviar correo a {destinatario}: {str(e)}")
            return False

    @staticmethod
    def enviar_recibo_pago(pago):
        """
        Lógica específica para notificar un registro de pago.
        """
        asunto = f"Recibo de Pago Confirmado #{pago.id} - Colegio Octopus"
        cuerpo = (
            f"Hola {pago.alumno.representante.nombre},\n\n"
            f"Hemos registrado exitosamente el pago por concepto de: {pago.get_concepto_display()}.\n"
            f"Monto: {pago.monto_usd} USD / {pago.monto_ves} VES.\n"
            f"Referencia: {pago.referencia or 'Efectivo'}\n\n"
            "Gracias por su compromiso con la institución."
        )
        destinatario = pago.alumno.representante.correo

        return NotificadorService.enviar_correo(destinatario, asunto, cuerpo)


def generate_temporary_cedula_escolar(request_user):
    """
    Genera un ID numérico temporal/virtual único para estudiantes sin cédula.
    Formato: 99 + YYYYMMDD + HHMMSS + RRRR (random 4 dígitos)
    Ejemplo: 99202310261530451234
    """
    while True:
        now = datetime.datetime.now()
        timestamp_part = now.strftime("%Y%m%d%H%M%S")
        random_part = str(random.randint(0, 9999)).zfill(4)

        generated_id = f"99{timestamp_part}{random_part}"

        # Verifica unicidad contra TODOS los alumnos (incluye retirados), ya que
        # la constraint unique de la BD no distingue por el campo `activo`.
        if not Alumno.todos.filter(cedula_escolar=generated_id).exists():
            return generated_id


def dia_limite_pago_global():
    """
    Día límite de pago definido en ConfiguracionSistema (fallback 5).
    Fuente de verdad para alumnos nuevos; al cambiarlo en Configuración se
    propaga a los alumnos existentes (ConfiguracionSistemaView).
    """
    config = obtener_configuracion_sistema(permitir_fallback_global=True)
    return config.dia_limite_pago if config and config.dia_limite_pago else 5


__all__ = [
    'NotificadorService',
    'generate_temporary_cedula_escolar',
    'dia_limite_pago_global',
    'obtener_configuracion_sistema',
    'resolver_configuracion_institucional',
    'construir_datos_colegio',
]
