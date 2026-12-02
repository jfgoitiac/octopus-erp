import logging
from celery import shared_task
from django.db import transaction
from django.core.cache import cache
from django.utils import timezone
from decimal import Decimal, InvalidOperation
from .utils import _obtener_tasa_por_scraping_bcv, _obtener_tasa_por_pydolar, _obtener_tasa_de_emergencia_db, sincronizar_tasa_bcv
from secretaria.models import Alumno
from django.contrib.auth import get_user_model
from .models import Mensualidad, TasaCambio, ParametroGlobal
from usuarios.models import LogAuditoria
from datetime import date, datetime

logger = logging.getLogger(__name__)

@shared_task
def sincronizar_tasa_con_blindaje():
    try:
        tasa_extraida = None

        # Fuente 1: scraping directo BCV
        try:
            tasa_extraida = _obtener_tasa_por_scraping_bcv()
        except Exception as e_scrap:
            logger.warning(f"Scraping BCV falló: {e_scrap}. Intentando pyDolar...")

        # Fuente 2: pyDolarVenezuela
        if not tasa_extraida or tasa_extraida <= 0:
            try:
                tasa_extraida = _obtener_tasa_por_pydolar()
            except Exception as e_py:
                logger.warning(f"pyDolar falló: {e_py}. Usando último valor en BD...")

        # Fuente 3: último valor conocido en BD (solo lectura, no crea nuevo registro)
        db_fallback = False
        if not tasa_extraida or tasa_extraida <= 0:
            try:
                tasa_extraida = _obtener_tasa_de_emergencia_db()
                db_fallback = True
            except Exception as e_db:
                logger.error(f"Fallback de BD también falló: {e_db}")

        if not tasa_extraida or tasa_extraida <= 0:
            logger.error("Todas las fuentes retornaron valor inválido o cero.")
            return None

        # CORRECCIÓN: order_by('-id') para garantizar el registro más reciente
        ultima_tasa_reg = TasaCambio.objects.order_by('-id').first()

        if ultima_tasa_reg:
            # CORRECCIÓN: el early return solo aplica a TasaCambio,
            # pero igual verifica que ParametroGlobal esté actualizado
            if ultima_tasa_reg.valor_bs == tasa_extraida:
                # Asegura consistencia: aunque no haya cambio en TasaCambio,
                # ParametroGlobal puede estar en 0 por corrupción de datos
                param = ParametroGlobal.objects.filter(clave="TASA_BCV_ACTUAL").first()
                try:
                    param_valor = Decimal(param.valor) if param and param.valor else Decimal('0')
                except (InvalidOperation, TypeError):
                    param_valor = Decimal('0')
                    logger.warning("Valor de TASA_BCV_ACTUAL no era numérico. Reiniciando a 0.")

                if param_valor != tasa_extraida:
                    logger.warning(
                        f"Inconsistencia detectada: TasaCambio tiene {tasa_extraida} "
                        f"pero ParametroGlobal tenía {param_valor}. Corrigiendo..."
                    )
                    ParametroGlobal.objects.update_or_create(
                        clave="TASA_BCV_ACTUAL",
                        defaults={
                            "valor": str(tasa_extraida),
                            "descripcion": f"Corregido por inconsistencia el {datetime.now()}"
                        }
                    )
                    cache.delete('TASA_BCV_ACTUAL_CACHE')

                return tasa_extraida  # Sin escritura innecesaria en TasaCambio

            valor_anterior = ultima_tasa_reg.valor_bs
            max_permitido = valor_anterior * Decimal('3.0')
            min_permitido = valor_anterior * Decimal('0.5')

            if not (min_permitido <= tasa_extraida <= max_permitido):
                logger.critical(
                    f"BLOQUEO DE SEGURIDAD: Tasa {tasa_extraida} VES anómala "
                    f"(Última válida: {valor_anterior}). Operación cancelada."
                )
                return None

        with transaction.atomic():
            # No crear nuevo registro si el valor vino de BD (sería un duplicado falso)
            if not db_fallback:
                TasaCambio.objects.create(valor_bs=tasa_extraida, fuente='BCV_AUTOMATICO')

            ParametroGlobal.objects.update_or_create(
                clave="TASA_BCV_ACTUAL",
                defaults={
                    "valor": str(tasa_extraida),
                    "descripcion": f"Actualizado automáticamente por Celery el {datetime.now()}"
                }
            )

            cache.delete('TASA_BCV_ACTUAL_CACHE')

            User = get_user_model()
            system_user = User.objects.filter(is_superuser=True).first()
            tasa_anterior_log = ultima_tasa_reg.valor_bs if ultima_tasa_reg else Decimal('0')

            if system_user:
                LogAuditoria.objects.create(
                    usuario=system_user,
                    accion="SINCRONIZACION_AUTOMATICA_TASAS",
                    modulo="COBRANZA",
                    detalles=(
                        f"¡Cambio detectado en BCV! "
                        f"Actualizado de {tasa_anterior_log} a {tasa_extraida} VES."
                    )
                )

        logger.warning(
            f"¡Cambio de tasa detectado en BCV! "
            f"Actualizado de {tasa_anterior_log} a {tasa_extraida}"
        )
        return tasa_extraida

    except Exception as e:
        logger.error(f"Fallo crítico en sincronizar_tasa_con_blindaje: {str(e)}")
        return None

@shared_task(bind=True, max_retries=3)
def actualizar_tasa_bcv_automatica(self):
    """Tarea periódica: delega toda la lógica en sincronizar_tasa_con_blindaje."""
    logger.info("Iniciando tarea programada de actualización de tasa BCV...")
    try:
        resultado = sincronizar_tasa_con_blindaje()
        if resultado:
            logger.info(f"Tarea periódica BCV completada: {resultado}")
        else:
            logger.error("Tarea periódica BCV: todas las fuentes fallaron.")
    except Exception as e:
        logger.error(f"Fallo crítico en tarea periódica BCV: {e}")
        return None

@shared_task
def generar_mensualidades_mes_actual():
    """
    Se ejecuta el día 1 de cada mes (Celery Beat) y crea la mensualidad del mes
    en curso para todos los alumnos activos no becados que aún no la tengan.

    Con esto la mora aparece sola al vencer el dia_limite_pago de cada alumno,
    sin que cobranza tenga que generar mensualidades a mano. Los meses fuera
    del año escolar activo (ConfiguracionSistema.fecha_inicio_ano_escolar..
    fecha_fin_ano_escolar, ej. vacaciones) se omiten. Idempotente: si la
    mensualidad ya existe no crea duplicados (unique alumno+mes+anio).
    """
    from .services import generar_mensualidades, mes_en_periodo_lectivo

    hoy = timezone.localdate()
    print(f"[{datetime.now()}] Iniciando generación de mensualidades {hoy.month}/{hoy.year}...")

    if not mes_en_periodo_lectivo(hoy.month, hoy.year):
        print(f"[{datetime.now()}] Mes {hoy.month}/{hoy.year} fuera del período escolar activo. No se genera nada.")
        return 0

    alumnos = Alumno.objects.filter(activo=True).exclude(estatus_financiero='becado')
    creadas = generar_mensualidades(alumnos, [(hoy.month, hoy.year)])

    if creadas:
        User = get_user_model()
        system_user = User.objects.filter(is_superuser=True).first()
        if system_user:
            LogAuditoria.objects.create(
                usuario=system_user,
                accion="GENERACION_MENSUALIDADES_AUTOMATICA",
                modulo="COBRANZA",
                detalles=(
                    f"Se generaron {creadas} mensualidades de "
                    f"{hoy.month}/{hoy.year} para alumnos activos."
                )
            )

    print(f"[{datetime.now()}] Generación finalizada: {creadas} mensualidades nuevas.")
    return creadas


@shared_task
def verificar_solvencia_estudiantil_automatica():
    """
    Se ejecuta diariamente para sincronizar Alumno.estatus_financiero con el
    criterio canónico de mora (cobranza/mora.py), el MISMO que usa la lista de
    morosos y las vistas de alumnos.

    A diferencia de la versión anterior, considera tanto la deuda del mes actual
    (pasado el día límite) como la deuda de meses anteriores, evitando que un
    alumno con meses atrasados quede marcado 'solvente'. Los becados no se tocan.
    """
    print(f"[{datetime.now()}] Iniciando verificación de solvencia estudiantil...")
    hoy = timezone.localdate()
    User = get_user_model()

    from .mora import annotate_en_mora

    # CORRECCIÓN: Manejo de system_user para evitar fallos en bulk_create si no hay usuarios
    system_user = User.objects.filter(is_superuser=True).first()

    with transaction.atomic():
        # El criterio de mora se resuelve en la BD (sin N+1): annotate_en_mora
        # anota `en_mora` consultando mensualidades vencidas de forma masiva.
        # Los becados conservan su etiqueta y quedan fuera de la sincronización.
        alumnos = annotate_en_mora(
            Alumno.objects.exclude(estatus_financiero='becado'),
            hoy,
        )

        # Acumular logs para insertar en bulk al final
        # evita 1 INSERT por alumno que cambia de estatus
        logs_pendientes = []

        # Acumular alumnos para actualización masiva (Evita DB Locks por múltiples saves)
        alumnos_a_actualizar = []

        for alumno in alumnos:
            nuevo_estatus = 'mora' if alumno.en_mora else 'solvente'
            if alumno.estatus_financiero == nuevo_estatus:
                continue

            alumno.estatus_financiero = nuevo_estatus
            alumnos_a_actualizar.append(alumno)

            if nuevo_estatus == 'mora':
                logs_pendientes.append(LogAuditoria(
                    usuario=system_user,
                    accion="CAMBIO_ESTATUS_MORA",
                    modulo="COBRANZA",
                    detalles=(
                        f"Alumno {alumno.nombre} {alumno.apellido} "
                        f"(CI: {alumno.cedula_escolar}) en MORA "
                        f"al {hoy.day}/{hoy.month}/{hoy.year}."
                    )
                ))
                print(f"[{datetime.now()}] Alumno {alumno.cedula_escolar} -> MORA")
            else:
                logs_pendientes.append(LogAuditoria(
                    usuario=system_user,
                    accion="CAMBIO_ESTATUS_SOLVENTE",
                    modulo="COBRANZA",
                    detalles=(
                        f"Alumno {alumno.nombre} {alumno.apellido} "
                        f"marcado SOLVENTE."
                    )
                ))
                print(f"[{datetime.now()}] Alumno {alumno.cedula_escolar} -> SOLVENTE")

        # MEJORA: actualización masiva de alumnos
        if alumnos_a_actualizar:
            try:
                Alumno.objects.bulk_update(alumnos_a_actualizar, ['estatus_financiero'])
                print(f"[{datetime.now()}] Se actualizaron {len(alumnos_a_actualizar)} alumnos en lote.")
            except Exception as e:
                print(f"[{datetime.now()}] Error en bulk_update de alumnos: {e}")

        # MEJORA: insertar todos los logs en una sola query
        if logs_pendientes:
            try:
                LogAuditoria.objects.bulk_create(logs_pendientes)
            except Exception as e:
                # No permitimos que el fallo del log revierta la transacción de actualización de estatus
                print(f"[{datetime.now()}] Error al guardar logs de auditoría de solvencia: {e}")

    print(f"[{datetime.now()}] Verificación finalizada.")


@shared_task(name='cobranza.tasks.evaluar_ciclos_cobranza_inteligente')
def evaluar_ciclos_cobranza_inteligente():
    """Evaluación diaria de ciclos de Cobranza Inteligente (solo sedes encendidas)."""
    from .ciclos import evaluar_ciclos
    from .dashboard import q_sedes
    from .gestion import actualizar_proximas_acciones
    from .models import CicloCobranza
    resultado = evaluar_ciclos()
    if resultado:
        actualizar_proximas_acciones(
            CicloCobranza.objects.filter(q_sedes(set(resultado), 'mensualidad__alumno__')))
    logger.info(f'[Beat] evaluar_ciclos_cobranza_inteligente: {resultado}')
    return {str(k): v for k, v in resultado.items()}


@shared_task(name='cobranza.tasks.evaluar_reglas_cobranza_inteligente')
def evaluar_reglas_cobranza_inteligente():
    """
    Evaluación diaria de reglas de Cobranza Inteligente (después de evaluar los
    ciclos): crea los envíos del día y deja que procesar_envios los despache
    dentro del horario permitido.
    """
    from .inteligente import sedes_con_inteligente_activa
    from .motor import evaluar_reglas_sede
    resultado = {str(s): evaluar_reglas_sede(s) for s in sedes_con_inteligente_activa()}
    logger.info(f'[Beat] evaluar_reglas_cobranza_inteligente: {resultado}')
    return resultado


@shared_task(name='cobranza.tasks.procesar_envios_cobranza_inteligente')
def procesar_envios_cobranza_inteligente():
    """Despacha los envíos pendientes o en reintento (cada hora, en horario permitido)."""
    from .motor import procesar_envios
    resultado = procesar_envios()
    logger.info(f'[Beat] procesar_envios_cobranza_inteligente: {resultado}')
    return resultado


@shared_task(name='cobranza.tasks.revisar_convenios_cobranza_inteligente')
def revisar_convenios_cobranza_inteligente():
    """Diaria: actualiza incumplimientos y devenga penalidades pendientes."""
    from .gestion import revisar_convenios
    from .recargos_convenio import generar_recargos_convenios_incumplidos
    incumplidos = revisar_convenios()
    recargos = generar_recargos_convenios_incumplidos()
    logger.info(
        '[Beat] revisar_convenios_cobranza_inteligente: %s incumplidos, %s recargos.',
        incumplidos, recargos,
    )
    return {'incumplidos': incumplidos, 'recargos_generados': recargos}
