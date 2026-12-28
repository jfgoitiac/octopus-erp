from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions, generics
from rest_framework.parsers import MultiPartParser
from rest_framework import viewsets
from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
import logging
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from django.conf import settings
from .tasks import sincronizar_tasa_con_blindaje
from django.db.models import Max, Min, Q, Sum
from .models import BancoInstitucional, ClasificacionPagoManual, CuotaInscripcion, CuotaProyectoInversion, CuotaSolvencia, ConciliacionBancaria, LoteRevisionCaja, Mensualidad, MetaBanco, ParametroGlobal, Pago, ReglaRecargoPago, SolvenciaRepresentante, TasaCambio, TipoCargoEspecial, TransferenciaInterna
from .serializers import AnularPagoSerializer, BancoInstitucionalSerializer, ClasificacionPagoManualSerializer, ComprobanteSerializer, CorreccionPagoSerializer, DashboardStatsSerializer, LoteRevisionCajaSerializer, MESES_ES, MetaBancoSerializer, PagoCreateSerializer, PagoRetroactivoSerializer, PagoSerializer, ReglaRecargoPagoSerializer, SolvenciaRepresentanteSerializer, TipoCargoEspecialSerializer, calcular_desglose_automatico
from .services import propagar_monto_global, reporte_costo_becas
from .solvencia import emitir_solvencia_manual, generar_o_verificar_solvencia
from . import correcciones
from .conciliacion import extraer_tabla_pdf, PdfSinTablaError
from urllib.parse import quote
from .recibo_cobranza import (
    DIAS_VIGENCIA_ENLACE, firmar_enlace_recibo, generar_pdf_recibo, leer_enlace_recibo,
    nombre_archivo_recibo, numero_recibo,
)
from authentication.views import IsSystemAdminOrDirector, EsPersonalCobranza, IsDirector
from usuarios.models import LogAuditoria
from config.pagination import StandardResultsPagination
from .permissions import filtrar_por_sede, resolver_sede_filtro, sedes_permitidas_ids
from common.busqueda import filtrar_busqueda

logger = logging.getLogger(__name__)

META_BANCO_HABILITADA = 'META_BANCO_HABILITADA'


def _meta_banco_habilitada():
    parametro = ParametroGlobal.objects.filter(clave=META_BANCO_HABILITADA).first()
    return bool(parametro and parametro.valor.strip().lower() in ('1', 'true', 'si', 'sí'))


def _progreso_meta_banco(banco_id, metodo_pago, fecha=None, conceptos=None):
    """Calcula una meta desde ``Pago.monto_usd``: un snapshot por pago.

    Se consulta ``Pago`` directamente, nunca cuotas ni relaciones de
    distribución, para que un pago con varios conceptos o mensualidades aporte
    exactamente una vez.
    """
    if not _meta_banco_habilitada():
        return {'habilitada': False}
    fecha = fecha or timezone.localdate()
    meta = MetaBanco.objects.filter(
        banco_id=banco_id, metodo_pago=metodo_pago, activa=True,
        fecha_inicio__lte=fecha, fecha_fin__gte=fecha,
    ).select_related('banco').first()
    if not meta:
        return {'habilitada': True, 'meta': None}

    pagos = Pago.objects.filter(
        banco_receptor_id=banco_id,
        metodo_pago=metodo_pago,
        fecha_pago__date__gte=meta.fecha_inicio,
        fecha_pago__date__lte=meta.fecha_fin,
    ).exclude(Q(estatus='anulado') | Q(anulado_en__isnull=False))
    if conceptos:
        pagos = pagos.filter(concepto__in=conceptos)
    acumulado = pagos.aggregate(total=Sum('monto_usd'))['total'] or Decimal('0.00')
    acumulado = acumulado.quantize(Decimal('0.01'))
    restante = max(meta.objetivo_usd - acumulado, Decimal('0.00')).quantize(Decimal('0.01'))
    porcentaje = ((acumulado / meta.objetivo_usd) * Decimal('100')).quantize(Decimal('0.01'))
    return {
        'habilitada': True,
        'meta': MetaBancoSerializer(meta).data,
        'acumulado_usd': str(acumulado),
        'objetivo_usd': str(meta.objetivo_usd),
        'porcentaje': str(porcentaje),
        'restante_usd': str(restante),
    }


class SincronizarTasaView(APIView):
    """
    Vista para la gestión y consulta de la tasa oficial.
    Implementa lógica defensiva contra valores nulos o en cero,
    con doble fuente de verdad: ParametroGlobal y TasaCambio.
    """
    def get_permissions(self):
        # POST (sincronizar): cualquier personal de cobranza/caja puede disparar
        # GET (consultar): solo admin/director/sistemas
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), EsPersonalCobranza()]
        return [permissions.IsAuthenticated(), IsSystemAdminOrDirector()]

    def get(self, request):
        """
        Consulta la tasa actual con triple nivel de recuperación:
          1. ParametroGlobal (fuente rápida principal)
          2. TasaCambio (fallback si ParametroGlobal está en 0 o corrupto)
          3. Scraping síncrono (último recurso, bloquea una sola vez)
        Nunca devuelve 0 al frontend.
        """
        try:
            # --- Fuente 1: ParametroGlobal ---
            tasa_valor = Decimal('0')
            parametro = ParametroGlobal.objects.filter(clave="TASA_BCV_ACTUAL").first()

            if parametro and parametro.valor:
                try:
                    tasa_valor = Decimal(parametro.valor)
                except InvalidOperation:
                    logger.warning(
                        f"ParametroGlobal tiene un valor no numérico: '{parametro.valor}'. "
                        "Se procederá al fallback."
                    )
                    tasa_valor = Decimal('0')

            # --- Fuente 2: TasaCambio (fallback ante ParametroGlobal en 0) ---
            if tasa_valor <= Decimal('0'):
                ultima = TasaCambio.objects.order_by('-id').first()
                if ultima and ultima.valor_bs and ultima.valor_bs > Decimal('0'):
                    tasa_valor = ultima.valor_bs
                    logger.warning(
                        f"ParametroGlobal estaba en 0 o ausente. "
                        f"Recuperado desde TasaCambio: {tasa_valor}. "
                        "Activando corrección de consistencia..."
                    )
                    # Corrige la inconsistencia para la próxima consulta
                    ParametroGlobal.objects.update_or_create(
                        clave="TASA_BCV_ACTUAL",
                        defaults={
                            "valor": str(tasa_valor),
                            "descripcion": (
                                f"Corregido automáticamente por inconsistencia "
                                f"detectada en consulta GET"
                            )
                        }
                    )

            # --- Fuente 3: Scraping síncrono (último recurso) ---
            if tasa_valor <= Decimal('0'):
                logger.warning(
                    "Ambas fuentes internas en 0 o ausentes. "
                    "Iniciando rescate síncrono contra BCV..."
                )
                tasa_valor = sincronizar_tasa_con_blindaje()

            # --- Respuesta final ---
            if tasa_valor and tasa_valor > Decimal('0'):
                return Response({"valor": tasa_valor}, status=status.HTTP_200_OK)

            logger.error(
                "Las tres fuentes de recuperación fallaron. "
                "Respondiendo 503 al cliente."
            )
            return Response(
                {"error": "Tasa no disponible temporalmente. Intente en unos minutos."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        except Exception as e:
            logger.error(f"Excepción crítica en consulta de tasa: {str(e)}")
            return Response(
                {"error": "Tasa no disponible temporalmente. Intente en unos minutos."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

    def post(self, request):
        """
        Disparador manual de emergencia.
        SEGURIDAD: Ignora request.data para evitar inyección de tasas falsas.
        """
        tasa = sincronizar_tasa_con_blindaje()

        if tasa is not None:
            # El frontend en sistemas.jsx espera una respuesta con la clave 'valor'
            return Response({"valor": tasa}, status=status.HTTP_200_OK)

        return Response(
            {"error": "No se pudo sincronizar la tasa cambiaria con el BCV ni sus fuentes de respaldo."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ──────────────────────────────────────────────────────────────────────────────
# DASHBOARD STATS
# ──────────────────────────────────────────────────────────────────────────────

class DashboardStatsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from academico.models import PeriodoEscolar
        from secretaria.models import Alumno, ConfiguracionGrado
        from multisede.models import Sede
        from django.db.models import Sum, Count

        from .metricas_dashboard import (
            _rango_fechas_dt,
            calcular_cartera_y_mora_por_grado,
            calcular_pendientes_operativos,
            calcular_recaudacion_mes,
            construir_top_grados_mora,
        )
        from .mora import annotate_en_mora

        sede_id = resolver_sede_filtro(request.user, request.query_params.get('sede'))
        ahora_local = timezone.localtime()
        hoy = ahora_local.date()

        activos = filtrar_por_sede(
            request.user, Alumno.objects.filter(activo=True), campo='sede', sede_id=sede_id
        )
        activos_no_becados = activos.exclude(estatus_financiero='becado')
        # Conteos en vivo con el criterio canónico de mora (coincide con la lista
        # de morosos y el módulo de alumnos, sin depender de la tarea Celery).
        activos_mora = annotate_en_mora(activos_no_becados, hoy=hoy)
        morosos = activos_mora.filter(en_mora=True).count()
        solventes = activos_mora.filter(en_mora=False).count()
        becados = activos.filter(estatus_financiero='becado').count()
        total_cobrables = solventes + morosos
        masculino = activos.filter(genero='masculino').count()
        femenino = activos.filter(genero='femenino').count()
        total_activos = activos.count()
        # Alumno.objects filtra activo=True por defecto; usar el manager completo
        # filtrado por sede con exactamente el mismo alcance que total_activos.
        inactivos = filtrar_por_sede(
            request.user, Alumno.todos.filter(activo=False), campo='sede', sede_id=sede_id
        ).count()

        base_cobrable = total_cobrables
        porcentaje_solvencia = (
            round(solventes / base_cobrable * 100.0, 1) if base_cobrable > 0 else None
        )

        tasa_valor = Decimal('0')
        ultima_tasa = TasaCambio.objects.order_by('-fecha', '-id').first()
        parametro = ParametroGlobal.objects.filter(clave="TASA_BCV_ACTUAL").first()
        if parametro and parametro.valor:
            try:
                tasa_valor = Decimal(parametro.valor)
            except InvalidOperation:
                pass

        if tasa_valor <= 0 and ultima_tasa and ultima_tasa.valor_bs > 0:
            tasa_valor = ultima_tasa.valor_bs

        tasa_bcv_fecha = (
            timezone.localtime(ultima_tasa.fecha).isoformat()
            if ultima_tasa and ultima_tasa.fecha
            else None
        )
        tasa_bcv_fuente = ultima_tasa.fuente if ultima_tasa else None

        pe_activo = filtrar_por_sede(
            request.user,
            PeriodoEscolar.objects.filter(estado='activo'),
            campo='sede',
            sede_id=sede_id,
        ).first()
        periodo_escolar = pe_activo.nombre if pe_activo else None

        # Cobranza del día (hora local America/Caracas)
        dt_hoy_ini, dt_hoy_fin = _rango_fechas_dt(hoy, hoy)
        pagos_hoy = filtrar_por_sede(
            request.user,
            Pago.objects.filter(
                fecha_pago__gte=dt_hoy_ini,
                fecha_pago__lt=dt_hoy_fin,
                estatus='completado',
            ),
            campo='sede',
            sede_id=sede_id,
        )
        cobrado_hoy_usd = pagos_hoy.filter(
            metodo_pago__in=['efectivo', 'zelle']
        ).aggregate(t=Sum('monto_usd'))['t'] or Decimal('0')
        cobrado_hoy_ves = pagos_hoy.aggregate(t=Sum('monto_ves'))['t'] or Decimal('0')
        pagos_hoy_count = pagos_hoy.aggregate(c=Count('id'))['c'] or 0
        cobrado_hoy_total_usd = round(
            float(pagos_hoy.aggregate(t=Sum('monto_usd'))['t'] or Decimal('0')), 2
        )
        cobrado_hoy_ves_puro = round(
            float(
                pagos_hoy.exclude(metodo_pago__in=['efectivo', 'zelle'])
                .aggregate(t=Sum('monto_ves'))['t'] or Decimal('0')
            ),
            2,
        )

        # Ocupación y morosidad por grado — antes 2 queries POR grado (una de
        # ellas con 4 Exists() anidados), ~30-40 queries pesadas por carga del
        # dashboard. Ahora agregaciones totales, sin importar cuántos grados
        # existan.
        configs = ConfiguracionGrado.objects.order_by('grado_seccion')

        totales_por_grado = {
            row['grado_seccion']: row['total']
            for row in activos.values('grado_seccion').annotate(total=Count('id'))
        }
        no_becados_por_grado = {
            row['grado_seccion']: row['total']
            for row in activos_no_becados.values('grado_seccion').annotate(total=Count('id'))
        }
        morosos_por_grado = {
            row['grado_seccion']: row['morosos']
            for row in activos_mora
                .values('grado_seccion')
                .annotate(morosos=Count('id', filter=Q(en_mora=True)))
        }

        grados = []
        for cfg in configs:
            grados.append({
                'grado':            cfg.grado_seccion,
                'cupos_maximos':    cfg.cupos_maximos,
                'cupos_utilizados': cfg.cupos_utilizados,
                'total_alumnos':    totales_por_grado.get(cfg.grado_seccion, 0),
                'morosos':          morosos_por_grado.get(cfg.grado_seccion, 0),
            })

        recaudacion_mes = calcular_recaudacion_mes(request.user, sede_id=sede_id, hoy=hoy)
        cartera, _, vencido_por_grado = calcular_cartera_y_mora_por_grado(
            request.user, sede_id=sede_id, hoy=hoy
        )
        pendientes_operativos = calcular_pendientes_operativos(
            request.user, sede_id=sede_id, hoy=hoy
        )
        top_grados_mora = construir_top_grados_mora(
            totales_por_grado,
            no_becados_por_grado,
            morosos_por_grado,
            vencido_por_grado,
            limite=5,
        )

        sede_ids_permitidas = sedes_permitidas_ids(request.user)
        sedes_activas = list(Sede.objects.filter(activa=True).values('id', 'nombre'))
        if sede_id is not None:
            sede_filtrada = Sede.objects.filter(id=sede_id).values('id', 'nombre').first()
            alcance = 'filtrada'
            meta_sede_id = sede_filtrada['id'] if sede_filtrada else sede_id
            sede_nombre = sede_filtrada['nombre'] if sede_filtrada else None
            num_sedes = 1 if sede_filtrada else 0
        elif sede_ids_permitidas is None:
            if len(sedes_activas) <= 1:
                alcance = 'unica'
                meta_sede_id = sedes_activas[0]['id'] if sedes_activas else None
                sede_nombre = sedes_activas[0]['nombre'] if sedes_activas else None
                num_sedes = len(sedes_activas)
            else:
                alcance = 'red'
                meta_sede_id = None
                sede_nombre = 'Todas las sedes'
                num_sedes = len(sedes_activas)
        else:
            sedes_usuario = list(
                Sede.objects.filter(id__in=sede_ids_permitidas).values('id', 'nombre')
            )
            alcance = 'filtrada'
            num_sedes = len(sedes_usuario)
            if num_sedes == 1:
                meta_sede_id = sedes_usuario[0]['id']
                sede_nombre = sedes_usuario[0]['nombre']
            else:
                meta_sede_id = None
                sede_nombre = ', '.join(s['nombre'] for s in sedes_usuario) if sedes_usuario else None

        calculado_en = ahora_local.isoformat()
        meta = {
            'calculado_en': calculado_en,
            'timezone': settings.TIME_ZONE,
            'periodo': {
                'tipo': 'dia',
                'etiqueta': hoy.strftime('%Y-%m-%d'),
                'desde': hoy.isoformat(),
                'hasta': hoy.isoformat(),
            },
            'sede': {
                'alcance': alcance,
                'id': meta_sede_id,
                'nombre': sede_nombre,
                'sedes_incluidas': num_sedes,
            },
            'universo': 'Alumnos activos en sede; solvencia/mora calculada sobre cobrables (excluye becados)',
            'fuentes': ['secretaria.Alumno', 'cobranza.Mensualidad', 'cobranza.Pago', 'cobranza.TasaBCV'],
            'calidad': {
                'estado': 'ok',
                'advertencias': [],
            },
        }

        return Response({
            'total_activos':         total_activos,
            'total_cobrables':       total_cobrables,
            'total_becados':         becados,
            'inactivos':             inactivos,
            'solventes':             solventes,
            'morosos':               morosos,
            'becados':               becados,
            'masculino':             masculino,
            'femenino':              femenino,
            'tasa_bcv':              tasa_valor,
            'tasa_bcv_fecha':        tasa_bcv_fecha,
            'tasa_bcv_fuente':       tasa_bcv_fuente,
            'periodo_escolar':       periodo_escolar,
            'base_cobrable':         base_cobrable,
            'porcentaje_solvencia':  porcentaje_solvencia,
            'cobrado_hoy_usd':       cobrado_hoy_usd,
            'cobrado_hoy_ves':       cobrado_hoy_ves,
            'cobrado_hoy_total_usd': cobrado_hoy_total_usd,
            'cobrado_hoy_ves_puro':  cobrado_hoy_ves_puro,
            'pagos_hoy_count':       pagos_hoy_count,
            'grados':                grados,
            'recaudacion_mes':       recaudacion_mes,
            'cartera':               cartera,
            'pendientes_operativos': pendientes_operativos,
            'top_grados_mora':       top_grados_mora,
            'calculado_en':          calculado_en,
            'meta':                  meta,
        })


# ──────────────────────────────────────────────────────────────────────────────
# BÚSQUEDA DE ALUMNO/REPRESENTANTE PARA COBRANZA
# ──────────────────────────────────────────────────────────────────────────────

MES_NOMBRES = {
    1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril',
    5: 'Mayo', 6: 'Junio', 7: 'Julio', 8: 'Agosto',
    9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre',
}


class BuscarAlumnoCobranzaView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    MES_NOMBRES = MES_NOMBRES

    def _alumno_data(self, alumno, fecha_cotizacion=None):
        hoy = timezone.localdate()
        fecha_cotizacion = fecha_cotizacion or hoy
        if not alumno.activo:
            from .saldos_recargos_convenio import items_penalidades_convenio
            penalidades = items_penalidades_convenio(alumno_ids=[alumno.id], hoy=hoy)
            return {
                'id': alumno.id, 'nombre': alumno.nombre,
                'nombre_completo': f'{alumno.nombre} {alumno.apellido}',
                'cedula_escolar': alumno.cedula_escolar, 'grado': alumno.grado_seccion or 'Sin grado',
                'estatus': 'mora' if penalidades else alumno.estatus_financiero,
                'penalidades_convenio': penalidades,
                'total_penalidades_convenio_usd': str(sum((p['monto_usd'] for p in penalidades), Decimal('0.00'))),
                'mensualidades_pendientes': [], 'mensualidades_futuras': [],
                'cuotas_inscripcion_pendientes': [], 'cuotas_solvencia_pendientes': [],
                'cuotas_proyecto_inversion_pendientes': [], 'detalle_deuda': [],
                'fecha_cotizacion': fecha_cotizacion.isoformat(),
            }

        # Auto-crear los meses del año escolar activo que falten, mes actual
        # incluido (antes solo se creaban futuros y el mes en curso nunca
        # generaba deuda). Los becados totales no cargan mensualidades. El
        # rango de meses sale siempre de ConfiguracionSistema (fecha de inicio
        # y fin de clases), nunca de un rango fijo.
        if alumno.activo and alumno.estatus_financiero != 'becado':
            from .services import generar_mensualidades, meses_ano_escolar, rango_ano_escolar
            rango = rango_ano_escolar()
            if rango:
                fecha_inicio, fecha_fin = rango
                meses_pendientes = [
                    (m, a) for (m, a) in meses_ano_escolar(fecha_inicio, fecha_fin)
                    if (a, m) >= (hoy.year, hoy.month)
                ]
                generar_mensualidades([alumno], meses_pendientes)

        def to_list(qs):
            # `saldo` (monto_usd - monto_pagado) se expone igual que ya hace
            # cuotas_proyecto_inversion más abajo: tras un abono parcial la
            # mensualidad sigue pendiente pero por menos del monto original,
            # y el frontend debe cobrar/mostrar el saldo, no el monto lleno.
            return [
                {
                    'id':           row['id'],
                    'mes':          self.MES_NOMBRES.get(row['mes'], str(row['mes'])),
                    'anio':         row['anio'],
                    'monto_usd':    str(row['monto_usd']),
                    'monto_pagado': str(row['monto_pagado']),
                    'saldo':        str(max(Decimal('0.00'), row['monto_usd'] - row['monto_pagado'])),
                }
                for row in qs
            ]

        def to_list_con_recargo_descuento(qs):
            """Igual que to_list(), pero agrega el recargo/descuento
            PROSPECTIVO (evaluado en la fecha de cotización, con
            resolver_recargo/resolver_descuento
            — misma fuente de verdad que usa RegistrarPagoView al cobrar) para
            que el cajero vea en el preview el monto real a cobrar, no solo el
            saldo nominal. Antes de esta feature, la pantalla de cobro no
            mostraba el recargo en absoluto (deuda técnica detectada). Recargo
            y descuento son mutuamente excluyentes (ver ReglaRecargoPago.clean()),
            así que a lo sumo uno de los dos es distinto de cero por fila."""
            from .recargos import precargar_contexto_recargos, resolver_recargo
            from .descuentos import resolver_descuento
            from .mora import fecha_vencimiento_mensualidad
            qs = list(qs)
            cache_reglas = precargar_contexto_recargos(qs)
            lineas = []
            for m in qs:
                saldo = max(Decimal('0.00'), m.monto_usd - m.monto_pagado)
                fecha_vencimiento = fecha_vencimiento_mensualidad(m)
                resultado_recargo = resolver_recargo(m, fecha_cotizacion, _cache_reglas=cache_reglas)
                resultado_descuento = resolver_descuento(m, fecha_cotizacion, _cache_reglas=cache_reglas)
                monto_recargo = resultado_recargo['monto_usd'] if resultado_recargo else Decimal('0.00')
                monto_descuento = resultado_descuento['monto_descontado_usd'] if resultado_descuento else Decimal('0.00')
                lineas.append({
                    'id':               m.id,
                    'mes':              self.MES_NOMBRES.get(m.mes, str(m.mes)),
                    'anio':             m.anio,
                    'monto_usd':        str(m.monto_usd),
                    'monto_pagado':     str(m.monto_pagado),
                    'saldo':            str(saldo),
                    'monto_recargo':    str(monto_recargo),
                    'nombre_recargo':   resultado_recargo['nombre'] if resultado_recargo else None,
                    'monto_descuento':  str(monto_descuento),
                    'nombre_descuento': resultado_descuento['nombre'] if resultado_descuento else None,
                    'saldo_a_pagar_hoy': str(max(Decimal('0.00'), saldo + monto_recargo - monto_descuento)),
                    'fecha_vencimiento': fecha_vencimiento,
                    'vencida': saldo > 0 and fecha_vencimiento <= hoy,
                    'cobrable_por_whatsapp': saldo > 0 and fecha_vencimiento <= hoy,
                })
            return lineas

        mensualidades = to_list_con_recargo_descuento(
            Mensualidad.objects.filter(alumno=alumno, pagado=False)
            .filter(Q(anio__lt=hoy.year) | Q(anio=hoy.year, mes__lte=hoy.month))
            .select_related('alumno').prefetch_related('lineas_recargo')
            .order_by('anio', 'mes')
        )
        mensualidades_futuras = to_list(
            Mensualidad.objects.filter(alumno=alumno, pagado=False)
            .filter(Q(anio__gt=hoy.year) | Q(anio=hoy.year, mes__gt=hoy.month))
            .values('id', 'mes', 'anio', 'monto_usd', 'monto_pagado')
            .order_by('anio', 'mes')
        )
        # Igual que solvencia: se expone `saldo` para que, tras un abono
        # parcial, la cuota siga apareciendo por lo que realmente falta.
        cuotas_inscripcion = [
            {**c, 'saldo': max(Decimal('0.00'), c['monto_usd'] - c['monto_pagado'])}
            for c in CuotaInscripcion.objects.filter(alumno=alumno, pagado=False)
            .values('id', 'periodo_escolar', 'monto_usd', 'monto_pagado')
            .order_by('-periodo_escolar')
        ]
        # Se expone `saldo` (monto_usd - monto_pagado), igual que ya hace
        # cuotas_proyecto_inversion más abajo: tras un abono parcial la cuota
        # sigue pendiente pero por menos del monto original, y el frontend
        # necesita el saldo real (no el monto lleno) para mostrar/limitar el
        # siguiente abono — si no, permite escribir hasta el monto original y
        # el backend lo rechaza al validar contra el saldo real (bug: abono
        # parcial sucesivo de solvencia rechazado con "excede el saldo").
        cuotas_solvencia = [
            {**c, 'saldo': max(Decimal('0.00'), c['monto_usd'] - c['monto_pagado'])}
            for c in CuotaSolvencia.objects.filter(alumno=alumno, pagado=False, monto_usd__gt=0)
            .values('id', 'periodo_escolar', 'monto_usd', 'monto_pagado', 'concepto')
            .order_by('-periodo_escolar')
        ]
        # Proyecto de Inversión y otros cargos especiales: cuota del REPRESENTANTE
        # (no del alumno), por eso se filtra por alumno.representante.
        cuotas_proyecto_inversion = [
            {
                'id': c['id'],
                'periodo_escolar': c['periodo_escolar'],
                'monto_usd': c['monto_usd'],
                'monto_pagado': c['monto_pagado'],
                'nombre_concepto': c['tipo_concepto__nombre'] or 'Proyecto de Inversión',
                'saldo': max(Decimal('0.00'), c['monto_usd'] - c['monto_pagado']),
            }
            for c in (
                CuotaProyectoInversion.objects.filter(representante=alumno.representante, pagado=False)
                .values('id', 'periodo_escolar', 'monto_usd', 'monto_pagado', 'tipo_concepto__nombre')
                .order_by('-periodo_escolar')
                if alumno.representante_id else []
            )
        ]
        # Estatus EN VIVO con el criterio canónico (cobranza/mora.py), no el
        # campo persistido que solo se sincroniza con la corrida nocturna.
        from secretaria.models import Alumno as AlumnoModel
        from .mora import annotate_en_mora, estatus_financiero_actual
        from .deudas import deudas_pendientes_alumno
        alumno_anotado = annotate_en_mora(
            AlumnoModel.todos.filter(pk=alumno.pk), hoy
        ).first() or alumno
        detalle_deuda = [
            {
                **{k: v for k, v in item.items() if k not in (
                    'monto_nominal_usd', 'monto_pagado_usd', 'saldo_pendiente_usd',
                )},
                'monto_nominal_usd': str(item['monto_nominal_usd']),
                'monto_pagado_usd': str(item['monto_pagado_usd']),
                'saldo_pendiente_usd': str(item['saldo_pendiente_usd']),
            }
            for item in deudas_pendientes_alumno(alumno, hoy)
        ]

        from .saldos_recargos_convenio import items_penalidades_convenio
        penalidades = items_penalidades_convenio(alumno_ids=[alumno.id], hoy=hoy)
        total_penalidades = sum((p['monto_usd'] for p in penalidades), Decimal('0.00'))
        return {
            'penalidades_convenio': penalidades,
            'total_penalidades_convenio_usd': str(total_penalidades),
            'fecha_cotizacion':               fecha_cotizacion.isoformat(),
            'id':                            alumno.id,
            'nombre':                        alumno.nombre,
            'nombre_completo':               f"{alumno.nombre} {alumno.apellido}",
            'cedula_escolar':                alumno.cedula_escolar,
            'grado':                         alumno.grado_seccion or 'Sin grado',
            'estatus':                       estatus_financiero_actual(alumno_anotado),
            'mensualidades_pendientes':      mensualidades,
            'mensualidades_futuras':         mensualidades_futuras,
            'cuotas_inscripcion_pendientes': cuotas_inscripcion,
            'cuotas_solvencia_pendientes':   cuotas_solvencia,
            'cuotas_proyecto_inversion_pendientes': cuotas_proyecto_inversion,
            # Contrato único de deuda: nominal, abonos acumulados, saldo y
            # estado. Las listas específicas se mantienen por compatibilidad.
            'detalle_deuda': detalle_deuda,
        }

    def _rep_data(self, rep):
        return {
            'id':        rep.id,
            'nombre':    rep.nombre,
            'apellido':  rep.apellido,
            'cedula':    rep.cedula,
            'telefono':  rep.telefono,
            'correo':    rep.correo,
            'direccion': rep.direccion,
        }

    def get(self, request, cedula):
        from secretaria.models import Representante, Alumno

        fecha_cotizacion = timezone.localdate()
        fecha_param = request.query_params.get('fecha_referencia')
        if fecha_param:
            fecha_cotizacion = parse_date(fecha_param)
            if fecha_cotizacion is None:
                return Response(
                    {'fecha_referencia': 'Usa una fecha válida en formato AAAA-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if fecha_cotizacion > timezone.localdate():
                return Response(
                    {'fecha_referencia': 'La fecha de cotización no puede ser futura.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Intento 1: buscar como cédula de representante
        from .saldos_recargos_convenio import penalidades_pendientes
        anclas_penalidades = penalidades_pendientes().values_list('alumno_imputado_id', flat=True)
        rep = Representante.objects.filter(cedula=cedula).first()
        if rep:
            alumnos = filtrar_por_sede(
                request.user,
                Alumno.todos.filter(Q(activo=True) | Q(id__in=anclas_penalidades), representante=rep),
                campo='sede',
            ).select_related('representante')
            return Response({
                'representante': self._rep_data(rep),
                'alumnos':       [self._alumno_data(a, fecha_cotizacion) for a in alumnos],
            })

        # Intento 2: buscar como cédula escolar de alumno
        alumno = filtrar_por_sede(
            request.user, Alumno.todos.filter(Q(activo=True) | Q(id__in=anclas_penalidades), cedula_escolar=cedula), campo='sede'
        ).select_related('representante').first()
        if alumno:
            return Response({
                'representante': self._rep_data(alumno.representante) if alumno.representante else None,
                'alumnos':       [self._alumno_data(alumno, fecha_cotizacion)],
            })

        return Response({'representante': None, 'alumnos': []})


# ──────────────────────────────────────────────────────────────────────────────
# LISTADO DE BANCOS
# ──────────────────────────────────────────────────────────────────────────────

class BancosListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from django.core.cache import cache
        from .signals import CACHE_KEY_BANCOS_ACTIVOS

        # ?para=conciliador: bancos disponibles en el conciliador
        # (activo_conciliador), que pueden incluir bancos inactivos para caja.
        if request.query_params.get('para') == 'conciliador':
            bancos = BancoInstitucional.objects.filter(activo_conciliador=True).order_by('nombre')
            return Response(BancoInstitucionalSerializer(bancos, many=True).data)

        data = cache.get(CACHE_KEY_BANCOS_ACTIVOS)
        if data is None:
            bancos = BancoInstitucional.objects.filter(activo=True).order_by('nombre')
            data = BancoInstitucionalSerializer(bancos, many=True).data
            # TTL de 5 min como red de seguridad además de la invalidación por
            # señal (cobranza/signals.py), por si corre con varios workers.
            cache.set(CACHE_KEY_BANCOS_ACTIVOS, data, timeout=300)
        return Response(data)


# ──────────────────────────────────────────────────────────────────────────────
# REGISTRO DE PAGO
# ──────────────────────────────────────────────────────────────────────────────

class RegistrarPagoView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    @transaction.atomic
    def post(self, request):
        data_entrada = request.data
        if request.data.get('payload'):
            try:
                data_entrada = json.loads(request.data['payload'])
            except (TypeError, json.JSONDecodeError):
                return Response({'error': 'El detalle del pago adjunto no es válido.'}, status=status.HTTP_400_BAD_REQUEST)
            if request.FILES.get('comprobante_retroactivo'):
                data_entrada['comprobante_retroactivo'] = request.FILES['comprobante_retroactivo']
        from .serializers import ReferenciaDuplicadaError
        try:
            serializer = PagoCreateSerializer(data=data_entrada, context={'request': request})
            serializer.is_valid(raise_exception=True)
        except ReferenciaDuplicadaError as exc:
            return Response(
                {
                    'non_field_errors': [exc.mensaje],
                    'referencia_duplicada': exc.referencia_duplicada,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = serializer.validated_data

        alumno_titular    = data['alumno']
        alumnos_resueltos = data['alumnos_resueltos']

        # Multi-sede: un usuario restringido a una o más sedes no puede
        # registrar pagos de alumnos de otra sede aunque conozca su id.
        sede_ids_permitidas = sedes_permitidas_ids(request.user)
        if sede_ids_permitidas is not None:
            alumnos_fuera_de_sede = [
                a['alumno'] for a in alumnos_resueltos
                if a['alumno'].sede_id not in sede_ids_permitidas
            ]
            if alumno_titular.sede_id not in sede_ids_permitidas or alumnos_fuera_de_sede:
                return Response(
                    {"error": "No tiene acceso a uno o más de los alumnos de esta operación."},
                    status=status.HTTP_403_FORBIDDEN
                )

        # Comprobante del portal que procesa este pago (aprobar = registrar el
        # pago en caja). Se bloquea ANTES de crear los pagos y dentro de este
        # mismo atomic: si cualquier paso posterior falla, todo se revierte y
        # el comprobante sigue pendiente.
        comprobante_portal = None
        comprobante_portal_id = data.get('comprobante_portal_id')
        if comprobante_portal_id:
            from portal.services import (
                ComprobanteConMensualidadesFaltantes, ComprobanteDeOtroAlumno,
                ComprobanteNoEncontrado, ComprobanteYaProcesado,
                bloquear_comprobante_para_caja,
            )
            try:
                mensualidad_ids_pago = [
                    mensualidad_id
                    for alumno_resuelto in alumnos_resueltos
                    for mensualidad_id in (
                        list(alumno_resuelto['mensualidad_ids'])
                        + list(alumno_resuelto['mensualidad_adelanto_ids'])
                    )
                ]
                comprobante_portal = bloquear_comprobante_para_caja(
                    comprobante_portal_id, [a['alumno'].id for a in alumnos_resueltos],
                    mensualidad_ids_pago,
                    usuario=request.user,
                )
            except ComprobanteNoEncontrado:
                return Response(
                    {"error": "Comprobante del portal no encontrado."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except ComprobanteYaProcesado as exc:
                return Response(
                    {
                        "error": f"Este comprobante ya fue procesado (estatus: {exc.estatus}).",
                        "estatus": exc.estatus,
                        "pago_id": exc.pago_id,
                        "operacion_uuid": exc.operacion_uuid,
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            except ComprobanteDeOtroAlumno:
                return Response(
                    {"error": "El comprobante es de una mensualidad de otro alumno; "
                              "no corresponde a los alumnos de este pago."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            except ComprobanteConMensualidadesFaltantes as exc:
                return Response(
                    {
                        "error": (
                            "Incluye todas las mensualidades respaldadas por el comprobante "
                            "antes de registrar el pago."
                        ),
                        "mensualidad_ids_faltantes": exc.mensualidad_ids,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        tasa   = data['tasa']
        # Tasa efectiva de la operación: manual (histórica) si vino, si no
        # la de hoy — resuelta en un solo lugar por el serializer (ver
        # PagoCreateSerializer.validate) para no repetir la decisión aquí.
        tasa_valor = data['tasa_valor']
        fecha_pago_retroactiva = data.get('fecha_pago')
        motivo_retroactivo = data.get('motivo')
        comprobante_retroactivo = data.get('comprobante_retroactivo')
        vuelto_usd = data.get('vuelto_usd', Decimal('0.00')) or Decimal('0.00')
        vuelto_ves = data.get('vuelto_ves', Decimal('0.00')) or Decimal('0.00')
        # Excedente (pagado de más que se queda en el colegio). El serializer
        # ya rechazó vuelto + excedente a la vez; abajo, con los abonos y
        # recargos resueltos, se valida que no supere lo pagado de más.
        excedente_usd = data.get('excedente_usd') or Decimal('0.00')
        excedente_ves = data.get('excedente_ves') or Decimal('0.00')

        proyecto_inversion_ids = data.get('proyecto_inversion_ids', [])

        # El concepto se deriva de las deudas realmente seleccionadas (de
        # cualquiera de los alumnos incluidos en la operación), no del
        # selector manual: una misma transacción puede saldar cuotas de
        # distinto tipo a la vez (p. ej. mensualidad + proyecto de inversión),
        # y de varios hermanos simultáneamente. Si no se seleccionó ninguna
        # cuota estructurada (pago libre: materiales, multa, otro), se respeta
        # el concepto elegido manualmente en el form.
        grupos_presentes = []
        if any(a['mensualidad_ids'] or a['mensualidad_adelanto_ids'] for a in alumnos_resueltos):
            grupos_presentes.append('mensualidad')
        if any(a['cuota_inscripcion_ids'] for a in alumnos_resueltos):
            grupos_presentes.append('inscripcion')
        if any(a['cuota_solvencia_ids'] for a in alumnos_resueltos):
            grupos_presentes.append('solvencia')
        if proyecto_inversion_ids:
            grupos_presentes.append('proyecto_inversion')

        if len(grupos_presentes) == 1:
            concepto = grupos_presentes[0]
        elif len(grupos_presentes) > 1:
            concepto = 'mixto'
        else:
            concepto = data.get('concepto', 'mensualidad')

        operacion_uuid = data.get('operacion_uuid') or uuid.uuid4()

        pagos_creados = []
        for pago_item in data['pagos']:
            metodo    = pago_item['metodo_pago']
            monto_usd = pago_item['monto_usd']
            monto_ves = pago_item['monto_ves']

            if monto_usd > 0:
                monto_usd_final = monto_usd
                monto_ves_final = (monto_usd * tasa_valor).quantize(Decimal('0.01'))
            elif monto_ves > 0:
                monto_ves_final = monto_ves
                monto_usd_final = (monto_ves / tasa_valor).quantize(Decimal('0.01'))
            else:
                continue

            banco = None
            if pago_item.get('banco_receptor_id'):
                # El serializer ya validó que este id existe (ver
                # RegistrarPagoSerializer.validate) — si llega hasta acá y no
                # existe, es un bug de validación, no un caso silencioso a
                # ignorar: con el banco ahora obligatorio para métodos no
                # efectivo, guardar el Pago sin banco por error de por medio
                # rompería la unicidad compuesta (referencia, método, banco).
                banco = BancoInstitucional.objects.get(id=pago_item['banco_receptor_id'])

            observaciones_item = pago_item.get('observaciones', '') or ''
            if motivo_retroactivo:
                observaciones_item = f"[CARGA RETROACTIVA] {motivo_retroactivo}\n{observaciones_item}"

            es_primer_pago = len(pagos_creados) == 0
            pago = Pago(
                alumno=alumno_titular,
                usuario_receptor=request.user,
                banco_receptor=banco,
                operacion_uuid=operacion_uuid,
                metodo_pago=metodo,
                concepto=concepto,
                monto_usd=monto_usd_final,
                tasa_aplicada=tasa_valor,
                monto_ves=monto_ves_final,
                referencia=pago_item.get('referencia', '') or '',
                numero_lote=pago_item.get('numero_lote', '') or '',
                observaciones=observaciones_item,
                representante_documento=data.get('representante_documento', '') or '',
                representante_nombre=data.get('representante_nombre', '') or '',
                vuelto_usd=vuelto_usd if es_primer_pago else Decimal('0.00'),
                vuelto_ves=vuelto_ves if es_primer_pago else Decimal('0.00'),
                # Mismo criterio que el vuelto: solo en el primer pago.
                excedente_usd=excedente_usd if es_primer_pago else Decimal('0.00'),
                excedente_ves=excedente_ves if es_primer_pago else Decimal('0.00'),
            )
            if es_primer_pago and comprobante_retroactivo:
                pago.comprobante_retroactivo = comprobante_retroactivo
                pago.comprobante_retroactivo_subido_en = timezone.now()
                pago.comprobante_retroactivo_subido_por = request.user
            elif (es_primer_pago and fecha_pago_retroactiva and comprobante_portal is not None
                  and comprobante_portal.archivo):
                # Carga retroactiva de un comprobante del portal sin adjunto
                # propio: el respaldo es el MISMO archivo que subió el
                # representante (se reutiliza el name; no se duplican bytes).
                # Sigue servido por /api/media-protegido/comprobantes/<archivo>/
                # (ComprobanteProtegidoView lo busca por ComprobantePago.archivo).
                pago.comprobante_retroactivo.name = comprobante_portal.archivo.name
                pago.comprobante_retroactivo_subido_en = timezone.now()
                pago.comprobante_retroactivo_subido_por = request.user
            if fecha_pago_retroactiva:
                pago.fecha_pago = fecha_pago_retroactiva
            pago.save()
            pagos_creados.append(pago)

        if not pagos_creados:
            return Response(
                {"error": "No se procesó ningún pago. Verifique los montos."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Bolsa real disponible para aplicar a deudas estructuradas. No se
        # descuenta el excedente declarado antes de aplicar deuda: primero se
        # cubre toda la deuda seleccionada hasta el neto recibido, y la
        # conciliación al final rechaza cualquier excedente superior a
        # max(neto_recibido - deuda_aplicada, 0).
        total_recibido_usd = sum((p.monto_usd for p in pagos_creados), Decimal('0.00'))
        vuelto_en_usd_aplicar = max(
            vuelto_usd,
            (vuelto_ves / tasa_valor).quantize(Decimal('0.01')) if tasa_valor else Decimal('0.00'),
        )
        disponible_deuda_usd = max(
            total_recibido_usd - vuelto_en_usd_aplicar,
            Decimal('0.00'),
        )

        # Mensualidades del mes en curso/atrasadas y adelantos de meses futuros
        # comparten el mismo tratamiento: ambas son filas de Mensualidad que hay
        # que marcar como pagadas. Se procesa alumno por alumno (cada hermano
        # incluido en la operación) para no filtrar por un único `alumno`.
        from .recargos import resolver_recargo
        from .descuentos import resolver_descuento
        from .models import LineaRecargoPago, LineaDescuentoPago
        from .deudas import registrar_aplicacion

        # Con carga retroactiva, el recargo por mora y el fecha_pago de la
        # Mensualidad deben reflejar la fecha REAL en que se recibió el
        # dinero, no la fecha en que se cargó la operación en el sistema —
        # de lo contrario se cobra o se exime el recargo según cuándo el
        # cajero tipeó el pago, no según cuándo el representante pagó.
        fecha_cobro = fecha_pago_retroactiva if fecha_pago_retroactiva else timezone.now()
        # Abono parcial: {mensualidad_id (str o int): monto_a_abonar}. Un id de
        # mensualidad_ids/mensualidad_adelanto_ids que NO aparece acá se
        # interpreta como pago TOTAL del saldo (mismo comportamiento de
        # siempre, sin regresión) — mismo contrato que ya usa
        # montos_proyecto_inversion para CuotaProyectoInversion.
        montos_mensualidades = data.get('montos_mensualidades') or {}
        # Deuda realmente cobrada en esta operación (USD): abonos de dinero a
        # cada cuota + recargos. Los descuentos (ajuste) no son dinero
        # recibido y no cuentan. Sirve para validar el excedente.
        deuda_cobrada_usd = Decimal('0.00')
        todas_mensualidades_qs = Mensualidad.objects.none()
        recargos_por_mensualidad = {}  # {mensualidad_id: {'nombre':..., 'monto_usd':...}}
        descuentos_por_mensualidad = {}  # {mensualidad_id: {'nombre':..., 'monto_final_usd':..., 'monto_descontado_usd':...}}
        for a in alumnos_resueltos:
            ids = list(set(a['mensualidad_ids']) | set(a['mensualidad_adelanto_ids']))
            if not ids:
                continue
            # select_for_update() dentro de la transacción atómica de esta
            # vista evita que dos pagos casi simultáneos sobre la misma
            # mensualidad pisen el abono uno del otro (mismo patrón que el
            # guard de doble envío en PagoCreateSerializer.validate).
            mensualidades_alumno = list(
                Mensualidad.objects.select_for_update()
                .filter(id__in=ids, alumno=a['alumno']).select_related('alumno')
            )
            for m in mensualidades_alumno:
                # Se resuelve el recargo ANTES de aplicar el abono, con la
                # fecha real de esta transacción (fecha_cobro) — nunca se
                # recalcula después ni depende de cuándo se generó la
                # mensualidad. Si esta mensualidad ya generó un recargo en un
                # abono anterior (LineaRecargoPago), no se vuelve a cobrar:
                # el recargo se cobra una sola vez por mensualidad, no una
                # vez por cada abono parcial que reciba.
                lineas_recargo_previas = list(
                    LineaRecargoPago.objects.select_for_update().filter(mensualidad_id=m.id)
                )
                resultado = resolver_recargo(m, fecha_cobro, lineas_cobradas=lineas_recargo_previas)
                recargo_aplicado = Decimal('0.00')
                if resultado and disponible_deuda_usd > 0:
                    # Los recargos ya devengados se atienden antes del capital.
                    # Solo se crea snapshot por lo realmente cobrado; la parte
                    # no cubierta continúa pendiente en resolver_recargo() y,
                    # si la regla es recurrente, se suma al próximo período.
                    recargo_aplicado = min(resultado['monto_usd'], disponible_deuda_usd)
                    if recargo_aplicado > 0:
                        recargos_por_mensualidad[m.id] = {
                            **resultado,
                            'monto_usd': recargo_aplicado,
                        }
                        deuda_cobrada_usd += recargo_aplicado
                        disponible_deuda_usd -= recargo_aplicado

                # Descuento por pago dentro de rango: mismo guard de "una vez
                # por mensualidad" que el recargo. A diferencia del recargo
                # (dinero EXTRA cobrado, nunca toca monto_pagado), el
                # descuento se acredita como un "abono fantasma" — el monto
                # perdonado (monto_descontado_usd) se suma a monto_pagado sin
                # haber sido cobrado en efectivo/transferencia, así
                # Mensualidad.monto_usd nunca cambia y todo cálculo de saldo
                # existente (mora.py, solvencia_reportes.py, etc.) sigue
                # funcionando sin tocarlo. Ver cobranza/descuentos.py.
                credito_descuento = Decimal('0.00')
                if not LineaDescuentoPago.objects.filter(mensualidad_id=m.id).exists():
                    resultado_descuento = resolver_descuento(m, fecha_cobro)
                    if resultado_descuento:
                        descuentos_por_mensualidad[m.id] = resultado_descuento
                        credito_descuento = resultado_descuento['monto_descontado_usd']

                saldo_actual = m.monto_usd - m.monto_pagado
                monto_a_abonar = montos_mensualidades.get(
                    str(m.id), montos_mensualidades.get(m.id, saldo_actual)
                )
                monto_a_abonar = Decimal(str(monto_a_abonar))
                if monto_a_abonar < 0:
                    monto_a_abonar = Decimal('0.00')

                # Nunca se permite que monto_pagado supere monto_usd, sin
                # importar lo que haya venido en el payload. Se conserva
                # además el abono exacto de ESTA operación para el recibo y
                # para una anulación posterior (AplicacionPago).
                abono_aplicado = min(monto_a_abonar, saldo_actual, disponible_deuda_usd)
                ajuste_aplicado = min(credito_descuento, saldo_actual - abono_aplicado)
                m.monto_pagado = min(m.monto_pagado + abono_aplicado + ajuste_aplicado, m.monto_usd)
                if m.monto_usd <= 0 or m.monto_pagado >= m.monto_usd:
                    # Fecha REAL en que se recibió el dinero (retroactiva si
                    # aplica), no la fecha en que se guarda esta fila — save()
                    # respeta este valor si ya viene seteado.
                    m.fecha_pago = fecha_cobro
                m.save()
                deuda_cobrada_usd += abono_aplicado
                disponible_deuda_usd -= abono_aplicado
                if abono_aplicado > 0 or ajuste_aplicado > 0:
                    registrar_aplicacion(pagos_creados[0], m, abono_aplicado, ajuste_aplicado)

            todas_mensualidades_qs |= Mensualidad.objects.filter(id__in=ids, alumno=a['alumno'])

        if todas_mensualidades_qs.exists():
            for pago in pagos_creados:
                pago.mensualidades_pagadas.set(todas_mensualidades_qs)

            # Snapshot inmutable del recargo cobrado (LineaRecargoPago), uno
            # por mensualidad que aplicó. DECISIÓN: cuando la operación se
            # divide en varios "pagos hermanos" (métodos mixtos, mismo
            # operacion_uuid), el M2M mensualidades_pagadas ya se enlaza
            # IGUAL a todos ellos (ver arriba) — para no duplicar el monto
            # del recargo en el desglose contable, la línea se asocia solo
            # al PRIMER pago creado de la operación (pagos_creados[0]), el
            # mismo que usa calcular_desglose_automatico/ComprobanteSerializer
            # como "pago principal" de la operación (ordenado por id).
            pago_principal = pagos_creados[0]
            LineaRecargoPago.objects.bulk_create([
                LineaRecargoPago(
                    pago=pago_principal,
                    mensualidad_id=mensualidad_id,
                    nombre=info['nombre'],
                    monto_usd=info['monto_usd'],
                    fecha_referencia=fecha_cobro.date() if hasattr(fecha_cobro, 'date') else fecha_cobro,
                    periodo_desde=info['periodos_cobrados'] + 1 if info['recurrente'] else None,
                    periodo_hasta=info['periodos_devengados'] if info['recurrente'] else None,
                )
                for mensualidad_id, info in recargos_por_mensualidad.items()
            ])
            # Snapshot inmutable del descuento otorgado (LineaDescuentoPago),
            # mismo criterio de "pago principal" que el recargo — evita
            # duplicar el monto del descuento en el desglose contable cuando
            # la operación se divide en varios pagos hermanos.
            LineaDescuentoPago.objects.bulk_create([
                LineaDescuentoPago(
                    pago=pago_principal,
                    mensualidad_id=mensualidad_id,
                    nombre=info['nombre'],
                    monto_descontado_usd=info['monto_descontado_usd'],
                )
                for mensualidad_id, info in descuentos_por_mensualidad.items()
            ])

            # Recalcular con el criterio canónico: pagar un mes no implica
            # solvencia si quedan meses anteriores impagos. Se recalcula por
            # cada alumno que tuvo mensualidades en esta operación.
            from .mora import sincronizar_estatus_alumno
            for a in alumnos_resueltos:
                if a['mensualidad_ids'] or a['mensualidad_adelanto_ids']:
                    sincronizar_estatus_alumno(a['alumno'])

            # Correo de "pago confirmado" al representante, con el recibo PDF
            # adjunto: UNO por operación. El recibo cubre la operación entera
            # (todas sus filas Pago y hermanos) y las mensualidades se enlazan
            # a todas las filas, así que avisar por cada fila mandaba el mismo
            # recibo repetido en pagos mixtos.
            # El pago ya quedó guardado en BD — si Celery/Redis está caído,
            # no debe fallar el registro del pago solo porque no se pudo
            # encolar el aviso (mismo patrón que portal/views.py, ver
            # PortalComprobantePagoDetailView.patch).
            # Se encola en on_commit: si la operación se revierte después
            # (p. ej. excedente inválido, más abajo), no sale el correo de un
            # pago que no existe.
            from notificaciones.tasks import task_notificar_pago_exitoso
            for pago in pagos_creados:
                mensualidad_ref = pago.mensualidades_pagadas.first()
                if mensualidad_ref:
                    def _encolar_correo(mensualidad_id=mensualidad_ref.id, pago_id=pago.id):
                        try:
                            task_notificar_pago_exitoso.delay(mensualidad_id, pago_id)
                        except Exception as exc:
                            logger.error(
                                'Pago #%s registrado pero falló el encolado de la notificación '
                                'al representante: %s', pago_id, exc
                            )
                    transaction.on_commit(_encolar_correo)
                    break

        montos_cuota_inscripcion = data.get('montos_cuota_inscripcion') or {}
        todas_cuotas_inscripcion_qs = CuotaInscripcion.objects.none()
        for a in alumnos_resueltos:
            if not a['cuota_inscripcion_ids']:
                continue
            # Instancia por instancia (no .update() masivo) para que save()
            # derive pagado/fecha_pago de monto_pagado — ver
            # CuotaInscripcion.save(). Sin monto explícito se paga el saldo
            # completo; el serializer ya rechazó abonos que excedan el saldo.
            for cuota in CuotaInscripcion.objects.select_for_update().filter(
                id__in=a['cuota_inscripcion_ids'], alumno=a['alumno']
            ):
                saldo = cuota.saldo
                abono = Decimal(str(montos_cuota_inscripcion.get(str(cuota.id), saldo)))
                abono_aplicado = min(max(Decimal('0.00'), abono), saldo, disponible_deuda_usd)
                cuota.monto_pagado = min(cuota.monto_pagado + abono_aplicado, cuota.monto_usd)
                cuota.save()
                deuda_cobrada_usd += abono_aplicado
                disponible_deuda_usd -= abono_aplicado
                if abono_aplicado > 0:
                    registrar_aplicacion(pagos_creados[0], cuota, abono_aplicado)
            todas_cuotas_inscripcion_qs |= CuotaInscripcion.objects.filter(
                id__in=a['cuota_inscripcion_ids'], alumno=a['alumno']
            )

        if todas_cuotas_inscripcion_qs.exists():
            for pago in pagos_creados:
                pago.cuotas_inscripcion_pagadas.set(todas_cuotas_inscripcion_qs)

        montos_cuota_solvencia = data.get('montos_cuota_solvencia') or {}
        todas_cuotas_solvencia_qs = CuotaSolvencia.objects.none()
        for a in alumnos_resueltos:
            if not a['cuota_solvencia_ids']:
                continue
            # Se guarda instancia por instancia (no bulk .update()) para que
            # save() derive `pagado`/`fecha_pago` a partir de monto_pagado —
            # ver CuotaSolvencia.save() en models.py.
            cuotas = CuotaSolvencia.objects.select_for_update().filter(
                id__in=a['cuota_solvencia_ids'], alumno=a['alumno']
            )
            for cuota in cuotas:
                # Abono parcial (mismo patrón que CuotaProyectoInversion más
                # abajo): si no viene un monto explícito para esta cuota, se
                # asume que se paga el saldo completo (compatibilidad con el
                # flujo sin abono). PagoCreateSerializer.validate ya rechazó
                # cualquier monto que exceda el saldo pendiente.
                saldo = cuota.monto_usd - cuota.monto_pagado
                abono = Decimal(str(montos_cuota_solvencia.get(str(cuota.id), saldo)))
                abono_aplicado = min(max(Decimal('0.00'), abono), saldo, disponible_deuda_usd)
                cuota.monto_pagado = min(cuota.monto_pagado + abono_aplicado, cuota.monto_usd)
                cuota.save()
                deuda_cobrada_usd += abono_aplicado
                disponible_deuda_usd -= abono_aplicado
                if abono_aplicado > 0:
                    registrar_aplicacion(pagos_creados[0], cuota, abono_aplicado)
            todas_cuotas_solvencia_qs |= CuotaSolvencia.objects.filter(
                id__in=a['cuota_solvencia_ids'], alumno=a['alumno']
            )

        if todas_cuotas_solvencia_qs.exists():
            for pago in pagos_creados:
                pago.cuotas_solvencia_pagadas.set(todas_cuotas_solvencia_qs)

        # Proyecto de Inversión: cuota por REPRESENTANTE, no por alumno (todos
        # los alumnos de la operación comparten representante, validado en el
        # serializer). El pago se registra contra el alumno titular, pero la
        # cuota que se salda pertenece al representante.
        numero_solvencia = None
        if proyecto_inversion_ids:
            montos_proyecto_inversion = data.get('montos_proyecto_inversion') or {}
            cuotas_proyecto = CuotaProyectoInversion.objects.select_for_update().filter(
                id__in=proyecto_inversion_ids, representante=alumno_titular.representante
            )
            for cuota in cuotas_proyecto:
                saldo = cuota.monto_usd - cuota.monto_pagado
                abono = Decimal(str(montos_proyecto_inversion.get(str(cuota.id), saldo)))
                abono_aplicado = min(max(Decimal('0.00'), abono), saldo, disponible_deuda_usd)
                cuota.monto_pagado = min(cuota.monto_pagado + abono_aplicado, cuota.monto_usd)
                # pagado/fecha_pago se derivan solos en CuotaProyectoInversion.save().
                cuota.save()
                deuda_cobrada_usd += abono_aplicado
                disponible_deuda_usd -= abono_aplicado
                if abono_aplicado > 0:
                    registrar_aplicacion(pagos_creados[0], cuota, abono_aplicado)

            for pago in pagos_creados:
                pago.proyectos_inversion_pagados.set(
                    CuotaProyectoInversion.objects.filter(id__in=proyecto_inversion_ids, representante=alumno_titular.representante)
                )

            # Al completar el proyecto de inversión, si el representante ya no
            # tiene deuda pendiente (inscripción + sin mora), se emite (o se
            # confirma) su número de solvencia, ligado a esta factura.
            # La emisión corre en su propio savepoint (transaction.atomic en
            # solvencia.py): si falla, el pago NO debe perderse — antes un
            # IntegrityError de numeración devolvía 500 y deshacía toda la
            # operación. Se registra el error y la solvencia puede emitirse
            # después (manual o en el próximo pago).
            try:
                solvencia = generar_o_verificar_solvencia(
                    alumno_titular.representante, pago=pagos_creados[-1]
                )
            except Exception:
                logger.exception(
                    'Pago registrado pero falló la emisión de la solvencia del representante #%s',
                    alumno_titular.representante_id,
                )
                solvencia = None
            if solvencia:
                numero_solvencia = solvencia.numero

        # --- Conciliación obligatoria de la operación ---
        # Pago (dinero/recibo) y AplicacionPago (deuda realmente abonada) son
        # libros distintos. Antes no se conciliaban: podía emitirse un recibo
        # por 35 USD aunque solo 20 USD hubieran quedado aplicados a la cuota,
        # que por eso seguía apareciendo pendiente. También era posible el
        # descuadre inverso. Para toda operación con deudas estructuradas se
        # exige ahora la identidad:
        #
        #   recibido - vuelto = deuda aplicada (incluye recargos) + excedente
        #
        # Si falla, la excepción revierte TODO el atomic antes del on_commit
        # de recibos/notificaciones/comprobante del portal.
        hay_deudas_estructuradas = bool(
            todas_mensualidades_qs.exists()
            or todas_cuotas_inscripcion_qs.exists()
            or todas_cuotas_solvencia_qs.exists()
            or proyecto_inversion_ids
        )
        if hay_deudas_estructuradas:
            from rest_framework.exceptions import ValidationError as DRFValidationError

            pagado_usd = sum((p.monto_usd for p in pagos_creados), Decimal('0.00'))
            vuelto_en_usd = max(
                vuelto_usd,
                (vuelto_ves / tasa_valor).quantize(Decimal('0.01')) if tasa_valor else Decimal('0.00'),
            )
            excedente_en_usd = max(
                excedente_usd,
                (excedente_ves / tasa_valor).quantize(Decimal('0.01')) if tasa_valor else Decimal('0.00'),
            )
            neto_recibido_usd = pagado_usd - vuelto_en_usd
            destino_usd = deuda_cobrada_usd + excedente_en_usd
            diferencia_usd = neto_recibido_usd - destino_usd
            tolerancia = Decimal('0.01') + Decimal('0.005') * len(pagos_creados)

            if abs(diferencia_usd) > tolerancia:
                raise DRFValidationError({
                    'pagos': (
                        "El pago no cuadra con las deudas seleccionadas: "
                        f"se recibieron {neto_recibido_usd:.2f} USD netos, pero "
                        f"se aplicaron {deuda_cobrada_usd:.2f} USD y se declaró "
                        f"un excedente de {excedente_en_usd:.2f} USD "
                        f"(diferencia: {diferencia_usd:+.2f} USD). "
                        "Actualice la cotización y revise los montos antes de confirmar."
                    ),
                    'conciliacion': {
                        'recibido_neto_usd': str(neto_recibido_usd),
                        'aplicado_deuda_usd': str(deuda_cobrada_usd),
                        'excedente_usd': str(excedente_en_usd),
                        'diferencia_usd': str(diferencia_usd),
                    },
                })

        if comprobante_portal is not None:
            from portal.services import aprobar_comprobante_en_caja, notificar_comprobante_resuelto
            aprobar_comprobante_en_caja(comprobante_portal, pagos_creados, request.user)
            # Aviso de bandeja + push al representante, fuera del atomic y
            # best-effort. El correo es el de caja de siempre (arriba): no se
            # manda otro.
            transaction.on_commit(lambda: notificar_comprobante_resuelto(comprobante_portal))

        LogAuditoria.objects.create(
            usuario=request.user,
            accion="REGISTRO_PAGO",
            modulo="COBRANZA",
            detalles={
                "alumno_id":                     alumno_titular.id,
                "nombre":                        f"{alumno_titular.nombre} {alumno_titular.apellido}",
                "alumnos": [
                    {
                        "alumno_id":                      a['alumno'].id,
                        "nombre":                         f"{a['alumno'].nombre} {a['alumno'].apellido}",
                        "mensualidades_pagadas":          a['mensualidad_ids'],
                        "mensualidades_adelanto_pagadas": a['mensualidad_adelanto_ids'],
                        "cuotas_inscripcion_pagadas":     a['cuota_inscripcion_ids'],
                        "cuotas_solvencia_pagadas":       a['cuota_solvencia_ids'],
                    }
                    for a in alumnos_resueltos
                ],
                "total_pagos":                   len(pagos_creados),
                "concepto":                      concepto,
                "proyectos_inversion_pagados":   proyecto_inversion_ids,
                "numero_solvencia_generado":     numero_solvencia,
                "comprobante_portal_id":         comprobante_portal.id if comprobante_portal else None,
                "excedente_usd":                 str(excedente_usd),
                "excedente_ves":                 str(excedente_ves),
            }
        )

        respuesta = {
            'pagos': PagoSerializer(pagos_creados, many=True).data,
            'numero_solvencia': numero_solvencia,
        }
        if comprobante_portal is not None:
            respuesta['comprobante_portal_id'] = comprobante_portal.id
        return Response(respuesta, status=status.HTTP_201_CREATED)


# ──────────────────────────────────────────────────────────────────────────────
# RECIBO PDF
# ──────────────────────────────────────────────────────────────────────────────

def _respuesta_recibo_pdf(pago, as_attachment=False):
    """FileResponse con el recibo de cobranza (motor único, recibo_cobranza.py)."""
    try:
        pdf_buffer = generar_pdf_recibo(pago)
    except Exception as e:
        logger.error(f"Error generando PDF de recibo {pago.id}: {e}")
        return Response(
            {"error": "No se pudo generar el recibo PDF."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    return FileResponse(
        pdf_buffer,
        as_attachment=as_attachment,
        filename=nombre_archivo_recibo(pago),
        content_type='application/pdf'
    )


class ReciboView(APIView):
    """GET /api/cobranza/recibo/<pago_id>/ — recibo de cobranza en PDF (panel)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pago_id):
        try:
            pago = filtrar_por_sede(request.user, Pago.objects.all(), campo='sede').get(id=pago_id)
        except Pago.DoesNotExist:
            return Response({"error": "Pago no encontrado."}, status=status.HTTP_404_NOT_FOUND)
        return _respuesta_recibo_pdf(pago)


class ReciboPublicoView(APIView):
    """
    GET /api/cobranza/recibo/publico/<token>/ — el recibo que se comparte por
    WhatsApp. Sin sesión: el representante lo abre desde el enlace del mensaje.
    El token está firmado y vence a los DIAS_VIGENCIA_ENLACE días; un token
    alterado, vencido o de un pago anulado responde 404 sin dar detalles.
    """
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request, token):
        pago_id = leer_enlace_recibo(token)
        pago = Pago.objects.filter(id=pago_id).exclude(estatus='anulado').first() if pago_id else None
        if pago is None:
            return Response({"error": "El enlace no es válido o ya venció."}, status=status.HTTP_404_NOT_FOUND)
        return _respuesta_recibo_pdf(pago)


class ReciboWhatsAppView(APIView):
    """
    POST /api/cobranza/recibo/<pago_id>/whatsapp/ — prepara el envío manual
    del recibo por WhatsApp Web (mismo patrón que el cobro por WhatsApp:
    el panel abre wa.me con el mensaje). WhatsApp Web no permite adjuntar
    archivos desde un enlace, así que el mensaje lleva el enlace firmado al
    PDF. Registra el envío en el historial de notificaciones.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request, pago_id):
        from django.urls import reverse
        from notificaciones.models import NotificacionLog
        from notificaciones.services import _config_colegio, _normalizar_telefono

        try:
            pago = filtrar_por_sede(request.user, Pago.objects.select_related(
                'alumno', 'alumno__representante'
            ), campo='sede').get(id=pago_id)
        except Pago.DoesNotExist:
            return Response({"error": "Pago no encontrado."}, status=status.HTTP_404_NOT_FOUND)
        if pago.estatus == 'anulado':
            return Response({"error": "El pago está anulado."}, status=status.HTTP_400_BAD_REQUEST)

        rep = pago.alumno.representante
        telefono = _normalizar_telefono(getattr(rep, 'telefono', ''))
        if not telefono:
            return Response(
                {"error": "El representante no tiene un teléfono válido registrado."},
                status=status.HTTP_400_BAD_REQUEST
            )

        enlace = request.build_absolute_uri(
            reverse('recibo-publico', args=[firmar_enlace_recibo(pago)])
        )
        nro = numero_recibo(pago)
        mensaje = (
            f"*{_config_colegio()['nombre_colegio']}*\n\n"
            f"Hola {rep.nombre}, le enviamos el recibo de pago N° {nro}.\n\n"
            f"Descárguelo aquí: {enlace}\n\n"
            f"El enlace vence en {DIAS_VIGENCIA_ENLACE} días. También puede descargarlo "
            f"desde el portal de representantes."
        )
        NotificacionLog.objects.create(
            canal='whatsapp', tipo='pago_exitoso', modo='manual', estado='enviado',
            destinatario=telefono, mensaje=mensaje[:500],
            representante_cedula=rep.cedula,
            alumno_nombre=f"{pago.alumno.nombre} {pago.alumno.apellido}",
            proveedor='wa.me',
        )
        return Response({
            'telefono': telefono,
            'mensaje': mensaje,
            'url': f"https://wa.me/{telefono.lstrip('+')}?text={quote(mensaje)}",
        })


# ──────────────────────────────────────────────────────────────────────────────
# AUDITORÍA DIARIA (resumen del día para Reportes/Auditoria)
# ──────────────────────────────────────────────────────────────────────────────

class AuditoriaDiariaView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from datetime import date, datetime
        from django.db.models import Sum, Count

        fi_str = request.query_params.get('fecha_inicio')
        ff_str = request.query_params.get('fecha_fin')
        try:
            fi = datetime.strptime(fi_str, '%Y-%m-%d').date() if fi_str else date.today()
            ff = datetime.strptime(ff_str, '%Y-%m-%d').date() if ff_str else date.today()
        except ValueError:
            return Response({"error": "Formato de fecha inválido. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        if fi > ff:
            return Response({"error": "fecha_inicio no puede ser posterior a fecha_fin."}, status=status.HTTP_400_BAD_REQUEST)

        pagos_hoy = filtrar_por_sede(request.user, Pago.objects.filter(
            fecha_pago__date__gte=fi,
            fecha_pago__date__lte=ff,
            estatus='completado'
        ), campo='sede')

        def _usd(metodo):
            return pagos_hoy.filter(metodo_pago=metodo).aggregate(t=Sum('monto_usd'))['t'] or Decimal('0')

        def _ves(metodo):
            return pagos_hoy.filter(metodo_pago=metodo).aggregate(t=Sum('monto_ves'))['t'] or Decimal('0')

        efectivo_usd          = _usd('efectivo')
        zelle_usd             = _usd('zelle')
        transf_bancaria_ves   = _ves('transferencia')
        pago_movil_ves        = _ves('pago_movil')
        punto_venta_ves       = _ves('punto_de_venta')
        efectivo_bolivares_ves = _ves('efectivo_ves')

        total_usd         = efectivo_usd + zelle_usd
        transferencia_ves = transf_bancaria_ves + pago_movil_ves + punto_venta_ves + efectivo_bolivares_ves
        total_ves         = pagos_hoy.aggregate(t=Sum('monto_ves'))['t'] or Decimal('0')
        conteo            = pagos_hoy.aggregate(c=Count('id'))['c'] or 0

        return Response({
            'total_usd':              total_usd,
            'total_ves':              total_ves,
            'efectivo_usd':           efectivo_usd,
            'zelle_usd':              zelle_usd,
            'transferencia_ves':      transferencia_ves,
            'transf_bancaria_ves':    transf_bancaria_ves,
            'pago_movil_ves':         pago_movil_ves,
            'punto_venta_ves':        punto_venta_ves,
            'efectivo_bolivares_ves': efectivo_bolivares_ves,
            'conteo_pagos':           conteo,
        })


# ──────────────────────────────────────────────────────────────────────────────
# HISTÓRICO MENSUAL (desglose día a día)
# ──────────────────────────────────────────────────────────────────────────────

class HistoricoMensualView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        import calendar
        from datetime import date
        from django.db.models import Sum, Count, Case, When, DecimalField
        from django.db.models.functions import TruncDate

        try:
            today = date.today()
            year  = int(request.query_params.get('year',  today.year))
            month = int(request.query_params.get('month', today.month))
            if not (1 <= month <= 12):
                raise ValueError
        except (ValueError, TypeError):
            return Response({"error": "Parámetros inválidos. Envíe year y month como enteros."}, status=400)

        _, last_day = calendar.monthrange(year, month)
        fi = date(year, month, 1)
        ff = date(year, month, last_day)

        rows = (
            filtrar_por_sede(
                request.user,
                Pago.objects.filter(fecha_pago__date__gte=fi, fecha_pago__date__lte=ff, estatus='completado'),
                campo='sede',
            )
            .annotate(dia=TruncDate('fecha_pago'))
            .values('dia')
            .annotate(
                total_usd=Sum(
                    Case(When(metodo_pago__in=['efectivo', 'zelle'], then='monto_usd'),
                         default=Decimal('0'), output_field=DecimalField())
                ),
                efectivo_usd=Sum(
                    Case(When(metodo_pago='efectivo', then='monto_usd'),
                         default=Decimal('0'), output_field=DecimalField())
                ),
                transferencia_ves=Sum(
                    Case(When(metodo_pago__in=['transferencia', 'pago_movil', 'punto_de_venta', 'efectivo_ves'], then='monto_ves'),
                         default=Decimal('0'), output_field=DecimalField())
                ),
                conteo_pagos=Count('id'),
            )
            .order_by('dia')
        )

        dias = [
            {
                'fecha':             str(r['dia']),
                'total_usd':         str(r['total_usd']         or 0),
                'efectivo_usd':      str(r['efectivo_usd']      or 0),
                'transferencia_ves': str(r['transferencia_ves'] or 0),
                'conteo_pagos':      r['conteo_pagos'] or 0,
            }
            for r in rows
        ]

        return Response({'year': year, 'month': month, 'dias': dias})


# ──────────────────────────────────────────────────────────────────────────────
# EXPORTAR AUDITORÍA A EXCEL
# ──────────────────────────────────────────────────────────────────────────────

class ExportarAuditoriaExcelView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]

    def get(self, request):
        from datetime import date, datetime
        from .exports import ExcelExporter

        fi_str = request.query_params.get('fecha_inicio')
        ff_str = request.query_params.get('fecha_fin')
        try:
            fi = datetime.strptime(fi_str, '%Y-%m-%d').date() if fi_str else date.today()
            ff = datetime.strptime(ff_str, '%Y-%m-%d').date() if ff_str else date.today()
        except ValueError:
            return Response({"error": "Formato inválido. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

        from .services import alumnos_de_pago

        pagos = filtrar_por_sede(request.user, Pago.objects.filter(
            fecha_pago__date__gte=fi,
            fecha_pago__date__lte=ff,
        ), campo='sede').select_related('alumno', 'banco_receptor', 'usuario_receptor').prefetch_related(
            'mensualidades_pagadas__alumno',
            'cuotas_inscripcion_pagadas__alumno',
            'cuotas_solvencia_pagadas__alumno',
        ).order_by('-fecha_pago')

        # Un pago puede cubrir a varios hermanos en la misma transacción
        # (Pago.alumno solo guarda al "titular"): se listan todos los alumnos
        # realmente involucrados para no dar la impresión de que a los demás
        # no se les cobró (ver cobranza/services.py::alumnos_de_pago).
        columns = [
            ('Fecha',          lambda x: x.fecha_pago.strftime('%d/%m/%Y %H:%M')),
            ('Alumno',         lambda x: ', '.join(f"{a.nombre} {a.apellido}" for a in alumnos_de_pago(x))),
            ('Cédula Escolar', lambda x: ', '.join((a.cedula_escolar or '') for a in alumnos_de_pago(x))),
            ('Concepto',       lambda x: x.get_concepto_display()),
            ('Método',         lambda x: x.get_metodo_pago_display()),
            ('Monto USD',      'monto_usd'),
            ('Monto VES',      'monto_ves'),
            ('Tasa BCV',       'tasa_aplicada'),
            ('Banco',          lambda x: x.banco_receptor.nombre if x.banco_receptor else ''),
            ('Referencia',     'referencia'),
            ('Cajero',         lambda x: x.usuario_receptor.username if x.usuario_receptor else ''),
        ]

        return ExcelExporter.export(pagos, columns, f"auditoria_{fi}_{ff}")


# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURACIÓN DE COBRANZA (monto por defecto de mensualidades)
# ──────────────────────────────────────────────────────────────────────────────

class MetasBancoView(APIView):
    """Configuración de metas: reservada a dirección, sistemas y administración."""
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]

    def get(self, request):
        metas = MetaBanco.objects.select_related('banco').all()
        return Response(MetaBancoSerializer(metas, many=True).data)

    def post(self, request):
        serializer = MetaBancoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(MetaBancoSerializer(serializer.save()).data, status=status.HTTP_201_CREATED)


class MetaBancoDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]

    def patch(self, request, meta_id):
        meta = get_object_or_404(MetaBanco, pk=meta_id)
        serializer = MetaBancoSerializer(meta, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(MetaBancoSerializer(serializer.save()).data)

    def delete(self, request, meta_id):
        get_object_or_404(MetaBanco, pk=meta_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MetaBancoConfiguracionView(APIView):
    """Interruptor global persistido en ParametroGlobal de Cobranza."""
    permission_classes = [permissions.IsAuthenticated]

    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [permissions.IsAuthenticated(), IsSystemAdminOrDirector()]
        return [permissions.IsAuthenticated(), EsPersonalCobranza()]

    def get(self, request):
        return Response({'habilitada': _meta_banco_habilitada()})

    def patch(self, request):
        habilitada = request.data.get('habilitada')
        if not isinstance(habilitada, bool):
            return Response({'habilitada': 'Debe ser un valor booleano.'}, status=status.HTTP_400_BAD_REQUEST)
        ParametroGlobal.objects.update_or_create(
            clave=META_BANCO_HABILITADA,
            defaults={
                'valor': str(habilitada).lower(),
                'descripcion': 'Activa el seguimiento de metas de banco para Cobranza.',
            },
        )
        return Response({'habilitada': habilitada})


class ProgresoMetaBancoView(APIView):
    """Avance de la combinación elegida durante el registro de pagos."""
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request):
        try:
            banco_id = int(request.query_params.get('banco', ''))
        except (TypeError, ValueError):
            return Response({'detail': 'Indique un banco válido.'}, status=status.HTTP_400_BAD_REQUEST)
        metodo = request.query_params.get('metodo', '')
        if metodo not in dict(Pago.METODOS):
            return Response({'detail': 'Indique un método de pago válido.'}, status=status.HTTP_400_BAD_REQUEST)
        fecha = timezone.localdate()
        fecha_raw = request.query_params.get('fecha')
        if fecha_raw:
            try:
                fecha = date.fromisoformat(fecha_raw)
            except ValueError:
                return Response({'detail': 'La fecha debe usar el formato AAAA-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        conceptos = [c.strip() for c in request.query_params.get('conceptos', '').split(',') if c.strip()]
        invalidos = set(conceptos) - set(dict(Pago.CONCEPTOS))
        if invalidos:
            return Response({'detail': 'Conceptos inválidos.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_progreso_meta_banco(banco_id, metodo, fecha, conceptos or None))

class ConfiguracionCobranzaView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        param_mens = ParametroGlobal.objects.filter(clave="MONTO_MENSUALIDAD_DEFECTO").first()
        param_insc = ParametroGlobal.objects.filter(clave="MONTO_INSCRIPCION_DEFECTO").first()
        param_proyecto = ParametroGlobal.objects.filter(clave="MONTO_PROYECTO_INVERSION_DEFECTO").first()
        return Response({
            'monto_defecto': param_mens.valor if param_mens else '35.00',
            'monto_inscripcion': param_insc.valor if param_insc else '50.00',
            'monto_proyecto_inversion': param_proyecto.valor if param_proyecto else '0.00',
        })

    @transaction.atomic
    def post(self, request):
        monto = request.data.get('monto_defecto')
        monto_insc = request.data.get('monto_inscripcion')
        monto_proyecto = request.data.get('monto_proyecto_inversion')
        dry_run = bool(request.data.get('dry_run', False))
        response_data = {}
        preview = {}
        resultado = {}

        # Guardar el ParametroGlobal es el mismo de siempre (incluso en
        # dry_run: la vista solo previsualiza el efecto de la PROPAGACIÓN,
        # no la del guardado del parámetro). La propagación a las cuotas YA
        # GENERADAS (antes faltaba por completo para mensualidad, y era un
        # .update() bulk sin distinguir overrides para inscripción/proyecto)
        # ahora pasa por el único punto de verdad propagar_monto_global()
        # (cobranza/services.py), que respeta monto_personalizado=True y,
        # para mensualidad, excluye las vencidas.
        if monto is not None:
            ParametroGlobal.objects.update_or_create(
                clave="MONTO_MENSUALIDAD_DEFECTO",
                defaults={'valor': str(monto), 'descripcion': 'Monto base mensualidad por defecto'}
            )
            response_data['monto_defecto'] = monto
            resultado_mensualidad = propagar_monto_global(
                'MONTO_MENSUALIDAD_DEFECTO', monto, usuario=request.user, dry_run=dry_run,
            )
            preview['mensualidad'] = resultado_mensualidad
            resultado['mensualidad'] = resultado_mensualidad

        if monto_insc is not None:
            ParametroGlobal.objects.update_or_create(
                clave="MONTO_INSCRIPCION_DEFECTO",
                defaults={'valor': str(monto_insc), 'descripcion': 'Monto base cuota de inscripción por defecto'}
            )
            response_data['monto_inscripcion'] = monto_insc
            resultado_inscripcion = propagar_monto_global(
                'MONTO_INSCRIPCION_DEFECTO', monto_insc, usuario=request.user, dry_run=dry_run,
            )
            preview['inscripcion'] = resultado_inscripcion
            resultado['inscripcion'] = resultado_inscripcion

        if monto_proyecto is not None:
            ParametroGlobal.objects.update_or_create(
                clave="MONTO_PROYECTO_INVERSION_DEFECTO",
                defaults={'valor': str(monto_proyecto), 'descripcion': 'Monto base Proyecto de Inversión por defecto (por representante)'}
            )
            response_data['monto_proyecto_inversion'] = monto_proyecto
            resultado_proyecto = propagar_monto_global(
                'MONTO_PROYECTO_INVERSION_DEFECTO', monto_proyecto, usuario=request.user, dry_run=dry_run,
            )
            preview['proyecto_inversion'] = resultado_proyecto
            resultado['proyecto_inversion'] = resultado_proyecto

        if dry_run:
            return Response({'preview': preview})

        response_data['resultado'] = resultado
        return Response(response_data)


# ──────────────────────────────────────────────────────────────────────────────
# TIPOS DE CARGO ESPECIAL (generalización dinámica de "Proyecto de Inversión")
# ──────────────────────────────────────────────────────────────────────────────

class TipoCargoEspecialListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TipoCargoEspecialSerializer
    queryset = TipoCargoEspecial.objects.all()


class TipoCargoEspecialDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TipoCargoEspecialSerializer
    queryset = TipoCargoEspecial.objects.all()


# ──────────────────────────────────────────────────────────────────────────────
# CRUD de reglas de recargo por pago tardío (cobranza/recargos.py)
# ──────────────────────────────────────────────────────────────────────────────

class ReglaRecargoPagoViewSet(viewsets.ModelViewSet):
    """CRUD de ReglaRecargoPago. Solo director/administrador/sistemas
    configuran esta regla — el cálculo real lo hace resolver_recargo()."""
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]
    serializer_class = ReglaRecargoPagoSerializer
    queryset = ReglaRecargoPago.objects.all()

    def perform_create(self, serializer):
        serializer.save(creada_por=self.request.user)


# ──────────────────────────────────────────────────────────────────────────────
# ACTUALIZACIÓN MASIVA DE MONTOS DE MENSUALIDADES
# ──────────────────────────────────────────────────────────────────────────────

class MensualidadesAlumnoView(APIView):
    """
    Devuelve las mensualidades pendientes de un alumno buscando directamente
    por su ID, igual que CuotaInscripcionAlumnoView: BuscarAlumnoCobranzaView
    depende de cedula_escolar y falla silenciosamente (devuelve lista vacía,
    sin error) cuando ese campo no está cargado.

    Replica también el auto-generado de meses pendientes del año escolar
    activo que hace BuscarAlumnoCobranzaView._alumno_data — si no se hace
    aquí, un alumno cuyo representante nunca fue buscado por cédula se queda
    sin mensualidades creadas y este endpoint (y el modal de Ajustar
    Mensualidades) lo muestra como si no tuviera nada pendiente.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request, alumno_id):
        from datetime import date as _date
        from secretaria.models import Alumno
        from .services import generar_mensualidades, meses_ano_escolar, rango_ano_escolar

        try:
            alumno = filtrar_por_sede(
                request.user, Alumno.objects.filter(activo=True), campo='sede'
            ).get(id=alumno_id)
        except Alumno.DoesNotExist:
            return Response({"error": "Alumno no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        if alumno.estatus_financiero != 'becado':
            hoy = _date.today()
            rango = rango_ano_escolar()
            if rango:
                fecha_inicio, fecha_fin = rango
                meses_pendientes = [
                    (m, a) for (m, a) in meses_ano_escolar(fecha_inicio, fecha_fin)
                    if (a, m) >= (hoy.year, hoy.month)
                ]
                generar_mensualidades([alumno], meses_pendientes)

        mensualidades = list(
            Mensualidad.objects.filter(alumno=alumno, pagado=False)
            .values(
                'id', 'mes', 'anio', 'monto_usd', 'monto_pagado',
                'monto_original_usd', 'porcentaje_beca_aplicado', 'monto_personalizado',
            )
            .order_by('anio', 'mes')
        )
        for m in mensualidades:
            m['mes'] = MES_NOMBRES.get(m['mes'], str(m['mes']))
            m['monto_usd'] = str(m['monto_usd'])
            m['monto_pagado'] = str(m['monto_pagado'])
            m['saldo'] = str(Decimal(m['monto_usd']) - Decimal(m['monto_pagado']))
            if m['monto_original_usd'] is not None:
                m['monto_original_usd'] = str(m['monto_original_usd'])

        total_deuda = sum((Decimal(m['saldo']) for m in mensualidades), Decimal('0.00'))
        return Response({
            'mensualidades_pendientes': mensualidades,
            'monto_total_deuda': str(total_deuda),
        })


class ActualizarMensualidadesView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    @transaction.atomic
    def patch(self, request):
        items = request.data.get('mensualidades', [])
        if not items:
            return Response(
                {"error": "No se enviaron mensualidades para actualizar."},
                status=status.HTTP_400_BAD_REQUEST
            )

        mensualidades_permitidas = filtrar_por_sede(
            request.user, Mensualidad.objects.all(), campo='alumno__sede'
        )

        # Se valida todo el lote antes de guardar: devolver un 400 a mitad del
        # bucle no revierte @transaction.atomic. Un monto en 0 haría que save()
        # marque la fila como pagada sin ningún pago, y ya no se listaría en
        # este mismo modal para poder revertirla.
        for item in items:
            monto = item.get('monto_usd')
            if item.get('id') and monto is not None:
                try:
                    monto_valido = Decimal(str(monto))
                    monto_valido = monto_valido.is_finite() and monto_valido > 0
                except InvalidOperation:
                    monto_valido = False
                if not monto_valido:
                    return Response(
                        {"error": "El monto de cada mensualidad debe ser mayor a 0."},
                        status=status.HTTP_400_BAD_REQUEST
                    )

        actualizadas = 0
        for item in items:
            mensualidad_id = item.get('id')
            monto = item.get('monto_usd')
            if mensualidad_id and monto is not None:
                # monto_personalizado=True marca esta fila como override manual:
                # propagar_monto_global() (cobranza/services.py) la excluye de
                # cualquier sincronización futura con el monto por defecto.
                mensualidad = mensualidades_permitidas.filter(id=mensualidad_id).first()
                if mensualidad is None:
                    continue
                monto_nuevo = Decimal(str(monto))
                # Un .update() directo dejaba `pagado=True` con monto_pagado menor
                # al nuevo monto (la deuda restante nunca aparecía), y un save()
                # ingenuo lo "sanaba" subiendo monto_pagado al total (Mensualidad.
                # save() lo interpreta como pago completo). Se fija el abono real
                # y se deja que save() derive pagado: si el monto sube, queda saldo.
                if mensualidad.pagado and mensualidad.monto_pagado <= 0:
                    # Fila legada: marcada pagada sin abono registrado.
                    mensualidad.monto_pagado = mensualidad.monto_usd
                mensualidad.monto_usd = monto_nuevo
                mensualidad.monto_personalizado = True
                mensualidad.pagado = mensualidad.monto_pagado >= monto_nuevo
                mensualidad.save()
                actualizadas += 1

        return Response({'actualizadas': actualizadas})


# ──────────────────────────────────────────────────────────────────────────────
# ACTUALIZACIÓN DE MONTO DE CUOTA(S) DE INSCRIPCIÓN (ajuste por alumno)
# ──────────────────────────────────────────────────────────────────────────────

class CuotaInscripcionAlumnoView(APIView):
    """
    Devuelve las cuotas de inscripción pendientes de un alumno buscando
    directamente por su ID (a diferencia de BuscarAlumnoCobranzaView, que
    depende de cedula_escolar y falla silenciosamente cuando ese campo está
    vacío, algo común en alumnos recién registrados).
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request, alumno_id):
        from secretaria.models import Alumno

        try:
            alumno = filtrar_por_sede(
                request.user, Alumno.objects.filter(activo=True), campo='sede'
            ).get(id=alumno_id)
        except Alumno.DoesNotExist:
            return Response({"error": "Alumno no encontrado."}, status=status.HTTP_404_NOT_FOUND)

        cuotas = [
            {**c, 'saldo': c['monto_usd'] - c['monto_pagado']}
            for c in CuotaInscripcion.objects.filter(alumno=alumno, pagado=False)
            .values('id', 'periodo_escolar', 'monto_usd', 'monto_pagado')
            .order_by('-periodo_escolar')
        ]
        return Response({'cuotas_inscripcion_pendientes': cuotas})


class ActualizarCuotaInscripcionView(APIView):
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    @transaction.atomic
    def patch(self, request):
        items = request.data.get('cuotas', [])
        if not items:
            return Response(
                {"error": "No se enviaron cuotas de inscripción para actualizar."},
                status=status.HTTP_400_BAD_REQUEST
            )

        cuotas_permitidas = filtrar_por_sede(
            request.user, CuotaInscripcion.objects.all(), campo='alumno__sede'
        )

        actualizadas = 0
        for item in items:
            cuota_id = item.get('id')
            monto = item.get('monto_usd')
            if cuota_id and monto is not None:
                # save() (no .update()) para que pagado se re-derive si el
                # nuevo monto queda por debajo/encima de lo ya abonado.
                cuota = cuotas_permitidas.filter(id=cuota_id).first()
                if cuota:
                    cuota.monto_usd = Decimal(str(monto))
                    cuota.save()
                    actualizadas += 1

        return Response({'actualizadas': actualizadas})


# ──────────────────────────────────────────────────────────────────────────────
# ADMINISTRACIÓN DE BANCOS (CRUD)
# ──────────────────────────────────────────────────────────────────────────────

class BancosAdminView(APIView):
    """Lista todos los bancos (activos e inactivos) y permite crear nuevos."""
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]

    def get(self, request):
        bancos = BancoInstitucional.objects.all().order_by('nombre')
        serializer = BancoInstitucionalSerializer(bancos, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = BancoInstitucionalSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class BancoDetailView(APIView):
    """Recupera, actualiza o elimina un banco específico."""
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]

    def _get_banco(self, pk):
        from django.shortcuts import get_object_or_404
        return get_object_or_404(BancoInstitucional, pk=pk)

    def get(self, request, pk):
        banco = self._get_banco(pk)
        serializer = BancoInstitucionalSerializer(banco)
        return Response(serializer.data)

    def patch(self, request, pk):
        banco = self._get_banco(pk)
        serializer = BancoInstitucionalSerializer(banco, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        banco = self._get_banco(pk)
        tiene_ref = (
            Pago.objects.filter(banco_receptor=banco).exists() or
            TransferenciaInterna.objects.filter(
                Q(banco_origen=banco) | Q(banco_destino=banco)
            ).exists()
        )
        if tiene_ref:
            banco.activo = False
            banco.save(update_fields=['activo'])
            return Response(
                {"detail": "Banco desactivado. Tiene registros asociados y no puede eliminarse permanentemente.",
                 "accion": "desactivado"},
                status=status.HTTP_200_OK
            )
        banco.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ──────────────────────────────────────────────────────────────────────────────
# CONSULTA DE COMPROBANTES / FACTURAS
# ──────────────────────────────────────────────────────────────────────────────

class ConsultaComprobantesView(APIView):
    """
    Módulo de consulta de comprobantes de pago con filtros y paginación.
    Soporta búsqueda por factura_id, alumno, cédula, fechas, método, concepto y estatus.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from datetime import datetime

        qs = filtrar_por_sede(request.user, Pago.objects.select_related(
            'alumno', 'alumno__representante', 'usuario_receptor', 'banco_receptor'
        ).order_by('-fecha_pago'), campo='sede')

        factura_id = request.query_params.get('factura_id', '').strip()
        if factura_id:
            qs = qs.filter(factura_id__icontains=factura_id)

        cedula = request.query_params.get('cedula', '').strip()
        if cedula:
            qs = qs.filter(alumno__cedula_escolar__icontains=cedula)

        alumno_nombre = request.query_params.get('alumno_nombre', '').strip()
        if alumno_nombre:
            qs = filtrar_busqueda(qs, alumno_nombre, ['alumno__nombre', 'alumno__apellido'])

        fi_str = request.query_params.get('fecha_inicio', '').strip()
        ff_str = request.query_params.get('fecha_fin', '').strip()
        try:
            if fi_str:
                fi = datetime.strptime(fi_str, '%Y-%m-%d').date()
                qs = qs.filter(fecha_pago__date__gte=fi)
            if ff_str:
                ff = datetime.strptime(ff_str, '%Y-%m-%d').date()
                qs = qs.filter(fecha_pago__date__lte=ff)
        except ValueError:
            return Response(
                {"error": "Formato de fecha inválido. Use YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST
            )

        metodo = request.query_params.get('metodo_pago', '').strip()
        if metodo:
            qs = qs.filter(metodo_pago=metodo)

        concepto = request.query_params.get('concepto', '').strip()
        if concepto:
            qs = qs.filter(concepto=concepto)

        estatus = request.query_params.get('estatus', '').strip()
        if estatus:
            qs = qs.filter(estatus=estatus)

        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(100, max(1, int(request.query_params.get('page_size', 20))))
        except (ValueError, TypeError):
            page, page_size = 1, 20

        from django.db.models import Min, Max

        # Agrupa por operacion_uuid; un pago representante por operación
        groups = (
            qs.values('operacion_uuid')
            .annotate(rep_id=Min('id'), max_fecha=Max('fecha_pago'))
            .order_by('-max_fecha')
        )
        total = groups.count()
        offset = (page - 1) * page_size
        page_groups = groups[offset:offset + page_size]
        rep_ids = [g['rep_id'] for g in page_groups]

        pagos_dict = {
            p.id: p for p in Pago.objects.filter(id__in=rep_ids).select_related(
                'alumno', 'alumno__representante', 'usuario_receptor', 'banco_receptor'
            ).prefetch_related('solvencias_generadas')
            # prefetch evita que ComprobanteSerializer.get_numero_solvencia dispare
            # 1 query por fila (hasta 100 extra por página sin esto)
        }
        pagos = [pagos_dict[rid] for rid in rep_ids if rid in pagos_dict]

        return Response({
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size if total else 1,
            'results': ComprobanteSerializer(pagos, many=True).data,
        })


class ComprobanteDetalleView(APIView):
    """Retorna el detalle de un comprobante por su factura_id."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, factura_id):
        try:
            pago = filtrar_por_sede(request.user, Pago.objects.select_related(
                'alumno', 'alumno__representante', 'usuario_receptor', 'banco_receptor'
            ), campo='sede').get(factura_id=factura_id)
        except Pago.DoesNotExist:
            return Response({"error": "Comprobante no encontrado."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ComprobanteSerializer(pago).data)


# ──────────────────────────────────────────────────────────────────────────────
# LISTADO DE PAGOS CON FILTROS AVANZADOS
# ──────────────────────────────────────────────────────────────────────────────

from .filters import MensualidadFilter, PagoFilter


class PagosListView(APIView):
    """
    Lista de pagos con filtros avanzados vía query params.

    Parámetros de filtro:
      alumno_id, grado_seccion, fecha_desde, fecha_hasta,
      metodo_pago, estatus, concepto, monto_min, monto_max,
      representante_documento

    Paginación:
      page (default 1), page_size (default 25, máx 100)

    Roles permitidos: director, sistemas, administrador, cobranza, cajero.
    """

    permission_classes = [permissions.IsAuthenticated]

    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza', 'cajero')

    def get(self, request):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not request.user.is_superuser and rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        filterset = PagoFilter(
            request.query_params,
            queryset=filtrar_por_sede(request.user, Pago.objects.select_related(
                'alumno', 'banco_receptor', 'usuario_receptor',
            ).order_by('-fecha_pago', '-id'), campo='sede'),
        )
        if not filterset.is_valid():
            return Response(filterset.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            page      = max(1, int(request.query_params.get('page', 1)))
            page_size = min(100, max(1, int(request.query_params.get('page_size', 25))))
        except (ValueError, TypeError):
            page, page_size = 1, 25

        qs    = filterset.qs
        total = qs.count()
        pagos = list(qs[(page - 1) * page_size: page * page_size])

        revisado_pago_ids = set(
            LoteRevisionCaja.pagos.through.objects
            .filter(pago_id__in=[p.id for p in pagos])
            .values_list('pago_id', flat=True)
        )

        return Response({
            'total':       total,
            'page':        page,
            'page_size':   page_size,
            'total_pages': max(1, (total + page_size - 1) // page_size),
            'results':     PagoSerializer(
                pagos, many=True,
                context={'revisado_pago_ids': revisado_pago_ids},
            ).data,
        })


# ──────────────────────────────────────────────────────────────────────────────
# CLASIFICACIÓN MANUAL DE PAGOS (desglose contable de pagos 'mixto' sin M2M)
# ──────────────────────────────────────────────────────────────────────────────

CATEGORIAS_CONCEPTO_DESGLOSE = ('mensualidad', 'inscripcion', 'solvencia', 'proyecto_inversion', 'otro')

# Traduce el tipo de ClasificacionPagoManual (que incluye variantes "atrasado")
# a la misma categoría canónica que usa el desglose automático, para poder
# filtrar el reporte por concepto sin importar de qué origen salió la fila.
_CATEGORIA_POR_TIPO_MANUAL = {
    'inscripcion': 'inscripcion',
    'proyecto_inversion': 'proyecto_inversion',
    'mes_atrasado': 'mensualidad',
    'proyecto_inversion_atrasado': 'proyecto_inversion',
}


def _categoria_concepto_desglose(concepto=None, tipo=None, concepto_pago=None):
    """Categoría canónica (mensualidad/inscripcion/solvencia/proyecto_inversion/
    otro) de una fila de DesgloseContableView, sin importar si salió del
    desglose automático (`concepto`), de una ClasificacionPagoManual (`tipo`)
    o del fallback sin_clasificar (`concepto_pago`, el Pago.concepto crudo)."""
    if concepto:
        return concepto if concepto in CATEGORIAS_CONCEPTO_DESGLOSE else 'otro'
    if tipo:
        return _CATEGORIA_POR_TIPO_MANUAL.get(tipo, 'otro')
    if concepto_pago in ('mensualidad', 'inscripcion', 'solvencia', 'proyecto_inversion'):
        return concepto_pago
    return 'otro'


# El desglose automático (M2M) sumado sin chequear solape contra las líneas
# manuales fue la causa del bug de "dinero fantasma" en Clasificación de
# Pagos (ej. un pago ya cubierto por su cuota de proyecto de inversión
# enlazada, más una línea manual redundante, sumaba $140 de $70 — ver
# _calcular_estado_clasificacion). El create/patch de líneas manuales ya
# valida contra el pendiente real, pero los pagos registrados ANTES de este
# corte pueden tener clasificaciones manuales viejas creadas cuando esa
# validación no existía, así que para ellos se ignora el desglose automático
# en el cálculo de estado/pendiente (queda solo lo manual) — así el operador
# ve y corrige el dato real en vez de que el automático lo tape sumándose
# encima. Los pagos nuevos (fecha_pago >= corte) sí usan automático+manual
# normalmente.
FECHA_CORTE_DESGLOSE_AUTOMATICO = timezone.make_aware(timezone.datetime(2026, 8, 6))


def _desglose_automatico_para_clasificacion(pago_referencia, principal):
    """calcular_desglose_automatico(), pero devuelve [] para operaciones
    registradas antes de FECHA_CORTE_DESGLOSE_AUTOMATICO (ver nota arriba).
    `pago_referencia` es cualquier Pago de la operación (para leer fecha_pago);
    `principal` es el pago principal ya resuelto que se le pasa a
    calcular_desglose_automatico()."""
    if not principal:
        return []
    if pago_referencia.fecha_pago < FECHA_CORTE_DESGLOSE_AUTOMATICO:
        return []
    return calcular_desglose_automatico(principal)


def _principal_de_pago(pago):
    """Pago 'principal' (primero por id) de la operación de `pago` — mismo
    criterio que DesgloseContableView, con el M2M prefetched para poder
    llamar calcular_desglose_automatico() sobre él."""
    return (
        Pago.objects.filter(operacion_uuid=pago.operacion_uuid)
        .prefetch_related(
            'mensualidades_pagadas__alumno',
            'cuotas_inscripcion_pagadas__alumno',
            'cuotas_solvencia_pagadas__alumno',
            'proyectos_inversion_pagados__representante',
        )
        .order_by('id')
        .first()
    )


def _calcular_estado_clasificacion(monto_operacion, monto_auto, monto_manual):
    """Estado de clasificación de una OPERACIÓN completa (no de un Pago
    suelto): combina lo que el desglose automático (M2M) ya explica más lo
    que el contador clasificó a mano, contra el monto total de la operación
    (suma de todos sus pagos 'hermanos', si los tiene — ver
    RegistrarPagoView, que enlaza el mismo M2M a todos los hermanos)."""
    monto_cubierto = monto_auto + monto_manual
    monto_pendiente = monto_operacion - monto_cubierto

    if monto_operacion > 0 and monto_cubierto >= monto_operacion:
        estado = 'completo_automatico' if monto_auto >= monto_operacion else 'completo_manual'
    elif monto_cubierto > 0:
        estado = 'parcial'
    else:
        estado = 'sin_clasificar'

    return estado, monto_cubierto, monto_pendiente


def _estado_coincide(estado_filtro, estado):
    """Compara el estado de una operación contra el filtro pedido.

    'completo_automatico' NO se trata como sinónimo de 'ya auditado': el
    desglose automático explica de dónde salió el dinero, pero cada
    transacción igual debe pasar por revisión humana antes de darse por
    buena — solo 'completo_manual' (clasificado a mano por el contador)
    representa trabajo ya auditado. Por eso, a diferencia de una versión
    anterior de este helper, NO existe un alias que agrupe ambos estados
    como "completo": cada uno se filtra por separado."""
    if estado_filtro in ('todos', ''):
        return True
    return estado == estado_filtro


def _resumen_clasificacion_pago(pago):
    """Resumen de cuánto de la OPERACIÓN de un pago ya está explicado (por
    desglose automático y/o clasificación manual), reusado por las 3 vistas
    de escritura para que el frontend no tenga que refetch la lista completa
    después de cada mutación.

    Antes esto solo miraba `ClasificacionPagoManual`, así que un pago cuyo
    desglose automático (M2M) YA lo explicaba por completo igual aparecía
    como 'sin_clasificar' — en la práctica esto era ~98% de los pagos
    (ver auditoría en NOTAS_TECNICAS.md), volviendo inútil el filtro para
    el contador. Ahora se prioriza automático > manual, igual que
    DesgloseContableView."""
    principal = _principal_de_pago(pago)
    lineas_auto = _desglose_automatico_para_clasificacion(pago, principal)
    monto_auto = sum((Decimal(l['monto_usd']) for l in lineas_auto), Decimal('0'))

    monto_operacion = Pago.objects.filter(
        operacion_uuid=pago.operacion_uuid
    ).exclude(estatus='anulado').aggregate(s=Sum('monto_usd'))['s'] or Decimal('0')

    monto_manual = ClasificacionPagoManual.objects.filter(
        pago__operacion_uuid=pago.operacion_uuid
    ).aggregate(s=Sum('monto_usd'))['s'] or Decimal('0')

    estado, monto_cubierto, monto_pendiente = _calcular_estado_clasificacion(
        monto_operacion, monto_auto, monto_manual
    )

    return {
        'pago_id': pago.id,
        'operacion_uuid': str(pago.operacion_uuid),
        'monto_usd': str((pago.monto_usd or Decimal('0')).quantize(Decimal('0.01'))),
        'monto_operacion_usd': str(monto_operacion.quantize(Decimal('0.01'))),
        'monto_clasificado_usd': str(monto_cubierto.quantize(Decimal('0.01'))),
        'monto_pendiente_usd': str(monto_pendiente.quantize(Decimal('0.01'))),
        'estado_clasificacion': estado,
    }


def _estados_por_operacion(operacion_uuids):
    """Estado de clasificación (sin_clasificar/parcial/completo_automatico/
    completo_manual) por operación, para un conjunto de `operacion_uuid`.
    Batch equivalente al cálculo que hace EstadoClasificacionPagosView.get,
    reusado por DesgloseContableView para poder filtrar el Excel/PDF por el
    mismo 'estado' que se ve en pantalla (antes ese endpoint no aceptaba
    `estado` y siempre imprimía TODO, sin importar el filtro elegido).

    IMPORTANTE: todas las claves se normalizan a `str` porque el único
    caller (DesgloseContableView) trabaja con `operacion_uuid` como string
    (`str(pago.operacion_uuid)` en `filas`), mientras que Django devuelve
    objetos `UUID` reales en `.values('operacion_uuid')`. Antes esta función
    indexaba los diccionarios por UUID mientras el loop y el caller
    comparaban con strings — el `.get()` nunca encontraba coincidencia y
    CADA operación caía en 'sin_clasificar' sin importar sus clasificaciones
    reales, rompiendo cualquier filtro de estado distinto de 'todos' en el
    Excel/PDF (siempre 0 resultados)."""
    uuids = [str(u) for u in operacion_uuids]
    if not uuids:
        return {}

    totales_operacion = {
        str(row['operacion_uuid']): row['s']
        for row in Pago.objects.filter(operacion_uuid__in=uuids).exclude(estatus='anulado')
        .values('operacion_uuid').annotate(s=Sum('monto_usd'))
    }
    totales_manual = {
        str(row['pago__operacion_uuid']): row['s']
        for row in ClasificacionPagoManual.objects.filter(pago__operacion_uuid__in=uuids)
        .values('pago__operacion_uuid').annotate(s=Sum('monto_usd'))
    }
    principales = {}
    for p in (
        Pago.objects.filter(operacion_uuid__in=uuids)
        .prefetch_related(
            'mensualidades_pagadas__alumno',
            'cuotas_inscripcion_pagadas__alumno',
            'cuotas_solvencia_pagadas__alumno',
            'proyectos_inversion_pagados__representante',
        )
        .order_by('operacion_uuid', 'id')
    ):
        principales.setdefault(str(p.operacion_uuid), p)

    estados = {}
    for uuid_op in uuids:
        principal = principales.get(uuid_op)
        lineas_auto = _desglose_automatico_para_clasificacion(principal, principal)
        monto_auto = sum((Decimal(l['monto_usd']) for l in lineas_auto), Decimal('0'))
        monto_operacion = totales_operacion.get(uuid_op) or Decimal('0')
        monto_manual = totales_manual.get(uuid_op) or Decimal('0')
        estado, _, _ = _calcular_estado_clasificacion(monto_operacion, monto_auto, monto_manual)
        estados[uuid_op] = estado
    return estados


def _validar_datos_clasificacion(data, parcial=False):
    """Valida el body de creación/edición de una línea de clasificación
    manual. `parcial=True` para PATCH: solo valida las claves presentes,
    pero si el tipo resultante es 'mes_atrasado' igual exige mes/año."""
    errores = {}
    tipo = data.get('tipo')
    if not parcial and not tipo:
        errores['tipo'] = 'Este campo es requerido.'
    if tipo and tipo not in dict(ClasificacionPagoManual.TIPOS):
        errores['tipo'] = 'Tipo inválido.'

    if not parcial:
        monto_usd = data.get('monto_usd')
        if monto_usd in (None, ''):
            errores['monto_usd'] = 'Este campo es requerido.'

    if tipo == 'mes_atrasado':
        if not data.get('mes'):
            errores['mes'] = "Requerido cuando tipo es 'mes_atrasado'."
        if not data.get('anio'):
            errores['anio'] = "Requerido cuando tipo es 'mes_atrasado'."

    return errores


class EstadoClasificacionPagosView(APIView):
    """
    Lista de pagos con su estado de clasificación (sin_clasificar / parcial /
    completo_automatico / completo_manual), para que el contador priorice
    cuáles pagos 'mixto' (u otros) todavía necesitan desglose manual.

    El estado se calcula por OPERACIÓN (no por Pago suelto): prioriza el
    desglose automático (M2M) sobre la clasificación manual, igual que
    DesgloseContableView — un pago ya explicado por completo por su M2M
    nunca debería aparecer como 'sin_clasificar' solo porque nadie le agregó
    una ClasificacionPagoManual (ver NOTAS_TECNICAS.md).

    Query params: fecha_desde, fecha_hasta, representante_documento,
    buscar (cédula o nombre del representante, o nombre/apellido del alumno —
    ver PagoFilter.filter_buscar), estado (sin_clasificar|parcial|completo_automatico|completo_manual|todos,
    default todos), concepto (mensualidad|inscripcion|solvencia|
    proyecto_inversion|otro|todos, default todos — igual criterio que
    DesgloseContableView), banco (id de BancoInstitucional|sin_banco|todos,
    default todos), page (default 1), page_size (default 25, máx 100).

    La respuesta incluye 'total_pendientes': cantidad de pagos sin_clasificar
    o parcial en TODO el período/concepto/banco filtrado (no solo la página
    actual, y sin importar el filtro de 'estado' elegido) — para que el
    frontend pueda mostrar un contador global de "por revisar" sin que el
    operador tenga que expandir cada grupo de representante.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request):
        # PagoFilter también define su propio filtro 'concepto' (exact match
        # contra Pago.concepto crudo) — lo excluimos antes de pasarle los query
        # params, porque aquí 'concepto' tiene un significado distinto: la
        # categoría canónica del desglose (ver `_categoria_concepto_desglose`),
        # que sí incluye pagos 'mixto' cuyo desglose automático toca esa
        # categoría. Si dejáramos que PagoFilter lo aplicara primero, un pago
        # 'mixto' con inscripción + proyecto de inversión desaparecería del
        # filtro concepto=inscripcion solo por no tener concepto='inscripcion'
        # en el campo crudo.
        params_sin_concepto = request.query_params.copy()
        params_sin_concepto.pop('concepto', None)

        filterset = PagoFilter(
            params_sin_concepto,
            queryset=filtrar_por_sede(request.user, Pago.objects.select_related(
                'alumno', 'alumno__representante', 'banco_receptor'
            ).prefetch_related('clasificaciones_manuales').order_by('-fecha_pago'), campo='sede'),
        )
        if not filterset.is_valid():
            return Response(filterset.errors, status=status.HTTP_400_BAD_REQUEST)

        qs = filterset.qs
        # Excluye anulados salvo que se pida explícitamente por 'estatus'.
        if not request.query_params.get('estatus'):
            qs = qs.exclude(estatus='anulado')

        banco_filtro = request.query_params.get('banco')
        if banco_filtro and banco_filtro != 'todos':
            if banco_filtro == 'sin_banco':
                qs = qs.filter(banco_receptor__isnull=True)
            else:
                try:
                    banco_id = int(banco_filtro)
                except (TypeError, ValueError):
                    return Response({'error': "banco inválido. Use el id de un banco, 'sin_banco' o 'todos'."}, status=status.HTTP_400_BAD_REQUEST)
                if not BancoInstitucional.objects.filter(id=banco_id).exists():
                    return Response({'error': 'Banco no encontrado.'}, status=status.HTTP_400_BAD_REQUEST)
                qs = qs.filter(banco_receptor_id=banco_id)

        concepto_filtro = request.query_params.get('concepto')
        if concepto_filtro and concepto_filtro != 'todos' and concepto_filtro not in CATEGORIAS_CONCEPTO_DESGLOSE:
            return Response(
                {'error': f"concepto inválido. Use uno de: {', '.join(CATEGORIAS_CONCEPTO_DESGLOSE)}, todos."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estado_filtro = request.query_params.get('estado', 'todos')

        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(100, max(1, int(request.query_params.get('page_size', 25))))
        except (ValueError, TypeError):
            page, page_size = 1, 25

        pagos_list = list(qs)

        # Precalcula por operación en bloque (en vez de 1-por-1 dentro del for)
        # para no convertir esto en N+1 al recorrer TODO el qs filtrado (no
        # solo la página) para poder filtrar por estado.
        uuids = list({p.operacion_uuid for p in pagos_list})

        totales_operacion = {
            row['operacion_uuid']: row['s']
            for row in Pago.objects.filter(operacion_uuid__in=uuids).exclude(estatus='anulado')
            .values('operacion_uuid').annotate(s=Sum('monto_usd'))
        }
        totales_manual = {
            row['pago__operacion_uuid']: row['s']
            for row in ClasificacionPagoManual.objects.filter(pago__operacion_uuid__in=uuids)
            .values('pago__operacion_uuid').annotate(s=Sum('monto_usd'))
        }
        principales = {}
        for p in (
            Pago.objects.filter(operacion_uuid__in=uuids)
            .prefetch_related(
                'mensualidades_pagadas__alumno',
                'cuotas_inscripcion_pagadas__alumno',
                'cuotas_solvencia_pagadas__alumno',
                'proyectos_inversion_pagados__representante',
            )
            .order_by('operacion_uuid', 'id')
        ):
            principales.setdefault(p.operacion_uuid, p)

        # Solo se necesitan si hay filtro de concepto: tipos manuales y
        # concepto crudo de cada pago hermano, agrupados por operación en
        # bloque (no 1-por-operación), para poder saber qué categorías de
        # concepto toca cada operación cuando el automático no alcanza.
        manuales_tipos_por_operacion = {}
        conceptos_pago_por_operacion = {}
        if concepto_filtro and concepto_filtro != 'todos':
            for row in ClasificacionPagoManual.objects.filter(
                pago__operacion_uuid__in=uuids
            ).values('pago__operacion_uuid', 'tipo'):
                manuales_tipos_por_operacion.setdefault(row['pago__operacion_uuid'], set()).add(row['tipo'])
            for row in Pago.objects.filter(operacion_uuid__in=uuids).values('operacion_uuid', 'concepto'):
                conceptos_pago_por_operacion.setdefault(row['operacion_uuid'], set()).add(row['concepto'])

        filas = []
        # Cuenta pagos "por revisar" (sin_clasificar/parcial) en todo el período
        # filtrado (fecha/concepto/banco), a propósito SIN aplicar el filtro de
        # estado: el badge de pendientes existe justamente para que el operador
        # sepa cuánto trabajo queda sin tener que cambiar su filtro de estado
        # actual para verlo.
        total_pendientes = 0
        for pago in pagos_list:
            principal = principales.get(pago.operacion_uuid)
            lineas_auto = _desglose_automatico_para_clasificacion(pago, principal)
            monto_auto = sum((Decimal(l['monto_usd']) for l in lineas_auto), Decimal('0'))
            monto_operacion = totales_operacion.get(pago.operacion_uuid) or Decimal('0')
            monto_manual = totales_manual.get(pago.operacion_uuid) or Decimal('0')

            estado, monto_cubierto, monto_pendiente = _calcular_estado_clasificacion(
                monto_operacion, monto_auto, monto_manual
            )
            resumen = {
                'monto_usd': str((pago.monto_usd or Decimal('0')).quantize(Decimal('0.01'))),
                'monto_operacion_usd': str(monto_operacion.quantize(Decimal('0.01'))),
                'monto_clasificado_usd': str(monto_cubierto.quantize(Decimal('0.01'))),
                'monto_pendiente_usd': str(monto_pendiente.quantize(Decimal('0.01'))),
                'estado_clasificacion': estado,
            }

            if concepto_filtro and concepto_filtro != 'todos':
                if lineas_auto:
                    categorias = {_categoria_concepto_desglose(concepto=l['concepto']) for l in lineas_auto}
                else:
                    tipos_manuales = manuales_tipos_por_operacion.get(pago.operacion_uuid)
                    if tipos_manuales:
                        categorias = {_categoria_concepto_desglose(tipo=t) for t in tipos_manuales}
                    else:
                        categorias = {
                            _categoria_concepto_desglose(concepto_pago=c)
                            for c in conceptos_pago_por_operacion.get(pago.operacion_uuid, ())
                        }
                if concepto_filtro not in categorias:
                    continue

            if estado in ('sin_clasificar', 'parcial'):
                total_pendientes += 1

            if not _estado_coincide(estado_filtro, estado):
                continue

            filas.append((pago, resumen))

        total = len(filas)
        pagina = filas[(page - 1) * page_size: page * page_size]

        results = []
        for pago, resumen in pagina:
            results.append({
                'id': pago.id,
                'operacion_uuid': str(pago.operacion_uuid),
                'factura_id': pago.factura_id,
                'fecha_pago': pago.fecha_pago,
                'alumno': f"{pago.alumno.nombre} {pago.alumno.apellido}".strip() if pago.alumno else None,
                'representante_nombre': pago.representante_nombre,
                'representante_documento': pago.representante_documento,
                'concepto': pago.concepto,
                'concepto_display': pago.get_concepto_display(),
                'monto_usd': resumen['monto_usd'],
                'referencia': pago.referencia,
                'metodo_pago': pago.metodo_pago,
                'metodo_pago_display': pago.get_metodo_pago_display(),
                'banco_receptor_id': pago.banco_receptor_id,
                'banco_receptor': pago.banco_receptor.nombre if pago.banco_receptor else None,
                'monto_operacion_usd': resumen['monto_operacion_usd'],
                'monto_clasificado_usd': resumen['monto_clasificado_usd'],
                'monto_pendiente_usd': resumen['monto_pendiente_usd'],
                'estado_clasificacion': resumen['estado_clasificacion'],
                'clasificaciones': ClasificacionPagoManualSerializer(
                    pago.clasificaciones_manuales.all(), many=True
                ).data,
            })

        return Response({
            'total': total,
            'total_pendientes': total_pendientes,
            'page': page,
            'page_size': page_size,
            'total_pages': max(1, (total + page_size - 1) // page_size),
            'results': results,
        })


class ClasificacionPagoCreateView(APIView):
    """Crea una línea de clasificación manual sobre un pago puntual."""
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request, pago_id):
        try:
            pago = filtrar_por_sede(request.user, Pago.objects.all(), campo='sede').get(pk=pago_id)
        except Pago.DoesNotExist:
            return Response({'error': 'Pago no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        errores = _validar_datos_clasificacion(request.data, parcial=False)
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)

        # Raíz del bug de "dinero fantasma": el desglose automático (M2M) y las
        # líneas manuales se suman sin chequear solape (ver
        # _calcular_estado_clasificacion). Si el pago ya está cubierto del
        # todo por el automático (ej. proyecto_inversion ya enlazado a su
        # cuota), agregar una línea manual duplicaba el monto sin que nada lo
        # impidiera. Se valida aquí, antes de crear, contra lo que YA falta
        # por clasificar en la operación.
        resumen_previo = _resumen_clasificacion_pago(pago)
        pendiente_previo = Decimal(resumen_previo['monto_pendiente_usd'])
        monto_nuevo = Decimal(str(request.data.get('monto_usd')))
        if monto_nuevo > pendiente_previo + Decimal('0.005'):
            return Response({
                'error': (
                    f"El monto (${monto_nuevo}) excede lo pendiente por clasificar en la "
                    f"operación (${pendiente_previo}). Es posible que ya esté cubierto por "
                    "el desglose automático o por otra línea manual — revisa antes de agregar."
                )
            }, status=status.HTTP_400_BAD_REQUEST)

        linea = ClasificacionPagoManual.objects.create(
            pago=pago,
            tipo=request.data.get('tipo'),
            mes=request.data.get('mes') or None,
            anio=request.data.get('anio') or None,
            monto_usd=request.data.get('monto_usd'),
            nota=request.data.get('nota') or None,
            creado_por=request.user,
        )

        return Response({
            'clasificacion': ClasificacionPagoManualSerializer(linea).data,
            'resumen': _resumen_clasificacion_pago(pago),
        }, status=status.HTTP_201_CREATED)


def _etiqueta_cuota(tipo, obj):
    """Texto corto para identificar una cuota en el modal "Corregir Pago"."""
    if tipo == 'mensualidad':
        return f'Mensualidad {obj.mes}/{obj.anio}'
    if tipo == 'proyecto_inversion':
        return f'{obj.tipo_concepto.nombre} {obj.periodo_escolar} (cuota {obj.numero_cuota})'
    if tipo == 'inscripcion':
        return f'Inscripción {obj.periodo_escolar}'
    return f'Solvencia {obj.periodo_escolar}'


class ElegibilidadMontoCorreccionView(APIView):
    """
    Consulta previa para el modal "Corregir Pago": indica si el pago admite
    edición de monto (y la cuota ligada, si aplica) ANTES de mostrar esos
    campos — ver cobranza/correcciones.py::elegibilidad_monto.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request, pago_id):
        try:
            pago = filtrar_por_sede(request.user, Pago.objects.all(), campo='sede').get(pk=pago_id)
        except Pago.DoesNotExist:
            return Response({'error': 'Pago no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        info = correcciones.elegibilidad_monto(pago)
        cuota_info = info['cuota']
        cuota_payload = None
        if cuota_info:
            obj = cuota_info['obj']
            cuota_payload = {
                'tipo': cuota_info['tipo'],
                'id': obj.id,
                'monto_usd': str(obj.monto_usd),
                'monto_pagado': str(obj.monto_pagado),
            }
        # Solo con varias cuotas ligadas: el front las lista para corregir
        # cada una por separado (el monto del pago no es editable en ese caso).
        cuotas_payload = []
        if len(info['cuotas']) > 1:
            cuotas_payload = [
                {
                    'tipo': c['tipo'],
                    'id': c['obj'].id,
                    'etiqueta': _etiqueta_cuota(c['tipo'], c['obj']),
                    'monto_usd': str(c['obj'].monto_usd),
                    'monto_pagado': str(c['obj'].monto_pagado),
                }
                for c in info['cuotas']
            ]
        return Response({
            'editable_monto': info['editable'],
            'razon': info['razon'],
            'cuota': cuota_payload,
            'cuotas': cuotas_payload,
        })


class CorregirPagoView(APIView):
    """
    Función A del módulo de Corrección de Pagos: edita in-place datos mal
    registrados de un pago existente (ej. método de pago equivocado). No
    anula ni recrea el Pago — HistoricalRecords deja constancia del cambio.

    Además permite corregir monto_usd y, si el pago está ligado a lo sumo una
    cuota (solvencia/mensualidad/proyecto de inversión), su abono
    (ver CAMPOS_EDITABLES_CORRECCION_MONTO) — restringido a admin/director/
    sistemas, chequeado acá por campo (el permission_classes de la vista
    sigue siendo EsPersonalCobranza para no bloquear las correcciones no
    monetarias de cajero/cobranza).
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def patch(self, request, pago_id):
        try:
            pago = filtrar_por_sede(request.user, Pago.objects.all(), campo='sede').get(pk=pago_id)
        except Pago.DoesNotExist:
            return Response({'error': 'Pago no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        if pago.estatus == 'anulado':
            return Response(
                {'error': 'No se puede corregir un pago anulado.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        campos_monto_solicitados = [
            campo for campo in correcciones.CAMPOS_EDITABLES_CORRECCION_MONTO if campo in request.data
        ]
        if campos_monto_solicitados and not IsSystemAdminOrDirector().has_permission(request, self):
            return Response(
                {'error': 'Solo administrador, director o sistemas pueden corregir montos.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = CorreccionPagoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cambios = dict(serializer.validated_data)
        motivo = cambios.pop('motivo')

        monto_usd_anterior = pago.monto_usd
        monto_ves_anterior = pago.monto_ves
        cuota_info_previa = correcciones.elegibilidad_monto(pago)['cuota']
        cuota_obj_previa = cuota_info_previa['obj'] if cuota_info_previa else None
        cuota_monto_pagado_anterior = (
            cuota_obj_previa.monto_pagado
            if cuota_obj_previa is not None and cuota_info_previa['tipo'] not in correcciones.TIPOS_CUOTA_TODO_O_NADA
            else None
        )

        cuota_monto_usd_anterior = cuota_obj_previa.monto_usd if cuota_obj_previa is not None else None

        # Pago multi-cuota: foto de cada cuota ANTES de corregir, para la auditoría.
        cuotas_previas = {}
        if cambios.get('cuotas'):
            cuotas_previas = {
                (c['tipo'], c['obj'].id): (c['obj'].monto_usd, c['obj'].monto_pagado)
                for c in correcciones.elegibilidad_monto(pago)['cuotas']
            }

        try:
            pago_actualizado = correcciones.corregir_pago(pago, cambios, request.user, motivo)
        except DjangoValidationError as e:
            detail = e.message_dict if hasattr(e, 'message_dict') else {'error': e.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        if campos_monto_solicitados:
            detalles = {
                'pago_id': pago_actualizado.id,
                'alumno_id': pago_actualizado.alumno_id,
                'motivo': motivo,
                'monto_usd_anterior': str(monto_usd_anterior),
                'monto_usd_nuevo': str(pago_actualizado.monto_usd),
                'monto_ves_anterior': str(monto_ves_anterior),
                'monto_ves_nuevo': str(pago_actualizado.monto_ves),
            }
            if cuota_obj_previa is not None:
                # cuota_obj_previa se leyó ANTES de corregir_pago(); hay que
                # refrescarlo desde la BD para capturar el valor real "nuevo"
                # (corregir_pago() opera sobre una instancia distinta, obtenida
                # con su propia consulta a elegibilidad_monto()).
                detalles['cuota_tipo'] = cuota_info_previa['tipo']
                detalles['cuota_id'] = cuota_obj_previa.id
                if 'cuota_monto_usd' in cambios:
                    cuota_obj_previa.refresh_from_db()
                    detalles['cuota_monto_usd_anterior'] = str(cuota_monto_usd_anterior)
                    detalles['cuota_monto_usd_nuevo'] = str(cuota_obj_previa.monto_usd)
                if cuota_monto_pagado_anterior is not None:
                    cuota_obj_previa.refresh_from_db()
                    detalles['cuota_monto_pagado_anterior'] = str(cuota_monto_pagado_anterior)
                    detalles['cuota_monto_pagado_nuevo'] = str(cuota_obj_previa.monto_pagado)
            if cuotas_previas:
                actuales = {
                    (c['tipo'], c['obj'].id): (c['obj'].monto_usd, c['obj'].monto_pagado)
                    for c in correcciones.elegibilidad_monto(pago_actualizado)['cuotas']
                }
                detalles['cuotas'] = [
                    {
                        'cuota_tipo': tipo,
                        'cuota_id': cuota_id,
                        'cuota_monto_usd_anterior': str(antes[0]),
                        'cuota_monto_usd_nuevo': str(actuales[(tipo, cuota_id)][0]),
                        'cuota_monto_pagado_anterior': str(antes[1]),
                        'cuota_monto_pagado_nuevo': str(actuales[(tipo, cuota_id)][1]),
                    }
                    for (tipo, cuota_id), antes in cuotas_previas.items()
                    if antes != actuales[(tipo, cuota_id)]
                ]
            LogAuditoria.objects.create(
                usuario=request.user,
                accion="CORREGIR_PAGO_MONTO",
                modulo="COBRANZA",
                detalles=detalles,
            )

        return Response(PagoSerializer(pago_actualizado).data, status=status.HTTP_200_OK)


class AnularPagoView(APIView):
    """
    Función C del módulo de Corrección de Pagos: anula un pago existente y
    revierte a "pendiente" las mensualidades/cuotas que había marcado como
    pagadas. No borra el registro — solo cambia estatus (auditoría intacta
    vía HistoricalRecords). Ver cobranza/correcciones.py::anular_pago.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request, pago_id):
        try:
            pago = filtrar_por_sede(request.user, Pago.objects.all(), campo='sede').get(pk=pago_id)
        except Pago.DoesNotExist:
            return Response({'error': 'Pago no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = AnularPagoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        motivo = serializer.validated_data['motivo']

        try:
            pago_anulado = correcciones.anular_pago(pago, request.user, motivo)
        except DjangoValidationError as e:
            detail = e.message_dict if hasattr(e, 'message_dict') else {'error': e.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        LogAuditoria.objects.create(
            usuario=request.user,
            accion="ANULAR_PAGO",
            modulo="COBRANZA",
            detalles={"pago_id": pago.id, "alumno_id": pago.alumno_id, "monto_usd": str(pago.monto_usd), "motivo": motivo},
        )

        return Response(PagoSerializer(pago_anulado).data, status=status.HTTP_200_OK)


class CargarPagoRetroactivoView(APIView):
    """
    Función B del módulo de Corrección de Pagos: registra un pago simple
    (un alumno, un concepto) cuyo dinero se recibió en el pasado, con
    `fecha_pago` igual a la fecha real de recepción.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    @transaction.atomic
    def post(self, request):
        serializer = PagoRetroactivoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = dict(serializer.validated_data)
        motivo = datos.pop('motivo')

        alumno_datos = datos.get('alumno')
        if alumno_datos is not None:
            sede_ids_permitidas = sedes_permitidas_ids(request.user)
            if sede_ids_permitidas is not None and alumno_datos.sede_id not in sede_ids_permitidas:
                return Response(
                    {"error": "No tiene acceso a este alumno."},
                    status=status.HTTP_403_FORBIDDEN
                )

        try:
            pago = correcciones.cargar_pago_retroactivo(datos, request.user, motivo)
        except DjangoValidationError as e:
            detail = e.message_dict if hasattr(e, 'message_dict') else {'error': e.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        return Response(PagoSerializer(pago).data, status=status.HTTP_201_CREATED)


class TasaPorFechaView(APIView):
    """
    Consulta la tasa de cambio vigente para una fecha específica, para que
    el operador pueda pre-cargar el campo `tasa_aplicada` de un pago
    retroactivo (Cobranza o `pagos/retroactivo/`) con un valor sugerido en
    vez de tener que buscarlo a mano.

    GET ?fecha=YYYY-MM-DD

    Resolución: el último TasaCambio con fecha__date == fecha (puede haber
    varios registros ese mismo día, ordering=['-fecha'] en el modelo así
    que .first() ya devuelve el más reciente) -> exacta=True. Si no hay
    ninguno ese día, el más reciente ANTERIOR a esa fecha -> exacta=False,
    con su fecha real. Si no existe ninguno -> 404.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request):
        from datetime import datetime as _datetime

        fecha_str = request.query_params.get('fecha')
        if not fecha_str:
            return Response(
                {"error": "El parámetro 'fecha' es obligatorio (formato YYYY-MM-DD)."},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            fecha = _datetime.strptime(fecha_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {"error": "Formato de fecha inválido. Use YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST
            )

        tasa_del_dia = TasaCambio.objects.filter(fecha__date=fecha).order_by('-fecha').first()
        if tasa_del_dia:
            return Response({
                'valor': str(tasa_del_dia.valor_bs),
                'fecha': str(fecha),
                'exacta': True,
            })

        tasa_anterior = TasaCambio.objects.filter(fecha__date__lt=fecha).order_by('-fecha').first()
        if tasa_anterior:
            return Response({
                'valor': str(tasa_anterior.valor_bs),
                'fecha': str(timezone.localtime(tasa_anterior.fecha).date()),
                'exacta': False,
            })

        return Response(
            {"error": f"No hay ninguna tasa de cambio registrada en o antes de {fecha}."},
            status=status.HTTP_404_NOT_FOUND
        )


class ClasificacionPagoBatchCreateView(APIView):
    """
    Clasifica de un solo golpe varios pagos que comparten el mismo patrón
    (ej. 5 pagos 'mes_atrasado' de representantes distintos que el operador
    ya identificó visualmente en la tabla) — evita abrir el modal uno por
    uno para el caso más repetitivo del flujo de cobranza.

    A cada pago de `pago_ids` se le crea UNA línea de clasificación manual
    por el monto PENDIENTE completo de ese pago (mismo tipo/mes/año/nota
    para todos). No sirve para pagos que necesitan desglosarse en varias
    líneas con montos distintos — para eso sigue existiendo el modal
    individual (ClasificacionPagoCreateView).

    Body: { pago_ids: [int, ...], tipo, mes, anio, nota }
    (mes/anio solo si tipo='mes_atrasado', igual que en el modal).

    Cada pago se procesa de forma independiente (no es atómico entre sí):
    si uno falla (ya está clasificado, no existe, etc.) los demás igual se
    aplican, y la respuesta detalla cuáles fallaron y por qué para que el
    operador sepa qué revisar a mano.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def post(self, request):
        pago_ids = request.data.get('pago_ids')
        if not isinstance(pago_ids, list) or not pago_ids:
            return Response({'error': 'pago_ids debe ser una lista con al menos un id.'}, status=status.HTTP_400_BAD_REQUEST)

        # Valida tipo/mes/anio una sola vez (son iguales para todos los pagos
        # del lote) — el monto se valida por pago más abajo, porque depende
        # de lo pendiente de CADA operación.
        errores_patron = _validar_datos_clasificacion(
            {'tipo': request.data.get('tipo'), 'monto_usd': '0.01',
             'mes': request.data.get('mes'), 'anio': request.data.get('anio')},
            parcial=False,
        )
        if errores_patron:
            return Response(errores_patron, status=status.HTTP_400_BAD_REQUEST)

        tipo = request.data.get('tipo')
        mes = request.data.get('mes') or None
        anio = request.data.get('anio') or None
        nota = request.data.get('nota') or None

        pagos_permitidos = filtrar_por_sede(request.user, Pago.objects.all(), campo='sede')

        resultados = []
        creadas = 0
        for pago_id in pago_ids:
            try:
                pago = pagos_permitidos.get(pk=pago_id)
            except (Pago.DoesNotExist, ValueError, TypeError):
                resultados.append({'pago_id': pago_id, 'ok': False, 'error': 'Pago no encontrado.'})
                continue

            resumen_previo = _resumen_clasificacion_pago(pago)
            pendiente = Decimal(resumen_previo['monto_pendiente_usd'])
            if pendiente <= Decimal('0.005'):
                resultados.append({
                    'pago_id': pago_id, 'ok': False,
                    'error': 'Este pago ya está completamente clasificado.',
                })
                continue

            linea = ClasificacionPagoManual.objects.create(
                pago=pago,
                tipo=tipo,
                mes=mes if tipo == 'mes_atrasado' else None,
                anio=anio if tipo == 'mes_atrasado' else None,
                monto_usd=pendiente,
                nota=nota,
                creado_por=request.user,
            )
            creadas += 1
            resultados.append({
                'pago_id': pago_id, 'ok': True,
                'clasificacion': ClasificacionPagoManualSerializer(linea).data,
                'resumen': _resumen_clasificacion_pago(pago),
            })

        return Response({
            'creadas': creadas,
            'fallidas': len(pago_ids) - creadas,
            'resultados': resultados,
        }, status=status.HTTP_200_OK)


class ClasificacionPagoDetailView(APIView):
    """PATCH: edita campos parciales de una línea. DELETE: la elimina.
    Ambos devuelven el resumen actualizado del pago dueño de la línea."""
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def patch(self, request, linea_id):
        try:
            linea = filtrar_por_sede(
                request.user, ClasificacionPagoManual.objects.select_related('pago'), campo='pago__sede'
            ).get(pk=linea_id)
        except ClasificacionPagoManual.DoesNotExist:
            return Response({'error': 'Clasificación no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data
        tipo_resultante = data.get('tipo', linea.tipo)
        errores = _validar_datos_clasificacion({**data, 'tipo': tipo_resultante}, parcial=True)
        if errores:
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)

        if 'monto_usd' in data:
            # Mismo chequeo que en la creación (ver nota ahí): al editar hay
            # que devolverle a "lo pendiente" el monto actual de ESTA línea
            # antes de comparar, porque ese monto ya está incluido en
            # monto_pendiente_usd (se resta a sí mismo).
            resumen_previo = _resumen_clasificacion_pago(linea.pago)
            pendiente_disponible = Decimal(resumen_previo['monto_pendiente_usd']) + linea.monto_usd
            monto_nuevo = Decimal(str(data.get('monto_usd')))
            if monto_nuevo > pendiente_disponible + Decimal('0.005'):
                return Response({
                    'error': (
                        f"El monto (${monto_nuevo}) excede lo pendiente por clasificar en la "
                        f"operación (${pendiente_disponible}). Es posible que ya esté cubierto "
                        "por el desglose automático o por otra línea manual — revisa antes de guardar."
                    )
                }, status=status.HTTP_400_BAD_REQUEST)

        if 'tipo' in data:
            linea.tipo = data.get('tipo')
        if 'monto_usd' in data:
            linea.monto_usd = data.get('monto_usd')
        if 'nota' in data:
            linea.nota = data.get('nota') or None

        if linea.tipo == 'mes_atrasado':
            if 'mes' in data:
                linea.mes = data.get('mes')
            if 'anio' in data:
                linea.anio = data.get('anio')
        else:
            linea.mes = None
            linea.anio = None

        linea.save()

        return Response({
            'clasificacion': ClasificacionPagoManualSerializer(linea).data,
            'resumen': _resumen_clasificacion_pago(linea.pago),
        })

    def delete(self, request, linea_id):
        try:
            linea = filtrar_por_sede(
                request.user, ClasificacionPagoManual.objects.select_related('pago'), campo='pago__sede'
            ).get(pk=linea_id)
        except ClasificacionPagoManual.DoesNotExist:
            return Response({'error': 'Clasificación no encontrada.'}, status=status.HTTP_404_NOT_FOUND)

        pago = linea.pago
        linea.delete()

        return Response({'resumen': _resumen_clasificacion_pago(pago)})


class DesgloseContableView(APIView):
    """
    Reporte plano (sin paginar) para armar Excel/PDF: una fila por concepto
    real cubierto por cada pago del rango, priorizando el desglose automático
    (M2M) y cayendo a la clasificación manual o, en último caso, a una fila
    'sin_clasificar' con el monto crudo del pago.

    Query params: fecha_desde, fecha_hasta (obligatorios),
    representante_documento (opcional), buscar (opcional: cédula/nombre del
    representante o nombre/apellido del alumno — mismo criterio que
    PagoFilter.filter_buscar, para que el Excel/PDF respete la misma búsqueda
    que se usó en pantalla),
    concepto (opcional: mensualidad|inscripcion|solvencia|proyecto_inversion|otro|todos,
    default todos — filtra por la categoría canónica de la fila, sin importar si
    salió del desglose automático, de una clasificación manual o del fallback
    sin_clasificar; ver `_categoria_concepto_desglose`),
    banco (opcional: id de BancoInstitucional, 'sin_banco' para Efectivo
    USD/Bs. (no tienen banco_receptor), o 'todos', default todos).

    NOTA: no pagina — para rangos muy grandes (varios meses) esto puede ser
    pesado; se limita a un máximo de 92 días (~3 meses) por request para
    evitar cargas descontroladas. Si el contador necesita rangos mayores,
    debe pedirlos en varias llamadas.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]
    MAX_DIAS_RANGO = 92

    def get(self, request):
        from datetime import datetime as _datetime

        fecha_desde = request.query_params.get('fecha_desde')
        fecha_hasta = request.query_params.get('fecha_hasta')
        if not fecha_desde or not fecha_hasta:
            return Response(
                {'error': 'fecha_desde y fecha_hasta son requeridas.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            dt_desde = _datetime.strptime(fecha_desde[:10], '%Y-%m-%d').date()
            dt_hasta = _datetime.strptime(fecha_hasta[:10], '%Y-%m-%d').date()
        except ValueError:
            return Response({'error': 'Formato de fecha inválido (use YYYY-MM-DD).'}, status=status.HTTP_400_BAD_REQUEST)

        if (dt_hasta - dt_desde).days > self.MAX_DIAS_RANGO:
            return Response(
                {'error': f'El rango máximo permitido es de {self.MAX_DIAS_RANGO} días.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        representante_documento = request.query_params.get('representante_documento')

        qs = filtrar_por_sede(
            request.user,
            Pago.objects.filter(
                fecha_pago__date__gte=dt_desde,
                fecha_pago__date__lte=dt_hasta,
            )
            .exclude(estatus='anulado')
            .select_related('alumno', 'alumno__representante', 'banco_receptor')
            .order_by('fecha_pago'),
            campo='sede',
        )
        if representante_documento:
            representante_documento = representante_documento.strip()
            if representante_documento:
                qs = qs.filter(representante_documento__icontains=representante_documento)

        buscar = request.query_params.get('buscar')
        if buscar:
            buscar = buscar.strip()
            if buscar:
                qs = filtrar_busqueda(qs, buscar, [
                    'representante_documento', 'representante_nombre',
                    'alumno__nombre', 'alumno__apellido', 'alumno__cedula_escolar',
                ])

        # Cache del "pago principal" (con M2M prefetched) por operacion_uuid,
        # igual criterio que ComprobanteSerializer._get_principal_con_conceptos,
        # para no perder el desglose cuando el pago mixto es un hermano de la
        # operación (no el primero) y no cargar el prefetch más de una vez
        # por operación.
        principales_cache = {}

        def _principal_de(pago):
            key = pago.operacion_uuid
            if key not in principales_cache:
                principales_cache[key] = (
                    Pago.objects.filter(operacion_uuid=key)
                    .select_related('alumno', 'banco_receptor')
                    .prefetch_related(
                        'mensualidades_pagadas__alumno',
                        'cuotas_inscripcion_pagadas__alumno',
                        'cuotas_solvencia_pagadas__alumno',
                        'proyectos_inversion_pagados__representante',
                    )
                    .order_by('id')
                    .first()
                )
            return principales_cache[key]

        filas = []
        # Una operación (mismo operacion_uuid) puede tener varios Pago "hermanos"
        # (ej. uno por alumno, o repartido entre métodos de pago) y a TODOS se
        # les enlaza el mismo conjunto completo de M2M (ver RegistrarPagoView:
        # `for pago in pagos_creados: pago.<relacion>.set(...)`). Por eso el
        # desglose automático de una operación se emite una sola vez (con los
        # datos del pago "principal"), no una vez por hermano — si no, el
        # monto de la operación se duplicaba (o triplicaba) en el reporte.
        operaciones_con_desglose_auto = set()
        for pago in qs:
            alumno_nombre = f"{pago.alumno.nombre} {pago.alumno.apellido}".strip() if pago.alumno else None
            base = {
                'pago_id': pago.id,
                'operacion_uuid': str(pago.operacion_uuid),
                'fecha_pago': pago.fecha_pago.isoformat() if pago.fecha_pago else None,
                'factura_id': pago.factura_id,
                'referencia': pago.referencia,
                'alumno_nombre': alumno_nombre,
                'representante_nombre': pago.representante_nombre,
                'representante_documento': pago.representante_documento,
                'metodo_pago_display': pago.get_metodo_pago_display(),
                'banco_receptor_id': pago.banco_receptor_id,
                'banco_receptor': pago.banco_receptor.nombre if pago.banco_receptor else None,
            }

            principal = _principal_de(pago)
            # _desglose_automatico_para_clasificacion() (no calcular_desglose_automatico()
            # directo) para que este export use el mismo criterio que la pantalla
            # (EstadoClasificacionPagosView) y que el filtro `estado` de más abajo
            # (_estados_por_operacion): para operaciones anteriores a
            # FECHA_CORTE_DESGLOSE_AUTOMATICO se ignora el M2M automático (posible
            # "dinero fantasma") y se prioriza la clasificación manual del operador.
            # Antes esto llamaba directo a calcular_desglose_automatico(), así que el
            # Excel/PDF SIEMPRE mostraba el desglose automático viejo/residual y nunca
            # llegaba a imprimir lo que el contador clasificó a mano — y como el filtro
            # de estado sí usaba el criterio correcto pero se aplicaba sobre estas filas
            # "equivocadas", cualquier combinación de estado+concepto que solo existiera
            # en lo manual devolvía 0 resultados.
            lineas_auto = _desglose_automatico_para_clasificacion(pago, principal) if principal else []

            if lineas_auto:
                if pago.operacion_uuid in operaciones_con_desglose_auto:
                    # Ya se emitió el desglose de esta operación con un pago
                    # hermano anterior — no volver a agregarlo.
                    continue
                operaciones_con_desglose_auto.add(pago.operacion_uuid)

                base_principal = {
                    **base,
                    'pago_id': principal.id,
                    'fecha_pago': principal.fecha_pago.isoformat() if principal.fecha_pago else None,
                    'factura_id': principal.factura_id,
                    'referencia': principal.referencia,
                    'alumno_nombre': f"{principal.alumno.nombre} {principal.alumno.apellido}".strip() if principal.alumno else None,
                    'representante_nombre': principal.representante_nombre,
                    'representante_documento': principal.representante_documento,
                    'metodo_pago_display': principal.get_metodo_pago_display(),
                    'banco_receptor_id': principal.banco_receptor_id,
                    'banco_receptor': principal.banco_receptor.nombre if principal.banco_receptor else None,
                }
                for linea in lineas_auto:
                    # mes/anio son el período REAL de la mensualidad cubierta
                    # (no la fecha de cobro): deben viajar sin importar si la
                    # mensualidad quedó 'atrasado', 'al_dia' o 'anticipado',
                    # porque el desglose mensual en pantalla agrupa por este
                    # período. Restringir esto a solo 'atrasado' hacía que una
                    # mensualidad pagada a tiempo (ej. la de agosto, pagada en
                    # agosto) perdiera mes/anio y cayera en un grupo por tipo
                    # que no reconoce 'mensualidad' (ORDEN_CATEGORIA_TIPO_DESGLOSE
                    # en ClasificacionPagosTab.jsx) — el monto desaparecía del
                    # cuadro en vez de sumar en su mes correspondiente.
                    mes = linea.get('mes')
                    anio = linea.get('anio')
                    # `linea['alumno']`/`linea['descripcion']` vienen del cuota real
                    # (mensualidad/cuota_inscripcion/cuota_solvencia/proyecto_inversion)
                    # detrás de esta línea, no del pago principal — una operación
                    # puede cubrir a varios alumnos "hermanos" o varios períodos
                    # (ej. inscripción de 2 hijos, o 2 años escolares) en una sola
                    # transacción. Antes esta fila siempre heredaba el alumno del
                    # pago principal y descartaba el período, así que 2 conceptos
                    # reales y distintos (alumno u período distinto) se imprimían
                    # como filas idénticas — parecían duplicados sin serlo.
                    filas.append({
                        **base_principal,
                        'alumno_nombre': linea.get('alumno') or base_principal['alumno_nombre'],
                        'concepto': linea['concepto'],
                        'concepto_display': linea['concepto_display'],
                        'tipo': None,
                        'tipo_display': None,
                        'categoria_concepto': _categoria_concepto_desglose(concepto=linea['concepto']),
                        'mes': mes,
                        'anio': anio,
                        'mes_display': (MESES_ES[mes - 1] if mes else None) or linea.get('descripcion'),
                        'origen': 'automatico',
                        'monto_usd': linea['monto_usd'],
                        'monto_ves': linea['monto_ves'],
                    })
                continue

            manuales = list(pago.clasificaciones_manuales.all())
            if manuales:
                for m in manuales:
                    monto_usd = m.monto_usd or Decimal('0')
                    tasa = pago.tasa_aplicada or Decimal('0')
                    filas.append({
                        **base,
                        'concepto': None,
                        'concepto_display': None,
                        'tipo': m.tipo,
                        'tipo_display': m.get_tipo_display(),
                        'categoria_concepto': _categoria_concepto_desglose(tipo=m.tipo),
                        'mes': m.mes,
                        'anio': m.anio,
                        'mes_display': MESES_ES[m.mes - 1] if m.mes else None,
                        'origen': 'manual',
                        'monto_usd': str(monto_usd.quantize(Decimal('0.01'))),
                        'monto_ves': str((monto_usd * tasa).quantize(Decimal('0.01'))),
                    })
                continue

            monto_usd = pago.monto_usd or Decimal('0')
            filas.append({
                **base,
                'concepto': pago.concepto,
                'concepto_display': pago.get_concepto_display(),
                'tipo': None,
                'tipo_display': None,
                'categoria_concepto': _categoria_concepto_desglose(concepto_pago=pago.concepto),
                'mes': None,
                'anio': None,
                'mes_display': None,
                'origen': 'sin_clasificar',
                'monto_usd': str(monto_usd.quantize(Decimal('0.01'))),
                'monto_ves': str(pago.monto_ves.quantize(Decimal('0.01'))) if pago.monto_ves else str((monto_usd * (pago.tasa_aplicada or Decimal('0'))).quantize(Decimal('0.01'))),
            })

        concepto_filtro = request.query_params.get('concepto')
        if concepto_filtro and concepto_filtro != 'todos':
            if concepto_filtro not in CATEGORIAS_CONCEPTO_DESGLOSE:
                return Response(
                    {'error': f"concepto inválido. Use uno de: {', '.join(CATEGORIAS_CONCEPTO_DESGLOSE)}, todos."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            filas = [f for f in filas if f['categoria_concepto'] == concepto_filtro]

        # 'sin_banco' filtra pagos sin banco_receptor (Efectivo USD/Bs., que no
        # pasan por ninguna cuenta bancaria). Cualquier otro valor debe ser el
        # id de un BancoInstitucional existente.
        banco_filtro = request.query_params.get('banco')
        if banco_filtro and banco_filtro != 'todos':
            if banco_filtro == 'sin_banco':
                filas = [f for f in filas if f['banco_receptor_id'] is None]
            else:
                try:
                    banco_id = int(banco_filtro)
                except (TypeError, ValueError):
                    return Response({'error': "banco inválido. Use el id de un banco, 'sin_banco' o 'todos'."}, status=status.HTTP_400_BAD_REQUEST)
                if not BancoInstitucional.objects.filter(id=banco_id).exists():
                    return Response({'error': 'Banco no encontrado.'}, status=status.HTTP_400_BAD_REQUEST)
                filas = [f for f in filas if f['banco_receptor_id'] == banco_id]

        # 'estado' filtra por el estado de clasificación de la OPERACIÓN dueña
        # de cada fila (mismo criterio que la tabla en pantalla) — antes este
        # endpoint no aceptaba este parámetro y el Excel/PDF siempre imprimía
        # todas las filas del rango, sin importar qué estado hubiera elegido
        # el contador en la pantalla de Clasificación de Pagos.
        estado_filtro = request.query_params.get('estado', 'todos')
        estados_validos = ('todos', '', 'sin_clasificar', 'parcial', 'completo_automatico', 'completo_manual')
        if estado_filtro not in estados_validos:
            return Response(
                {'error': f"estado inválido. Use uno de: {', '.join(v for v in estados_validos if v)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if estado_filtro not in ('todos', ''):
            estados_por_operacion = _estados_por_operacion({f['operacion_uuid'] for f in filas})
            filas = [
                f for f in filas
                if _estado_coincide(estado_filtro, estados_por_operacion.get(f['operacion_uuid'], 'sin_clasificar'))
            ]

        return Response({'total_filas': len(filas), 'results': filas})


class ResumenConciliacionView(APIView):
    """
    Resumen de transacciones agrupado y paginado por REPRESENTANTE (no por pago
    suelto ni por alumno), pensado para el checklist de conciliación con
    comprobantes físicos.

    Se agrupa por representante — y no por alumno — porque una misma operación
    (un solo comprobante físico) puede cubrir a varios hermanos del mismo
    representante (ver validación en PagoCreateSerializer: todos los alumnos
    de una transacción deben pertenecer al mismo representante). Agrupar por
    alumno partiría esa operación entre varias secciones.

    Los representantes se ordenan por 'orden de llegada' (fecha del primer
    pago del representante dentro del rango), y la paginación avanza de a
    page_size representantes, trayendo TODOS los pagos de sus alumnos en el
    rango (sin recortar a un tope fijo de filas como pagos/lista/).

    Parámetros:
      fecha_desde, fecha_hasta (default: hoy)
      buscar: nombre/apellido/cédula del alumno o del representante, o
              referencia — busca sobre TODO el rango (no solo la página
              cargada) y, si un representante matchea por cualquiera de sus
              pagos, se muestran todos sus pagos del rango.
      metodo_pago, estatus: filtros exactos, aplican a los pagos mostrados.
      banco: id de BancoInstitucional, o 'sin_banco' para Efectivo USD/Bs.
             (no tienen banco_receptor) — aplica a los pagos mostrados.
      fuera_tolerancia: 'true' para mostrar solo operaciones conciliadas con el
             banco cuya diferencia superó la tolerancia.
      page (default 1), page_size (default 15, máx 50 representantes por página)

    Cada pago incluye `conciliacion_bancaria` (o null) cuando su operación fue
    conciliada contra un estado de cuenta (ver cobranza/conciliacion_semiauto.py).
    """
    permission_classes = [permissions.IsAuthenticated]
    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza', 'cajero')

    def get(self, request):
        from datetime import date

        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not request.user.is_superuser and rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        fecha_desde = request.query_params.get('fecha_desde') or date.today().isoformat()
        fecha_hasta = request.query_params.get('fecha_hasta') or date.today().isoformat()
        buscar = (request.query_params.get('buscar') or '').strip()
        metodo_pago = request.query_params.get('metodo_pago')
        estatus = request.query_params.get('estatus')
        banco_filtro = request.query_params.get('banco')

        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 15))))
        except (ValueError, TypeError):
            page, page_size = 1, 15

        base_qs = filtrar_por_sede(request.user, Pago.objects.filter(
            fecha_pago__date__gte=fecha_desde,
            fecha_pago__date__lte=fecha_hasta,
        ), campo='sede')
        if metodo_pago:
            base_qs = base_qs.filter(metodo_pago=metodo_pago)
        if estatus:
            base_qs = base_qs.filter(estatus=estatus)
        if banco_filtro and banco_filtro != 'todos':
            if banco_filtro == 'sin_banco':
                base_qs = base_qs.filter(banco_receptor__isnull=True)
            else:
                try:
                    banco_id = int(banco_filtro)
                except (TypeError, ValueError):
                    return Response({'error': "banco inválido. Use el id de un banco, 'sin_banco' o 'todos'."}, status=status.HTTP_400_BAD_REQUEST)
                if not BancoInstitucional.objects.filter(id=banco_id).exists():
                    return Response({'error': 'Banco no encontrado.'}, status=status.HTTP_400_BAD_REQUEST)
                base_qs = base_qs.filter(banco_receptor_id=banco_id)

        if str(request.query_params.get('fuera_tolerancia', '')).lower() in ('true', '1', 'si'):
            base_qs = base_qs.filter(
                operacion_uuid__in=ConciliacionBancaria.objects.filter(
                    fuera_tolerancia=True,
                ).values('operacion_uuid')
            )

        qs_busqueda = base_qs
        if buscar:
            qs_busqueda = filtrar_busqueda(qs_busqueda, buscar, [
                'alumno__nombre', 'alumno__apellido', 'alumno__cedula_escolar',
                'alumno__representante__nombre', 'alumno__representante__apellido',
                'alumno__representante__cedula', 'referencia',
            ])

        representantes_ordenados = list(
            qs_busqueda.values('alumno__representante_id')
            .annotate(primer_pago=Min('fecha_pago'))
            .order_by('primer_pago')
        )
        total_representantes = len(representantes_ordenados)
        pagina_representante_ids = [
            r['alumno__representante_id']
            for r in representantes_ordenados[(page - 1) * page_size: page * page_size]
        ]

        # Trae TODOS los pagos del rango para los representantes de esta página
        # (no solo los que matchearon la búsqueda), para no esconder métodos ni
        # alumnos del mismo representante.
        pagos_pagina = list(
            base_qs.filter(alumno__representante_id__in=pagina_representante_ids)
            .select_related('alumno__representante', 'banco_receptor', 'usuario_receptor')
            .order_by('fecha_pago')
        )

        revisado_pago_ids = set(
            LoteRevisionCaja.pagos.through.objects
            .filter(pago_id__in=[p.id for p in pagos_pagina])
            .values_list('pago_id', flat=True)
        )

        serializados = PagoSerializer(
            pagos_pagina, many=True,
            context={'revisado_pago_ids': revisado_pago_ids},
        ).data

        conciliaciones_por_op = {
            c.operacion_uuid: c
            for c in ConciliacionBancaria.objects.filter(
                operacion_uuid__in={p.operacion_uuid for p in pagos_pagina}
            )
        }

        por_representante = {}
        representante_info = {}
        for pago_obj, p in zip(pagos_pagina, serializados):
            conc = conciliaciones_por_op.get(pago_obj.operacion_uuid)
            p['conciliacion_bancaria'] = {
                'id': conc.id,
                'lote_id': conc.lote_id,
                'referencia_banco': conc.referencia_banco,
                'fecha_banco': conc.fecha_banco.isoformat(),
                'monto_banco_ves': str(conc.monto_banco_ves),
                'monto_sistema_ves': str(conc.monto_sistema_ves),
                'diferencia_ves': str(conc.diferencia_ves),
                'fuera_tolerancia': conc.fuera_tolerancia,
                'observacion': conc.observacion,
                # Parte de esta operación cuando la transferencia cubre varias (pago conjunto).
                'monto_operacion_ves': str(conc.monto_operacion_ves),
                'movimiento_id': conc.movimiento_id,
            } if conc else None
            rid = p['representante_id']
            por_representante.setdefault(rid, []).append(p)

            rep = pago_obj.alumno.representante
            if rid not in representante_info:
                representante_info[rid] = {
                    'representante_id': rid,
                    'representante_nombre': f"{rep.nombre} {rep.apellido}".strip(),
                    'representante_cedula': rep.cedula,
                }

        # Los representados se traen TODOS los alumnos activos del representante
        # (no solo los que tienen pagos en el rango filtrado), para que el
        # desglose por representante muestre siempre a todos sus hijos.
        from secretaria.models import Alumno

        alumnos_por_representante = {}
        for a in (
            Alumno.objects.filter(representante_id__in=pagina_representante_ids)
            .order_by('nombre', 'apellido')
        ):
            alumnos_por_representante.setdefault(a.representante_id, []).append({
                'alumno_id': a.id,
                'nombre': a.nombre,
                'apellido': a.apellido,
                'cedula_escolar': a.cedula_escolar,
            })

        resultados = [
            {
                **representante_info.get(rid, {'representante_id': rid, 'representante_nombre': '', 'representante_cedula': ''}),
                'alumnos': alumnos_por_representante.get(rid, []),
                'pagos': por_representante.get(rid, []),
            }
            for rid in pagina_representante_ids
        ]

        return Response({
            'total_representantes': total_representantes,
            'page':          page,
            'page_size':     page_size,
            'total_pages':   max(1, (total_representantes + page_size - 1) // page_size),
            'results':       resultados,
        })


# ──────────────────────────────────────────────────────────────────────────────
# LOTES DE REVISIÓN DE CAJA (conciliación con comprobantes físicos)
# ──────────────────────────────────────────────────────────────────────────────

class LoteRevisionCajaListCreateView(APIView):
    """
    GET:  historial de lotes de conciliación finalizados (más recientes primero).
    POST: finaliza un nuevo lote con las operaciones marcadas por el operador.
          Body: { fecha_inicio, fecha_fin, pago_ids: [...], observaciones? }
    """
    permission_classes = [permissions.IsAuthenticated]
    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza', 'cajero')

    def _check_permiso(self, request):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        return request.user.is_superuser or rol in self.ROLES_PERMITIDOS

    def get(self, request):
        if not self._check_permiso(request):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        lotes = LoteRevisionCaja.objects.select_related('usuario').filter(estado='finalizado')[:100]
        return Response(LoteRevisionCajaSerializer(lotes, many=True).data)

    @transaction.atomic
    def post(self, request):
        if not self._check_permiso(request):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        pago_ids = request.data.get('pago_ids') or []
        fecha_inicio = request.data.get('fecha_inicio')
        fecha_fin = request.data.get('fecha_fin')

        if not pago_ids:
            return Response(
                {'error': 'Debe marcar al menos una transacción antes de finalizar.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not fecha_inicio or not fecha_fin:
            return Response(
                {'error': 'fecha_inicio y fecha_fin son requeridas.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pagos = filtrar_por_sede(request.user, Pago.objects.filter(id__in=pago_ids), campo='sede')
        if not pagos.exists():
            return Response({'error': 'Las transacciones indicadas no existen.'}, status=status.HTTP_400_BAD_REQUEST)

        observaciones = request.data.get('observaciones') or ''

        # Si el usuario tiene un lote abierto (conciliación semiautomática),
        # el checklist manual suma sus pagos a ESE lote y lo finaliza: no se
        # crea un lote paralelo.
        lote = LoteRevisionCaja.objects.select_for_update().filter(
            usuario=request.user, estado='abierto',
        ).first()
        if lote:
            from datetime import date
            lote.pagos.add(*pagos)
            if observaciones:
                lote.observaciones = (
                    f'{lote.observaciones}\n{observaciones}'.strip()
                    if lote.observaciones else observaciones
                )
            agg = lote.pagos.aggregate(mn=Min('fecha_pago'), mx=Max('fecha_pago'))
            lote.fecha_inicio = min(
                date.fromisoformat(str(fecha_inicio)[:10]),
                timezone.localtime(agg['mn']).date(),
            )
            lote.fecha_fin = max(
                date.fromisoformat(str(fecha_fin)[:10]),
                timezone.localtime(agg['mx']).date(),
            )
            lote.estado = 'finalizado'
            lote.save()
        else:
            lote = LoteRevisionCaja.objects.create(
                fecha_inicio=fecha_inicio,
                fecha_fin=fecha_fin,
                usuario=request.user,
                observaciones=observaciones,
            )
            lote.pagos.set(pagos)

        return Response(LoteRevisionCajaSerializer(lote).data, status=status.HTTP_201_CREATED)


class LoteRevisionCajaDetailView(APIView):
    """Detalle de un lote de conciliación ya finalizado, incluyendo sus transacciones."""
    permission_classes = [permissions.IsAuthenticated]
    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza', 'cajero')

    def get(self, request, pk):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not request.user.is_superuser and rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        try:
            lote = LoteRevisionCaja.objects.select_related('usuario').get(pk=pk)
        except LoteRevisionCaja.DoesNotExist:
            return Response({'error': 'Lote no encontrado.'}, status=status.HTTP_404_NOT_FOUND)

        pagos = filtrar_por_sede(
            request.user, lote.pagos.select_related('alumno', 'banco_receptor', 'usuario_receptor'), campo='sede'
        ).order_by('-fecha_pago')

        data = LoteRevisionCajaSerializer(lote).data
        data['pagos'] = PagoSerializer(
            pagos, many=True,
            context={'revisado_pago_ids': set(p.id for p in pagos)},
        ).data
        from .conciliacion_semiauto import serializar_conciliacion
        data['conciliaciones'] = [
            serializar_conciliacion(c)
            for c in lote.conciliaciones.select_related('banco').order_by('creado_en')
        ]
        return Response(data)


class ExtraerPdfConciliacionView(APIView):
    """
    Extrae la tabla de un estado de cuenta bancario en PDF (cualquier banco)
    y la devuelve como filas crudas para que el frontend (bankParsers.js)
    haga la misma detección de columnas que ya usa para Excel/CSV.
    """
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser]
    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza', 'cajero')
    TAMANO_MAXIMO_MB = 10

    def post(self, request):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not request.user.is_superuser and rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        archivo = request.FILES.get('archivo')
        if not archivo:
            return Response({'error': 'Debe adjuntar un archivo PDF.'}, status=status.HTTP_400_BAD_REQUEST)
        if not archivo.name.lower().endswith('.pdf'):
            return Response({'error': 'El archivo debe ser un PDF.'}, status=status.HTTP_400_BAD_REQUEST)
        if archivo.size > self.TAMANO_MAXIMO_MB * 1024 * 1024:
            return Response(
                {'error': f'El archivo excede el tamaño máximo de {self.TAMANO_MAXIMO_MB}MB.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            filas = extraer_tabla_pdf(archivo)
        except PdfSinTablaError as e:
            return Response({'error': str(e)}, status=422)
        except Exception:
            logger.exception('Error al procesar PDF de conciliación')
            return Response(
                {'error': 'No se pudo procesar el PDF. Verifica que no esté dañado o protegido con contraseña.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({'rows': filas})


# ──────────────────────────────────────────────────────────────────────────────
# PUNTUALIDAD DE PAGOS (atrasado / a tiempo / adelantado)
# ──────────────────────────────────────────────────────────────────────────────

class MensualidadesPuntualidadView(APIView):
    """
    Clasifica las mensualidades pagadas según cuándo se abonaron respecto
    al mes que corresponden:
      - adelantado: fecha_pago antes del mes de la mensualidad
      - a_tiempo:   fecha_pago dentro del mismo mes
      - atrasado:   fecha_pago después del mes de la mensualidad

    Parámetros:
      granularidad: 'dia' | 'mes' | 'anio'  (default: 'anio')
      fecha:  YYYY-MM-DD  (para granularidad=dia, default: hoy)
      anio:   YYYY        (para granularidad=mes o anio, default: año actual)
      mes:    1..12       (para granularidad=mes, default: mes actual)
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from django.db.models import (
            Case, When, Value, CharField, Count,
            ExpressionWrapper, IntegerField, F,
        )
        from django.db.models.functions import ExtractMonth, ExtractYear
        from datetime import date as _date, datetime

        granularidad = request.query_params.get('granularidad', 'anio')
        anio_param   = request.query_params.get('anio')
        mes_param    = request.query_params.get('mes')
        fecha_param  = request.query_params.get('fecha')

        hoy = _date.today()
        qs  = filtrar_por_sede(
            request.user,
            Mensualidad.objects.filter(pagado=True, fecha_pago__isnull=False),
            campo='alumno__sede',
        )

        if granularidad == 'dia':
            if fecha_param:
                try:
                    fecha = datetime.strptime(fecha_param, '%Y-%m-%d').date()
                except ValueError:
                    return Response({"error": "Formato de fecha inválido. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
            else:
                fecha = hoy
            qs = qs.filter(fecha_pago__date=fecha)

        elif granularidad == 'mes':
            try:
                anio = int(anio_param) if anio_param else hoy.year
                mes  = int(mes_param)  if mes_param  else hoy.month
                if not (1 <= mes <= 12):
                    raise ValueError
            except (ValueError, TypeError):
                return Response({"error": "anio y mes deben ser enteros válidos."}, status=status.HTTP_400_BAD_REQUEST)
            # Filtra por el período de la mensualidad, no por cuándo se pagó.
            # Así los adelantados aparecen en el mes al que corresponden.
            qs = qs.filter(anio=anio, mes=mes)

        else:  # anio
            try:
                anio = int(anio_param) if anio_param else hoy.year
            except (ValueError, TypeError):
                return Response({"error": "anio debe ser un entero."}, status=status.HTTP_400_BAD_REQUEST)
            # Ídem: filtra por el año de la mensualidad, no el año de pago.
            qs = qs.filter(anio=anio)

        qs = qs.annotate(
            payment_ym=ExpressionWrapper(
                ExtractYear('fecha_pago') * 12 + ExtractMonth('fecha_pago'),
                output_field=IntegerField(),
            ),
            due_ym=ExpressionWrapper(
                F('anio') * 12 + F('mes'),
                output_field=IntegerField(),
            ),
        ).annotate(
            tipo_pago=Case(
                When(payment_ym__lt=F('due_ym'), then=Value('adelantado')),
                When(payment_ym=F('due_ym'),     then=Value('a_tiempo')),
                default=Value('atrasado'),
                output_field=CharField(max_length=20),
            )
        )

        counts = {row['tipo_pago']: row['count'] for row in
                  qs.values('tipo_pago').annotate(count=Count('id'))}

        total      = sum(counts.values())
        atrasado   = counts.get('atrasado',   0)
        a_tiempo   = counts.get('a_tiempo',   0)
        adelantado = counts.get('adelantado', 0)

        return Response({
            'total':      total,
            'atrasado':   atrasado,
            'a_tiempo':   a_tiempo,
            'adelantado': adelantado,
        })


class RepresentantesResumenFinancieroView(APIView):
    """
    Deuda pendiente actual, meses adeudados y teléfono de un grupo de
    representantes, identificados por su id. Usado por el reporte impreso
    de "Transacciones Detalladas" para mostrar, junto a los pagos de cada
    representante, su situación financiera al momento de imprimir.

    Reutiliza `annotate_mora_detalle` (misma fuente de verdad que Morosos)
    pero sin filtrar por en_mora=True, ya que aquí interesan también los
    representantes solventes (deuda en 0).
    """
    permission_classes = [permissions.IsAuthenticated]
    ROLES_PERMITIDOS = ('director', 'sistemas', 'administrador', 'cobranza', 'cajero')

    def get(self, request):
        from secretaria.models import Alumno, Representante
        from .mora import annotate_mora_detalle, enriquecer_monto_adeudado_con_recargo

        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not request.user.is_superuser and rol not in self.ROLES_PERMITIDOS:
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)

        ids_param = request.query_params.get('representante_ids', '')
        try:
            representante_ids = [int(x) for x in ids_param.split(',') if x.strip()]
        except ValueError:
            return Response({'error': 'representante_ids inválido.'}, status=status.HTTP_400_BAD_REQUEST)

        if not representante_ids:
            return Response({})

        hoy = timezone.localdate()
        alumnos_activos = filtrar_por_sede(
            request.user,
            Alumno.objects.filter(representante_id__in=representante_ids, activo=True),
            campo='sede',
        )
        alumnos_no_becados = alumnos_activos.exclude(estatus_financiero='becado')
        qs = enriquecer_monto_adeudado_con_recargo(
            annotate_mora_detalle(alumnos_no_becados, hoy), hoy
        )

        por_representante = {}
        for a in qs:
            acc = por_representante.setdefault(
                a.representante_id, {
                    'monto_adeudado': Decimal('0.00'),
                    'monto_solvencia_adeudado': Decimal('0.00'),
                    'monto_proyecto_inversion_adeudado': Decimal('0.00'),
                    'meses_adeudados': 0,
                },
            )
            acc['monto_adeudado'] += a.monto_adeudado
            acc['monto_solvencia_adeudado'] += a.monto_solvencia_adeudado
            # Cargo por representante: se toma una sola vez aunque tenga varios hijos.
            acc['monto_proyecto_inversion_adeudado'] = max(
                acc['monto_proyecto_inversion_adeudado'], a.monto_proyecto_inversion_adeudado
            )
            acc['meses_adeudados'] += a.meses_adeudados

        alumnos_por_representante = {}
        for a in alumnos_activos.order_by('nombre', 'apellido'):
            alumnos_por_representante.setdefault(a.representante_id, []).append(
                f"{a.nombre} {a.apellido}".strip()
            )

        resultado = {}
        for r in Representante.objects.filter(id__in=representante_ids):
            acc = por_representante.get(r.id, {
                'monto_adeudado': Decimal('0.00'),
                'monto_solvencia_adeudado': Decimal('0.00'),
                'monto_proyecto_inversion_adeudado': Decimal('0.00'),
                'meses_adeudados': 0,
            })
            total_rep = (
                acc['monto_adeudado']
                + acc['monto_solvencia_adeudado']
                + acc['monto_proyecto_inversion_adeudado']
            )
            resultado[str(r.id)] = {
                'representante_id': r.id,
                'nombre': f"{r.nombre} {r.apellido}".strip(),
                'cedula': r.cedula,
                'telefono': r.telefono,
                'monto_adeudado': str(total_rep),
                'monto_solvencia_adeudado': str(acc['monto_solvencia_adeudado']),
                'monto_proyecto_inversion_adeudado': str(acc['monto_proyecto_inversion_adeudado']),
                'meses_adeudados': acc['meses_adeudados'],
                'alumnos': alumnos_por_representante.get(r.id, []),
            }
        return Response(resultado)


# ──────────────────────────────────────────────────────────────────────────────
# MOROSOS DINÁMICO — calculado desde mensualidades, sin depender de Celery
# ──────────────────────────────────────────────────────────────────────────────

class ListaMorososView(APIView):
    """
    Devuelve en tiempo real los alumnos con mensualidades vencidas.
    No usa el campo estatus_financiero (que depende de Celery) sino que
    consulta directamente las mensualidades para determinar mora:

      - Vencidas:   mensualidades de meses anteriores sin pagar.
      - Mes actual: sin pagar y hoy > dia_limite_pago del alumno.
      - Inscripción/solvencia impagas también cuentan como mora (ver cobranza/mora.py).

    Incluye monto_adeudado, meses_adeudados, monto_solvencia_adeudado y
    monto_proyecto_inversion_adeudado (estos dos últimos aparte, sin sumarse
    a monto_adeudado) por alumno, sin N+1 queries.

    Solo personal de cobranza/caja (EsPersonalCobranza): la secretaria no
    cobra y no debe ver montos adeudados.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    @staticmethod
    def _build_qs(hoy, buscar='', user=None):
        from secretaria.models import Alumno
        from .mora import annotate_mora_detalle

        # Criterio de mora centralizado en cobranza/mora.py (fuente de verdad única
        # compartida con la tarea Celery y el módulo de alumnos).
        from .saldos_recargos_convenio import penalidades_pendientes
        anclas = penalidades_pendientes(hoy).values_list('alumno_imputado_id', flat=True)
        alumnos_base = filtrar_por_sede(
            user, Alumno.todos.filter((Q(activo=True) & ~Q(estatus_financiero='becado')) | Q(id__in=anclas)), campo='sede'
        )
        qs = (
            annotate_mora_detalle(alumnos_base, hoy)
            .filter(en_mora=True)
            .select_related('representante')
            .order_by('-monto_adeudado', 'apellido', 'nombre')
        )

        from django.db.models import BooleanField, Case, F, Value, When
        qs = qs.annotate(
            _solo_penalidades_convenio=Case(When(activo=False, then=Value(True)), default=Value(False), output_field=BooleanField()),
            **{campo: Case(When(activo=False, then=Value(Decimal('0.00'))), default=F(campo))
               for campo in ('monto_adeudado', 'monto_solvencia_adeudado', 'monto_proyecto_inversion_adeudado')},
        )
        if buscar:
            qs = filtrar_busqueda(qs, buscar, [
                'nombre', 'apellido', 'cedula_escolar',
                'representante__nombre', 'representante__apellido', 'representante__cedula',
            ])
        return qs

    def get(self, request):
        from decimal import Decimal
        from django.db.models import Sum
        from .mora import calcular_dias_atraso, enriquecer_monto_adeudado_con_recargo
        from .recargos import calcular_recargos_para_alumnos
        hoy    = timezone.localdate()
        buscar = request.query_params.get('buscar', '').strip()
        orden  = request.query_params.get('orden', '').strip()
        qs     = self._build_qs(hoy, buscar, user=request.user)

        if orden in ('dias_atraso', '-dias_atraso'):
            # Más antiguo (menor anio/mes/venc) = más días de atraso.
            from django.db.models import F as _F
            if orden == '-dias_atraso':
                qs = qs.order_by(
                    _F('_anio_mensualidad_mas_antigua').asc(nulls_last=True),
                    _F('_mes_mensualidad_mas_antigua').asc(nulls_last=True),
                    _F('_venc_mensualidad_mas_antigua').asc(nulls_last=True),
                    '-monto_adeudado', 'apellido', 'nombre',
                )
            else:
                qs = qs.order_by(
                    _F('_anio_mensualidad_mas_antigua').desc(nulls_first=True),
                    _F('_mes_mensualidad_mas_antigua').desc(nulls_first=True),
                    _F('_venc_mensualidad_mas_antigua').desc(nulls_first=True),
                    '-monto_adeudado', 'apellido', 'nombre',
                )

        # Totales sobre el queryset completo (no solo la página actual), para
        # que las tarjetas de resumen financiero no queden truncadas al paginar.
        agregados = qs.aggregate(
            total_deuda_usd=Sum('monto_adeudado'),
            total_solvencia_usd=Sum('monto_solvencia_adeudado'),
        )
        # Cargos especiales (Proyecto de Inversión y otros bloqueantes) son por
        # REPRESENTANTE: se deduplica por representante_id para no multiplicar
        # la deuda familiar por la cantidad de hijos en el queryset.
        from django.db.models import DecimalField as _DecField, F, Value as _Val
        from django.db.models.functions import Greatest as _Greatest
        rep_ids = list(
            qs.filter(activo=True, representante_id__isnull=False)
            .values_list('representante_id', flat=True).distinct()
        )
        total_proyecto_inversion_usd = Decimal('0.00')
        if rep_ids:
            zero_dec = _Val(Decimal('0.00'), output_field=_DecField(max_digits=10, decimal_places=2))
            total_proyecto_inversion_usd = (
                CuotaProyectoInversion.objects.filter(
                    representante_id__in=rep_ids,
                    pagado=False,
                    tipo_concepto__bloquea_inscripcion=True,
                ).aggregate(
                    total=Sum(_Greatest(F('monto_usd') - F('monto_pagado'), zero_dec))
                )['total'] or Decimal('0.00')
            )
        # El total agregado se calcula sobre SQL puro (Sum), así que el
        # recargo (calculado en Python) se suma aparte sobre TODOS los
        # alumno_id filtrados, no solo los de la página actual.
        todos_los_ids = list(qs.values_list('id', flat=True))
        recargos_totales = calcular_recargos_para_alumnos(list(qs.filter(activo=True).values_list('id', flat=True)), hoy)
        total_recargo_usd = sum(recargos_totales.values(), Decimal('0.00'))
        from .saldos_recargos_convenio import saldos_penalidades_por_alumno
        total_penalidades = sum(saldos_penalidades_por_alumno(todos_los_ids, hoy).values(), Decimal('0.00'))

        paginator = StandardResultsPagination()
        pagina = paginator.paginate_queryset(qs, request, view=self)
        pagina = enriquecer_monto_adeudado_con_recargo(pagina, hoy)

        # Cobranza Inteligente: etapa más avanzada por alumno, solo si su sede
        # tiene el módulo encendido (apagado => la respuesta no cambia).
        from .ciclos import etapa_mas_avanzada_por_alumno
        from .inteligente import sedes_con_inteligente_activa
        etapas = etapa_mas_avanzada_por_alumno(pagina)

        results = [
            {
                'id':              a.id,
                'cedula_escolar':  a.cedula_escolar,
                'nombre':          a.nombre,
                'apellido':        a.apellido,
                'genero':          a.genero,
                'grado_seccion':   a.grado_seccion,
                'representante': {
                    'nombre':   a.representante.nombre,
                    'apellido': a.representante.apellido,
                    'cedula':   a.representante.cedula,
                    'telefono': a.representante.telefono,
                } if a.representante else None,
                'monto_adeudado':            str(a.monto_adeudado),
                'monto_adeudado_capital':    str(a.monto_adeudado_capital),
                'monto_penalidades_convenio': str(a.monto_penalidades_convenio),
                'meses_adeudados':            a.meses_adeudados,
                'monto_solvencia_adeudado':   str(a.monto_solvencia_adeudado),
                'monto_proyecto_inversion_adeudado': str(a.monto_proyecto_inversion_adeudado),
                'dias_atraso':                calcular_dias_atraso(a, hoy),
                'etapa_cobranza':             etapas.get(a.id),
            }
            for a in pagina
        ]
        response = paginator.get_paginated_response(results)
        response.data['cobranza_inteligente'] = bool(sedes_con_inteligente_activa())
        response.data['total_deuda_usd'] = str((agregados['total_deuda_usd'] or Decimal('0.00')) + total_recargo_usd + total_penalidades)
        response.data['total_penalidades_convenio_usd'] = str(total_penalidades)
        response.data['total_solvencia_usd'] = str(agregados['total_solvencia_usd'] or 0)
        response.data['total_proyecto_inversion_usd'] = str(total_proyecto_inversion_usd)
        return response


class ExportarMorososExcelView(APIView):
    """
    Exporta la lista dinámica de morosos a Excel usando la misma lógica
    que ListaMorososView — sin depender de estatus_financiero.
    """
    permission_classes = [permissions.IsAuthenticated, EsPersonalCobranza]

    def get(self, request):
        from cobranza.exports import ExcelExporter
        from .mora import enriquecer_monto_adeudado_con_recargo

        hoy    = timezone.localdate()
        buscar = request.query_params.get('buscar', '').strip()
        qs     = ListaMorososView._build_qs(hoy, buscar, user=request.user)
        # ExcelExporter itera el queryset directamente (no pagina), así que
        # se materializa completo para poder enriquecerlo con el recargo.
        qs = enriquecer_monto_adeudado_con_recargo(list(qs), hoy)

        columns = [
            ('Nombre',              'nombre'),
            ('Apellido',            'apellido'),
            ('Cédula Escolar',      'cedula_escolar'),
            ('Grado / Sección',     'grado_seccion'),
            ('Representante',       lambda a: f"{a.representante.nombre} {a.representante.apellido}" if a.representante else ''),
            ('Tel. Representante',  lambda a: a.representante.telefono if a.representante else ''),
            ('Meses Adeudados',     'meses_adeudados'),
            ('Monto Adeudado (USD)','monto_adeudado'),
            ('Solvencia Adeudada (USD)', 'monto_solvencia_adeudado'),
            ('Proyecto de Inversión Adeudado (USD)', 'monto_proyecto_inversion_adeudado'),
        ]
        return ExcelExporter.export(qs, columns, f'morosos_{hoy}')


# ──────────────────────────────────────────────────────────────────────────────
# CONFIG NOMINA — almacenada en ParametroGlobal, no en localStorage del cliente
# ──────────────────────────────────────────────────────────────────────────────
import json as _json

class ConfigNominaView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]
    CLAVE = 'NOMINA_CONFIG_JSON'

    def get(self, request):
        param = ParametroGlobal.objects.filter(clave=self.CLAVE).first()
        if not param or not param.valor:
            return Response({})
        try:
            return Response(_json.loads(param.valor))
        except Exception:
            return Response({})

    def put(self, request):
        valor = _json.dumps(request.data)
        ParametroGlobal.objects.update_or_create(
            clave=self.CLAVE,
            defaults={'valor': valor, 'descripcion': 'Configuracion cesta ticket y nomina'},
        )
        return Response(request.data)


# ──────────────────────────────────────────────────────────────────────────────
# SOLVENCIA DEL REPRESENTANTE
# ──────────────────────────────────────────────────────────────────────────────

class ConsultaSolvenciaView(APIView):
    """Busca la solvencia de un representante por su cédula. Es intransferible:
    solo existe (o no) una por representante, nunca por alumno."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        cedula = (request.query_params.get('cedula') or '').strip()
        if not cedula:
            return Response({"error": "Debe indicar la cédula del representante."}, status=status.HTTP_400_BAD_REQUEST)

        from secretaria.models import Representante
        representante = Representante.objects.filter(cedula=cedula).first()
        if not representante:
            return Response({"error": "No existe ningún representante con esa cédula."}, status=status.HTTP_404_NOT_FOUND)

        # No solo lee: también verifica en este momento si el representante ya
        # cumple el criterio (proyecto de inversión + inscripción pagados, sin
        # mora) y, de ser así, la emite. Esto cubre a quienes completaron su
        # pago antes de que existiera este mecanismo automático, o cuyo pago
        # se registró por una vía que no pasó por RegistrarPagoView.
        solvencia = generar_o_verificar_solvencia(representante)
        if not solvencia:
            return Response({
                "tiene_solvencia": False,
                "representante_cedula": representante.cedula,
                "representante_nombre": f"{representante.nombre} {representante.apellido}".strip(),
            }, status=status.HTTP_200_OK)

        data = SolvenciaRepresentanteSerializer(solvencia).data
        data["tiene_solvencia"] = True
        return Response(data, status=status.HTTP_200_OK)


class EmitirSolvenciaManualView(APIView):
    """Emisión manual de solvencia — exclusiva del rol Director. No valida
    elegibilidad automática (mora/pagos): es una excepción bajo su criterio."""
    permission_classes = [permissions.IsAuthenticated, IsDirector]

    def post(self, request):
        cedula = (request.data.get('cedula') or '').strip()
        observaciones = request.data.get('observaciones', '') or ''
        if not cedula:
            return Response({"error": "Debe indicar la cédula del representante."}, status=status.HTTP_400_BAD_REQUEST)

        from secretaria.models import Representante
        representante = Representante.objects.filter(cedula=cedula).first()
        if not representante:
            return Response({"error": "No existe ningún representante con esa cédula."}, status=status.HTTP_404_NOT_FOUND)

        solvencia, creada = emitir_solvencia_manual(representante, request.user, observaciones=observaciones)

        LogAuditoria.objects.create(
            usuario=request.user,
            accion="EMISION_SOLVENCIA_MANUAL",
            modulo="COBRANZA",
            detalles={
                "representante_cedula": representante.cedula,
                "numero_solvencia": solvencia.numero,
                "ya_existia": not creada,
                "observaciones": observaciones,
            }
        )

        data = SolvenciaRepresentanteSerializer(solvencia).data
        data["ya_existia"] = not creada
        return Response(data, status=status.HTTP_200_OK if not creada else status.HTTP_201_CREATED)


# ──────────────────────────────────────────────────────────────────────────────
# REPORTE DE COSTO DE BECAS
# ──────────────────────────────────────────────────────────────────────────────
class ReporteCostoBecasView(APIView):
    """
    Costo total exonerado por becas del período escolar activo (o el
    indicado por ?periodo_escolar=), agregado por tipo y por grado, con
    detalle fila a fila para el export a Excel del frontend (ver
    cobranza/services.py::reporte_costo_becas). Mismo criterio de acceso
    que otorgar/revocar becas: solo director/administrador/sistemas.
    """
    permission_classes = [permissions.IsAuthenticated, IsSystemAdminOrDirector]

    def get(self, request):
        periodo_escolar = request.query_params.get('periodo_escolar')
        return Response(reporte_costo_becas(periodo_escolar))


class ConfiguracionCobranzaInteligenteView(APIView):
    """
    Toggle de Cobranza Inteligente (PLAN_COBRANZA_INTELIGENTE.md §3).

    GET   ?sede=<id> -> estado (cualquier usuario autenticado; el frontend lo
                        usa para mostrar u ocultar las pantallas del módulo).
    PATCH ?sede=<id> -> cambia activo / modo_sombra / etapas_envio_activas.
                        Solo director o sistemas (igual que el módulo de
                        Configuración donde vive el toggle); cada cambio queda
                        en LogAuditoria.
    """
    ROLES_EDICION = ('director', 'sistemas')
    permission_classes = [permissions.IsAuthenticated]

    def _config(self, request):
        from .inteligente import obtener_configuracion
        sede_id = request.query_params.get('sede') or None
        if sede_id is not None:
            try:
                sede_id = int(sede_id)
            except ValueError:
                return None, Response({'detail': 'Sede inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        permitidas = sedes_permitidas_ids(request.user)
        if permitidas is not None and sede_id not in permitidas:
            return None, Response({'detail': 'No encontrado.'}, status=status.HTTP_404_NOT_FOUND)
        return obtener_configuracion(sede_id), None

    @staticmethod
    def _serializar(cfg):
        from .inteligente import corte_global_activo
        return {
            'sede': cfg.sede_id,
            'activo': cfg.activo,
            'modo_sombra': cfg.modo_sombra,
            'etapas_envio_activas': cfg.etapas_envio_activas,
            'corte_global': corte_global_activo(),
            'efectivo': cfg.activo and not corte_global_activo(),
            'activado_por': cfg.activado_por.get_username() if cfg.activado_por_id else None,
            'activado_en': cfg.activado_en,
        }

    def get(self, request):
        cfg, error = self._config(request)
        return error or Response(self._serializar(cfg))

    def patch(self, request):
        rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
        if not (request.user.is_superuser or rol in self.ROLES_EDICION):
            return Response({'detail': 'No tienes permiso para cambiar Cobranza Inteligente.'},
                            status=status.HTTP_403_FORBIDDEN)
        cfg, error = self._config(request)
        if error:
            return error

        etapas = request.data.get('etapas_envio_activas')
        if etapas is not None:
            validas = cfg.ETAPAS
            if not isinstance(etapas, list) or any(e not in validas for e in etapas):
                return Response({'detail': f'Etapas válidas: {", ".join(validas)}.'},
                                status=status.HTTP_400_BAD_REQUEST)

        anterior = {'activo': cfg.activo, 'modo_sombra': cfg.modo_sombra,
                    'etapas_envio_activas': list(cfg.etapas_envio_activas)}
        with transaction.atomic():
            if 'activo' in request.data:
                nuevo = bool(request.data['activo'])
                if nuevo and not cfg.activo:
                    cfg.activado_por, cfg.activado_en = request.user, timezone.now()
                cfg.activo = nuevo
            if 'modo_sombra' in request.data:
                cfg.modo_sombra = bool(request.data['modo_sombra'])
            if etapas is not None:
                cfg.etapas_envio_activas = etapas
            cfg.save()
            nuevo_estado = {'activo': cfg.activo, 'modo_sombra': cfg.modo_sombra,
                            'etapas_envio_activas': list(cfg.etapas_envio_activas)}
            if nuevo_estado['activo'] != anterior['activo']:
                from .ciclos import poner_al_dia_sede, registrar_apagado_sede
                if nuevo_estado['activo']:
                    # Puesta al día silenciosa: crea ciclos y recalcula etapas, no envía nada.
                    poner_al_dia_sede(cfg.sede_id, usuario=request.user)
                else:
                    registrar_apagado_sede(
                        cfg.sede_id, usuario=request.user,
                        motivo=str(request.data.get('motivo', ''))[:500])
            if nuevo_estado != anterior:
                LogAuditoria.objects.create(
                    usuario=request.user,
                    accion='COBRANZA_INTELIGENTE_CAMBIO',
                    modulo='COBRANZA',
                    detalles={'sede': cfg.sede_id, 'anterior': anterior, 'nuevo': nuevo_estado,
                              'motivo': str(request.data.get('motivo', ''))[:500]},
                )
        return Response(self._serializar(cfg))


class HistorialCobranzaInteligenteView(ConfiguracionCobranzaInteligenteView):
    """GET ?sede=<id> -> últimos cambios de configuración (de LogAuditoria)."""

    def get(self, request):
        cfg, error = self._config(request)
        if error:
            return error
        logs = (LogAuditoria.objects.filter(accion='COBRANZA_INTELIGENTE_CAMBIO')
                .select_related('usuario').order_by('-fecha_hora')[:200])
        filas = [
            {'fecha': l.fecha_hora, 'usuario': l.usuario.get_username() if l.usuario_id else None,
             'anterior': l.detalles.get('anterior'), 'nuevo': l.detalles.get('nuevo'),
             'motivo': l.detalles.get('motivo', '')}
            for l in logs if l.detalles.get('sede') == cfg.sede_id
        ][:20]
        return Response({'results': filas})


# ──────────────────────────────────────────────────────────────────────────────
# MÉTRICAS DEL DASHBOARD: RECARGOS Y MOROSIDAD TEMPORAL
# ──────────────────────────────────────────────────────────────────────────────

ROLES_DASHBOARD_FINANCIERO = ('director', 'administrador', 'cobranza', 'sistemas', 'directivo_red')


def _sin_permiso_dashboard_financiero(request):
    rol = getattr(getattr(request.user, 'perfil', None), 'rol', '')
    return not request.user.is_superuser and rol not in ROLES_DASHBOARD_FINANCIERO


class DashboardRecargosView(APIView):
    """GET /api/cobranza/dashboard/recargos/?periodo=mes|anio_escolar|hoy"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _sin_permiso_dashboard_financiero(request):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        from .metricas_dashboard import calcular_metricas_recargos

        periodo = request.query_params.get('periodo', 'mes')
        data = calcular_metricas_recargos(request.user, periodo=periodo)
        return Response(data)


class DashboardMorosidadView(APIView):
    """GET /api/cobranza/dashboard/morosidad/?granularidad=mes|semana|dia&dias=30&semanas=12&mes=&anio="""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _sin_permiso_dashboard_financiero(request):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        from .metricas_dashboard import calcular_indice_morosidad

        granularidad = request.query_params.get('granularidad', 'mes')

        def _parse_int(param):
            raw = request.query_params.get(param)
            if not raw:
                return None
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None

        dias = _parse_int('dias') or 30
        semanas = _parse_int('semanas') or 12
        mes = _parse_int('mes')
        anio = _parse_int('anio')
        if mes is not None and not (1 <= mes <= 12):
            mes = None
        if anio is not None and not (2000 <= anio <= 2100):
            anio = None

        data = calcular_indice_morosidad(
            request.user,
            granularidad=granularidad,
            dias=dias,
            semanas=semanas,
            mes=mes,
            anio=anio,
        )
        return Response(data)


class DashboardTendenciaRecaudacionView(APIView):
    """GET /api/cobranza/dashboard/tendencia-recaudacion/?meses=6&sede=<id>"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _sin_permiso_dashboard_financiero(request):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        from .metricas_dashboard import calcular_tendencia_recaudacion

        sede_id = resolver_sede_filtro(request.user, request.query_params.get('sede'))
        raw_meses = request.query_params.get('meses')
        try:
            meses = int(raw_meses) if raw_meses else 6
        except (TypeError, ValueError):
            meses = 6

        data = calcular_tendencia_recaudacion(
            request.user,
            meses=meses,
            sede_id=sede_id,
        )
        return Response(data)


class DashboardAgingView(APIView):
    """GET /api/cobranza/dashboard/aging/?sede=<id>&grado=<str>"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if _sin_permiso_dashboard_financiero(request):
            return Response({'error': 'Sin permiso.'}, status=status.HTTP_403_FORBIDDEN)
        from .metricas_dashboard import calcular_aging_cartera

        sede_id = resolver_sede_filtro(request.user, request.query_params.get('sede'))
        grado = (request.query_params.get('grado') or '').strip() or None

        data = calcular_aging_cartera(
            request.user,
            sede_id=sede_id,
            grado=grado,
        )
        return Response(data)
