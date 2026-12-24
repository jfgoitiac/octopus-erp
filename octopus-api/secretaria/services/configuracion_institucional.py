"""
Servicio centralizado para resolver la configuración institucional de un colegio
o sede sin exponer datos cruzados entre sedes.

Compatibilidad con el modelo actual:
- `multisede.Sede` tiene `configuracion = OneToOneField(ConfiguracionSistema, null=True)`.
- `secretaria.ConfiguracionSistema` aún no tiene FK propia a sede ni endpoint
  multi-sede dedicado (limitación registrada en NOTAS_TECNICAS.md).
- Cuando existe contexto de sede:
  1. Si la sede tiene `configuracion` asociada, se usa exclusivamente esa.
  2. Si la sede no tiene `configuracion`, solo se usa una `ConfiguracionSistema`
     sin sede asociada cuando el entorno es single-sede (<= 1 sede activa y
     exactamente 1 configuración sin sede). En entornos multi-sede se evita
     caer en `ConfiguracionSistema.objects.first()` para impedir fugas entre
     instituciones/sedes, utilizando únicamente los datos propios de la sede.
- Nunca retorna imágenes en base64; los activos gráficos (`logo_colegio`,
  `encabezado_personalizado`, `pie_pagina_personalizado`) se consumen desde el
  endpoint de configuración institucional.
"""

from multisede.models import Sede
from secretaria.models import ConfiguracionSistema


def _valor_limpio(valor) -> str:
    if valor is None:
        return ''
    return str(valor).strip()


def _resolver_sede(*, sede=None, alumno=None, periodo=None):
    if sede is not None:
        return sede
    if alumno is not None and getattr(alumno, 'sede_id', None):
        return alumno.sede
    if periodo is not None and getattr(periodo, 'sede_id', None):
        return periodo.sede
    return None


def resolver_configuracion_institucional(*, sede=None, alumno=None, periodo=None):
    """
    Resuelve `(config, sede_efectiva)` según el contexto institucional disponible.
    Evita `ConfiguracionSistema.objects.first()` en escenarios multi-sede o ambiguos.
    """
    sede_efectiva = _resolver_sede(sede=sede, alumno=alumno, periodo=periodo)

    if sede_efectiva is not None:
        if getattr(sede_efectiva, 'configuracion_id', None):
            return sede_efectiva.configuracion, sede_efectiva

        # Fallback seguro solo en entornos single-sede con una única configuración sin vincular.
        sedes_activas = Sede.objects.filter(activa=True).count()
        if sedes_activas <= 1:
            configs_sin_sede = list(
                ConfiguracionSistema.objects.filter(sede__isnull=True).order_by('id')[:2]
            )
            if len(configs_sin_sede) == 1:
                return configs_sin_sede[0], sede_efectiva
        return None, sede_efectiva

    # Sin contexto de sede: solo resolver si hay una única configuración y entorno single-sede.
    if Sede.objects.filter(activa=True).count() <= 1:
        configs = list(ConfiguracionSistema.objects.order_by('id')[:2])
        if len(configs) == 1:
            return configs[0], None

    return None, None


def obtener_configuracion_sistema(*, sede=None, alumno=None, periodo=None, permitir_fallback_global=False):
    """
    Devuelve la instancia `ConfiguracionSistema` aplicable al contexto dado.

    - Por defecto (`permitir_fallback_global=False`) nunca mezcla configuraciones
      entre sedes (modo seguro para datos institucionales y documentos).
    - Con `permitir_fallback_global=True` (para parámetros operativos globales
      como período activo o día límite de pago), si no hay configuración vinculada
      a la sede intenta usar una configuración global sin sede asociada y, solo si
      no se pasó contexto de sede, el primer registro existente.
    """
    config, sede_efectiva = resolver_configuracion_institucional(
        sede=sede,
        alumno=alumno,
        periodo=periodo,
    )
    if config is not None or not permitir_fallback_global:
        return config

    global_sin_sede = ConfiguracionSistema.objects.filter(sede__isnull=True).order_by('id').first()
    if global_sin_sede is not None:
        return global_sin_sede

    if sede_efectiva is None:
        return ConfiguracionSistema.objects.order_by('id').first()
    return None


def construir_datos_colegio(*, sede=None, alumno=None, periodo=None, periodo_escolar=''):
    """
    Construye el diccionario normalizado de datos institucionales del colegio
    para boletines y documentos académicos (sin imágenes base64).

    Incluye `direccion_colegio` (contrato normalizado) y conserva `direccion`
    por compatibilidad temporal con consumidores existentes.
    """
    config, sede_efectiva = resolver_configuracion_institucional(
        sede=sede,
        alumno=alumno,
        periodo=periodo,
    )

    nombre = _valor_limpio(getattr(config, 'nombre_colegio', '')) or _valor_limpio(
        getattr(sede_efectiva, 'nombre', '')
    )
    rif = _valor_limpio(getattr(config, 'rif', '')) or _valor_limpio(
        getattr(sede_efectiva, 'rif', '')
    )
    direccion = _valor_limpio(getattr(config, 'direccion_colegio', '')) or _valor_limpio(
        getattr(sede_efectiva, 'direccion', '')
    )
    telefono = _valor_limpio(getattr(config, 'telefono_colegio', '')) or _valor_limpio(
        getattr(sede_efectiva, 'telefono', '')
    )
    correo = _valor_limpio(getattr(config, 'correo_colegio', '')) or _valor_limpio(
        getattr(sede_efectiva, 'correo', '')
    )
    municipio = _valor_limpio(getattr(config, 'municipio', '')) or _valor_limpio(
        getattr(sede_efectiva, 'municipio', '')
    )
    estado = _valor_limpio(getattr(config, 'estado_colegio', '')) or _valor_limpio(
        getattr(sede_efectiva, 'estado', '')
    )
    afiliacion_nombre = _valor_limpio(getattr(config, 'afiliacion_nombre', ''))
    periodo_resuelto = (
        _valor_limpio(periodo_escolar)
        or _valor_limpio(getattr(periodo, 'nombre', ''))
        or _valor_limpio(getattr(config, 'periodo_escolar_activo', ''))
    )

    return {
        'nombre_colegio': nombre,
        'rif': rif,
        'direccion': direccion,
        'direccion_colegio': direccion,
        'telefono': telefono,
        'telefono_colegio': telefono,
        'correo': correo,
        'correo_colegio': correo,
        'municipio': municipio,
        'estado': estado,
        'estado_colegio': estado,
        'afiliacion_nombre': afiliacion_nombre,
        'periodo_escolar': periodo_resuelto,
        'sede_id': sede_efectiva.id if sede_efectiva is not None else None,
        'sede_nombre': _valor_limpio(getattr(sede_efectiva, 'nombre', '')),
    }
