"""
Lógica de emisión de la constancia de Solvencia por representante.

Es distinta de `CuotaSolvencia` (un cargo/cuota anual más) y de
`Inscripcion.nro_solvencia` (dato manual de la institución de procedencia).
Esta es un número identificador único e intransferible por representante,
que certifica que al momento de completar inscripción + proyecto de
inversión no tenía deuda pendiente en ninguno de sus alumnos.
"""
from django.db import connection, transaction
from django.utils import timezone

from .mora import annotate_en_mora
from .models import CuotaInscripcion, CuotaProyectoInversion, SolvenciaRepresentante

# Clave del advisory lock (PostgreSQL) que serializa la numeración de solvencias.
_LOCK_NUMERO_SOLVENCIA = 7_315_001


def periodo_activo():
    from secretaria.services.configuracion_institucional import obtener_configuracion_sistema
    config = obtener_configuracion_sistema(permitir_fallback_global=True)
    return config.periodo_escolar_activo if config else None


def representante_es_elegible(representante, periodo):
    """
    True si, para el período dado, el representante:
      - tiene TODOS los cargos especiales bloqueantes de ese período pagados
        (tipo_concepto__bloquea_inscripcion=True; puede haber más de un
        TipoCargoEspecial además del histórico "Proyecto de Inversión", y
        cada uno puede tener varias cuotas si su periodicidad no es 'unico'),
      - tiene la inscripción pagada para todos sus alumnos activos que
        tengan cuota de inscripción generada en ese período,
      - y ninguno de sus alumnos activos está en mora.
    """
    if not periodo:
        return False

    cargos_bloqueantes = CuotaProyectoInversion.objects.filter(
        representante=representante, periodo_escolar=periodo,
        tipo_concepto__bloquea_inscripcion=True,
    )
    if not cargos_bloqueantes.exists():
        return False
    if cargos_bloqueantes.filter(pagado=False).exists():
        return False

    alumnos = representante.alumnos.filter(activo=True)
    if not alumnos.exists():
        return False

    inscripciones_impagas = CuotaInscripcion.objects.filter(
        alumno__in=alumnos, periodo_escolar=periodo, pagado=False
    ).exists()
    if inscripciones_impagas:
        return False

    algun_alumno_en_mora = annotate_en_mora(alumnos).filter(en_mora=True).exists()
    if algun_alumno_en_mora:
        return False

    return True


def _generar_numero(periodo):
    """
    Siguiente número SLV-AAAA-NNNN del año del período.

    Se calcula como (mayor correlativo existente + 1), NO como cantidad + 1:
    con huecos (una solvencia borrada o cargada a mano, numeración que no
    empezó en 0001) la cantidad coincide con un número que ya existe y el
    `create` revienta con IntegrityError en `numero` — eso tumbaba todo
    `registrar-pago`. En PostgreSQL se toma un advisory lock de transacción
    para que dos emisiones simultáneas no calculen el mismo número (el
    select_for_update anterior sobre un count() no bloqueaba nada).
    """
    anio = periodo.split('-')[0] if periodo and '-' in periodo else str(timezone.now().year)
    prefijo = f"SLV-{anio}-"
    with transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(%s)', [_LOCK_NUMERO_SOLVENCIA])
        mayor = 0
        for numero in (
            SolvenciaRepresentante.objects
            .filter(numero__startswith=prefijo)
            .values_list('numero', flat=True)
        ):
            sufijo = numero[len(prefijo):]
            if sufijo.isdigit():
                mayor = max(mayor, int(sufijo))
        return f"{prefijo}{mayor + 1:04d}"


def generar_o_verificar_solvencia(representante, periodo=None, pago=None):
    """
    Idempotente: si el representante ya tiene solvencia, la devuelve tal
    cual (nunca se reasigna ni regenera). Si no la tiene y cumple el
    criterio de elegibilidad, la crea y la devuelve. Si no es elegible,
    devuelve None.
    """
    existente = SolvenciaRepresentante.objects.filter(representante=representante).first()
    if existente:
        return existente

    periodo = periodo or periodo_activo()
    if not representante_es_elegible(representante, periodo):
        return None

    with transaction.atomic():
        # Re-chequear bajo lock para evitar doble emisión en pagos concurrentes
        existente = (
            SolvenciaRepresentante.objects
            .select_for_update()
            .filter(representante=representante)
            .first()
        )
        if existente:
            return existente

        return SolvenciaRepresentante.objects.create(
            representante=representante,
            numero=_generar_numero(periodo),
            periodo_escolar=periodo,
            origen='automatica',
            pago_generador=pago,
        )


def emitir_solvencia_manual(representante, usuario, periodo=None, observaciones=''):
    """
    Emisión manual, exclusiva del rol Director. No valida elegibilidad —
    es una excepción deliberada que el director asume bajo su criterio.
    Sigue siendo idempotente: si ya existe, la devuelve sin duplicar.
    """
    existente = SolvenciaRepresentante.objects.filter(representante=representante).first()
    if existente:
        return existente, False

    periodo = periodo or periodo_activo()
    with transaction.atomic():
        existente = (
            SolvenciaRepresentante.objects
            .select_for_update()
            .filter(representante=representante)
            .first()
        )
        if existente:
            return existente, False

        nueva = SolvenciaRepresentante.objects.create(
            representante=representante,
            numero=_generar_numero(periodo),
            periodo_escolar=periodo,
            origen='manual',
            emitida_por=usuario,
            observaciones=observaciones or '',
        )
        return nueva, True
