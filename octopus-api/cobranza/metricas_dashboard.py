"""
Métricas agregadas para el Panel de control (Dashboard principal):
  1. Cobro de recargos por pago tardío (solo activo si existe una ReglaRecargoPago
     de tipo 'recargo' con activa=True).
  2. Índice de morosidad con serie temporal por mes, semana o día.

Solo lectura sobre modelos existentes (sin migraciones). Reutiliza las fuentes
canónicas del proyecto:
  - cobranza/recargos.py::resolver_recargo + precargar_contexto_recargos
  - cobranza/mora.py::fecha_vencimiento_mensualidad
  - cobranza/permissions.py::filtrar_por_sede
  - cobranza/services.py::configuracion_activa, rango_ano_escolar, meses_ano_escolar
"""
import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from secretaria.models import Alumno

from .models import LineaRecargoPago, Mensualidad, Pago, ReglaRecargoPago
from .mora import fecha_vencimiento_mensualidad
from .permissions import filtrar_por_sede, sedes_permitidas_ids
from .recargos import precargar_contexto_recargos, resolver_recargo
from .services import configuracion_activa, meses_ano_escolar, rango_ano_escolar

ZERO = Decimal('0.00')

MESES_NOMBRE = {
    1: 'Enero', 2: 'Febrero', 3: 'Marzo', 4: 'Abril',
    5: 'Mayo', 6: 'Junio', 7: 'Julio', 8: 'Agosto',
    9: 'Septiembre', 10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre',
}

MESES_CORTO = {
    1: 'Ene', 2: 'Feb', 3: 'Mar', 4: 'Abr',
    5: 'May', 6: 'Jun', 7: 'Jul', 8: 'Ago',
    9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dic',
}


def _pct(parte, total):
    if not total:
        return 0.0
    return round(float(parte) / float(total) * 100.0, 1)


def _fecha_local(valor):
    if valor is None:
        return None
    if hasattr(valor, 'date'):
        if timezone.is_aware(valor):
            return timezone.localtime(valor).date()
        return valor.date()
    return valor


def _meses_periodo_escolar(hoy):
    """Lista de (mes, anio) del período escolar activo, o últimos 6 meses si no hay config."""
    config = configuracion_activa()
    rango = rango_ano_escolar(config)
    if rango:
        return meses_ano_escolar(*rango), f"{rango[0].year}-{rango[1].year}"
    meses = []
    mes, anio = hoy.month, hoy.year
    for _ in range(6):
        meses.append((mes, anio))
        mes -= 1
        if mes == 0:
            mes, anio = 12, anio - 1
    meses.reverse()
    return meses, None


def calcular_metricas_recargos(user, periodo='mes', hoy=None):
    """
    Devuelve el estado de recaudación de recargos por pago tardío.
    Si no hay una ReglaRecargoPago activa de tipo 'recargo', responde {'activo': False}
    de inmediato sin realizar consultas pesadas.

    `periodo`:
      - 'mes' (default): mensualidades del mes actual.
      - 'anio_escolar': todas las mensualidades del período escolar activo.
      - 'hoy': cobrado hoy vs. saldo de recargos pendientes hoy.
    """
    regla = ReglaRecargoPago.objects.filter(tipo='recargo', activa=True).first()
    if regla is None:
        return {'activo': False}

    hoy = hoy or timezone.localdate()
    if periodo not in ('mes', 'anio_escolar', 'hoy'):
        periodo = 'mes'

    meses_escolar, etiqueta_escolar = _meses_periodo_escolar(hoy)
    vigencia_ym = (regla.vigente_desde.year, regla.vigente_desde.month)

    # Base de líneas cobradas (pagos completados, filtrados por sede)
    lineas_base = filtrar_por_sede(
        user,
        LineaRecargoPago.objects.filter(pago__estatus='completado'),
        campo='mensualidad__alumno__sede',
    )

    # Siempre calculamos lo cobrado hoy como dato rápido complementario
    lineas_hoy = lineas_base.filter(pago__fecha_pago__date=hoy)
    agg_hoy = lineas_hoy.aggregate(
        total=Sum('monto_usd'),
        cantidad=Count('id'),
    )
    cobrado_hoy_usd = agg_hoy['total'] or ZERO
    cantidad_cobrados_hoy = agg_hoy['cantidad'] or 0

    # Base de mensualidades impagas de alumnos activos no becados (filtradas por sede)
    impagas_base = filtrar_por_sede(
        user,
        Mensualidad.objects.filter(pagado=False, alumno__activo=True).exclude(
            alumno__estatus_financiero='becado'
        ),
        campo='alumno__sede',
    )

    if periodo == 'mes':
        periodo_etiqueta = f"{MESES_NOMBRE[hoy.month]} {hoy.year}"
        lineas_periodo = lineas_base.filter(
            mensualidad__mes=hoy.month, mensualidad__anio=hoy.year
        )
        impagas_periodo = impagas_base.filter(mes=hoy.month, anio=hoy.year)
    elif periodo == 'anio_escolar':
        periodo_etiqueta = f"Período {etiqueta_escolar}" if etiqueta_escolar else "Últimos 6 meses"
        filtro_m = Q()
        filtro_l = Q()
        meses_elegibles = [
            (m, a) for (m, a) in meses_escolar
            if (a, m) <= (hoy.year, hoy.month) and (a, m) >= vigencia_ym
        ]
        for m, a in meses_elegibles:
            filtro_m |= Q(mes=m, anio=a)
            filtro_l |= Q(mensualidad__mes=m, mensualidad__anio=a)
        if meses_elegibles:
            lineas_periodo = lineas_base.filter(filtro_l)
            impagas_periodo = impagas_base.filter(filtro_m)
        else:
            lineas_periodo = lineas_base.none()
            impagas_periodo = impagas_base.none()
    else:  # 'hoy'
        periodo_etiqueta = f"Hoy ({hoy.day} {MESES_CORTO[hoy.month]} {hoy.year})"
        lineas_periodo = lineas_hoy
        # Pendiente total exigible hoy (cuotas hasta el mes actual desde vigente_desde)
        overdue_q = (
            (Q(anio__lt=hoy.year) | Q(anio=hoy.year, mes__lte=hoy.month))
            & (Q(anio__gt=regla.vigente_desde.year) | Q(anio=regla.vigente_desde.year, mes__gte=regla.vigente_desde.month))
        )
        impagas_periodo = impagas_base.filter(overdue_q)

    agg_cobrado = lineas_periodo.aggregate(
        total=Sum('monto_usd'),
        cantidad=Count('id'),
        alumnos=Count('mensualidad__alumno_id', distinct=True),
    )
    recolectado_usd = agg_cobrado['total'] or ZERO
    cantidad_cobrados = agg_cobrado['cantidad'] or 0
    alumnos_cobrados = agg_cobrado['alumnos'] or 0

    # Evaluar recargos pendientes con la fuente canónica sin N+1
    mensualidades_list = list(
        impagas_periodo.select_related('alumno').prefetch_related('lineas_recargo')
    )
    cache_reglas = precargar_contexto_recargos(mensualidades_list)

    pendiente_usd = ZERO
    cantidad_pendientes = 0
    alumnos_pendientes = set()
    for m in mensualidades_list:
        res = resolver_recargo(m, hoy, _cache_reglas=cache_reglas)
        if res and res['monto_usd'] > ZERO:
            pendiente_usd += res['monto_usd']
            cantidad_pendientes += 1
            alumnos_pendientes.add(m.alumno_id)

    total_esperado_usd = recolectado_usd + pendiente_usd
    porcentaje_cobrado = _pct(recolectado_usd, total_esperado_usd)

    return {
        'activo': True,
        'periodo': periodo,
        'periodo_etiqueta': periodo_etiqueta,
        'regla': {
            'id': regla.id,
            'nombre': regla.nombre,
            'descripcion': regla.descripcion,
            'modo_calculo': regla.modo_calculo,
            'valor': float(regla.valor),
            'ancla_recargo': regla.ancla_recargo,
            'dia_aplicacion': regla.dia_aplicacion,
            'dias_desde_vencimiento': regla.dias_desde_vencimiento,
            'frecuencia_recargo': regla.frecuencia_recargo,
            'cada_dias': regla.cada_dias,
            'vigente_desde': regla.vigente_desde.isoformat(),
        },
        'resumen': {
            'recolectado_usd': float(recolectado_usd),
            'pendiente_usd': float(pendiente_usd),
            'total_esperado_usd': float(total_esperado_usd),
            'porcentaje_cobrado': porcentaje_cobrado,
            'cantidad_cobrados': cantidad_cobrados,
            'cantidad_pendientes': cantidad_pendientes,
            'alumnos_cobrados': alumnos_cobrados,
            'alumnos_pendientes': len(alumnos_pendientes),
            'cobrado_hoy_usd': float(cobrado_hoy_usd),
            'cantidad_cobrados_hoy': cantidad_cobrados_hoy,
        },
    }


def _evaluar_corte_diario(mensualidades_info, fecha_corte, total_alumnos_activos):
    """
    Evalúa el estado histórico de morosidad para una fecha de corte `fecha_corte`.
    Una mensualidad estaba en mora en `fecha_corte` si:
      - su vencimiento ya había ocurrido (venc <= fecha_corte), Y
      - no está pagada, o se terminó de pagar después de `fecha_corte`.
    """
    alumnos_en_mora = set()
    cuotas_en_mora = 0
    monto_vencido = ZERO
    monto_facturado = ZERO

    for item in mensualidades_info:
        if item['venc'] > fecha_corte:
            continue
        monto_facturado += item['monto_usd']
        pagada_en_corte = item['pagado'] and (
            item['fecha_pago'] is None or item['fecha_pago'] <= fecha_corte
        )
        if not pagada_en_corte:
            alumnos_en_mora.add(item['alumno_id'])
            cuotas_en_mora += 1
            # Si sigue impaga hoy usamos su saldo pendiente actual; si se pagó
            # después del corte, al día del corte se adeudaba el monto de la cuota.
            monto_vencido += item['saldo_actual'] if not item['pagado'] else item['monto_usd']

    en_mora = len(alumnos_en_mora)
    total = total_alumnos_activos
    al_dia = max(total - en_mora, 0)
    return {
        'indice_morosidad_pct': _pct(en_mora, total),
        'en_mora': en_mora,
        'al_dia': al_dia,
        'total': total,
        'cuotas_en_mora': cuotas_en_mora,
        'monto_vencido_usd': float(monto_vencido),
        'monto_facturado_usd': float(monto_facturado),
    }


def calcular_indice_morosidad(
    user,
    granularidad='mes',
    dias=30,
    semanas=12,
    mes=None,
    anio=None,
    hoy=None,
):
    """
    Calcula la serie temporal del índice de morosidad para el dashboard.

    `granularidad`:
      - 'mes' (default): evolución mensual a lo largo del período escolar activo.
      - 'semana': últimas N semanas (cortes semanales hasta hoy).
      - 'dia': últimos N días, o todos los días transcurridos de un (mes, anio) específico.
    """
    hoy = hoy or timezone.localdate()
    if granularidad not in ('mes', 'semana', 'dia'):
        granularidad = 'mes'

    meses_escolar, etiqueta_escolar = _meses_periodo_escolar(hoy)

    mensualidades_base = filtrar_por_sede(
        user,
        Mensualidad.objects.filter(alumno__activo=True).exclude(
            alumno__estatus_financiero='becado'
        ),
        campo='alumno__sede',
    )

    serie = []

    if granularidad == 'mes':
        meses_hasta_hoy = [
            (m, a) for (m, a) in meses_escolar if (a, m) <= (hoy.year, hoy.month)
        ]
        if meses_hasta_hoy:
            filtro = Q()
            for m, a in meses_hasta_hoy:
                filtro |= Q(mes=m, anio=a)
            cuotas = list(
                mensualidades_base.filter(filtro)
                .select_related('alumno')
                .only(
                    'id', 'mes', 'anio', 'monto_usd', 'monto_pagado',
                    'pagado', 'fecha_vencimiento', 'alumno_id', 'alumno__dia_limite_pago',
                )
            )
        else:
            cuotas = []

        por_mes = {par: [] for par in meses_hasta_hoy}
        for c in cuotas:
            key = (c.mes, c.anio)
            if key in por_mes:
                por_mes[key].append(c)

        for m, a in meses_hasta_hoy:
            lista = por_mes[(m, a)]
            total = len(lista)
            en_mora = 0
            al_dia = 0
            monto_vencido = ZERO
            monto_facturado = ZERO
            for c in lista:
                monto_facturado += c.monto_usd
                if c.pagado:
                    al_dia += 1
                else:
                    venc = fecha_vencimiento_mensualidad(c)
                    if venc <= hoy:
                        en_mora += 1
                        monto_vencido += max(c.monto_usd - c.monto_pagado, ZERO)
                    else:
                        al_dia += 1
            serie.append({
                'clave': f'{a}-{m:02d}',
                'etiqueta': f'{MESES_NOMBRE[m]} {a}',
                'etiqueta_corta': f'{MESES_CORTO[m]} {str(a)[2:]}',
                'fecha': date(a, m, 1).isoformat(),
                'indice_morosidad_pct': _pct(en_mora, total),
                'en_mora': en_mora,
                'al_dia': al_dia,
                'total': total,
                'cuotas_en_mora': en_mora,
                'monto_vencido_usd': float(monto_vencido),
                'monto_facturado_usd': float(monto_facturado),
            })
    else:
        # Granularidad 'dia' o 'semana': reconstrucción histórica sobre alumnos activos no becados
        alumnos_qs = filtrar_por_sede(
            user,
            Alumno.objects.filter(activo=True).exclude(estatus_financiero='becado'),
            campo='sede',
        )
        total_alumnos_activos = alumnos_qs.count()

        if granularidad == 'dia':
            if mes and anio:
                ultimo_dia_mes = calendar.monthrange(anio, mes)[1]
                inicio = date(anio, mes, 1)
                fin = min(date(anio, mes, ultimo_dia_mes), hoy)
                fechas = []
                cursor = inicio
                while cursor <= fin:
                    fechas.append(cursor)
                    cursor += timedelta(days=1)
            else:
                dias = max(7, min(int(dias or 30), 90))
                fechas = [hoy - timedelta(days=offset) for offset in range(dias - 1, -1, -1)]
        else:  # 'semana'
            semanas = max(4, min(int(semanas or 12), 26))
            fechas = [hoy - timedelta(days=7 * offset) for offset in range(semanas - 1, -1, -1)]

        # Limitar mensualidades al período escolar (o año calendario relevante) para eficiencia
        if meses_escolar:
            filtro_escolar = Q()
            for m, a in meses_escolar:
                filtro_escolar |= Q(mes=m, anio=a)
            cuotas_qs = mensualidades_base.filter(filtro_escolar)
        else:
            cuotas_qs = mensualidades_base.filter(anio__gte=hoy.year - 1)

        cuotas = list(
            cuotas_qs.select_related('alumno').only(
                'id', 'mes', 'anio', 'monto_usd', 'monto_pagado',
                'pagado', 'fecha_pago', 'fecha_vencimiento',
                'alumno_id', 'alumno__dia_limite_pago',
            )
        )

        mensualidades_info = [
            {
                'alumno_id': c.alumno_id,
                'venc': fecha_vencimiento_mensualidad(c),
                'pagado': c.pagado,
                'fecha_pago': _fecha_local(c.fecha_pago) if c.pagado else None,
                'monto_usd': c.monto_usd,
                'saldo_actual': max(c.monto_usd - c.monto_pagado, ZERO),
            }
            for c in cuotas
        ]

        for f in fechas:
            punto = _evaluar_corte_diario(mensualidades_info, f, total_alumnos_activos)
            if granularidad == 'dia':
                etiqueta = f'{f.day} de {MESES_NOMBRE[f.month]} {f.year}'
                etiqueta_corta = f'{f.day:02d} {MESES_CORTO[f.month]}'
            else:
                inicio_sem = f - timedelta(days=6)
                etiqueta = f'{inicio_sem.day} {MESES_CORTO[inicio_sem.month]} – {f.day} {MESES_CORTO[f.month]}'
                etiqueta_corta = f'{f.day:02d} {MESES_CORTO[f.month]}'
            serie.append({
                'clave': f.isoformat(),
                'etiqueta': etiqueta,
                'etiqueta_corta': etiqueta_corta,
                'fecha': f.isoformat(),
                **punto,
            })

    ultimo = serie[-1] if serie else None
    anterior = serie[-2] if len(serie) >= 2 else None
    variacion_pp = (
        round(ultimo['indice_morosidad_pct'] - anterior['indice_morosidad_pct'], 1)
        if ultimo and anterior
        else None
    )

    return {
        'granularidad': granularidad,
        'periodo_escolar': etiqueta_escolar,
        'indice_actual_pct': ultimo['indice_morosidad_pct'] if ultimo else 0.0,
        'variacion_pp': variacion_pp,
        'en_mora_actual': ultimo['en_mora'] if ultimo else 0,
        'total_actual': ultimo['total'] if ultimo else 0,
        'monto_vencido_actual_usd': ultimo['monto_vencido_usd'] if ultimo else 0.0,
        'serie': serie,
    }


def _rango_fechas_dt(fecha_inicio, fecha_fin):
    """Par (dt_inicio_inclusivo, dt_fin_exclusivo) en zona horaria local para filtrar DateTimeField con índice."""
    tz = timezone.get_current_timezone()
    dt_inicio = timezone.make_aware(datetime.combine(fecha_inicio, time.min), tz)
    dt_fin = timezone.make_aware(datetime.combine(fecha_fin + timedelta(days=1), time.min), tz)
    return dt_inicio, dt_fin


def calcular_recaudacion_mes(user, sede_id=None, hoy=None):
    """
    Devuelve la recaudación devengada (Mensualidad del mes actual, alumnos activos
    no becados) y de caja (Pago completado del mes actual hasta hoy vs. mismo
    rango de días del mes anterior).
    """
    hoy = hoy or timezone.localdate()

    mensualidades_mes = filtrar_por_sede(
        user,
        Mensualidad.objects.filter(
            mes=hoy.month,
            anio=hoy.year,
            alumno__activo=True,
        ).exclude(alumno__estatus_financiero='becado'),
        campo='alumno__sede',
        sede_id=sede_id,
    )
    agg_devengo = mensualidades_mes.aggregate(
        exigible=Sum('monto_usd'),
        cobrado=Sum('monto_pagado'),
    )
    exigible_usd = round(float(agg_devengo['exigible'] or ZERO), 2)
    cobrado_devengo_usd = round(float(agg_devengo['cobrado'] or ZERO), 2)
    cumplimiento_pct = _pct(cobrado_devengo_usd, exigible_usd)

    inicio_mes = date(hoy.year, hoy.month, 1)
    dt_ini_actual, dt_fin_actual = _rango_fechas_dt(inicio_mes, hoy)
    pagos_base = filtrar_por_sede(
        user,
        Pago.objects.filter(estatus='completado'),
        campo='sede',
        sede_id=sede_id,
    )
    caja_actual = pagos_base.filter(
        fecha_pago__gte=dt_ini_actual,
        fecha_pago__lt=dt_fin_actual,
    ).aggregate(t=Sum('monto_usd'))['t'] or ZERO
    caja_usd = round(float(caja_actual), 2)

    if hoy.month == 1:
        prev_anio, prev_mes = hoy.year - 1, 12
    else:
        prev_anio, prev_mes = hoy.year, hoy.month - 1
    prev_ultimo_dia = calendar.monthrange(prev_anio, prev_mes)[1]
    prev_inicio = date(prev_anio, prev_mes, 1)
    prev_fin = date(prev_anio, prev_mes, min(hoy.day, prev_ultimo_dia))
    dt_ini_prev, dt_fin_prev = _rango_fechas_dt(prev_inicio, prev_fin)

    caja_prev = pagos_base.filter(
        fecha_pago__gte=dt_ini_prev,
        fecha_pago__lt=dt_fin_prev,
    ).aggregate(t=Sum('monto_usd'))['t'] or ZERO
    caja_mes_anterior_usd = round(float(caja_prev), 2)

    if caja_mes_anterior_usd > 0:
        variacion_caja_pct = round(
            (caja_usd - caja_mes_anterior_usd) / caja_mes_anterior_usd * 100.0, 1
        )
    else:
        variacion_caja_pct = None

    return {
        'mes': hoy.month,
        'anio': hoy.year,
        'exigible_usd': exigible_usd,
        'cobrado_devengo_usd': cobrado_devengo_usd,
        'cumplimiento_pct': cumplimiento_pct,
        'caja_usd': caja_usd,
        'caja_mes_anterior_usd': caja_mes_anterior_usd,
        'variacion_caja_pct': variacion_caja_pct,
    }


AGING_BUCKETS_DEF = (
    ('por_vencer_5d', 'Por vencer (≤5 días)'),
    ('1_15_dias', '1–15 días'),
    ('16_30_dias', '16–30 días'),
    ('31_60_dias', '31–60 días'),
    ('mas_60_dias', '+60 días'),
)


def calcular_cartera_y_mora_por_grado(user, sede_id=None, grado=None, hoy=None):
    """
    Evalúa en una sola consulta las mensualidades impagas de alumnos activos no
    becados y calcula simultáneamente:
      - `cartera`: métricas de saldo vencido, por vencer (5d/30d) y mora > 30d.
      - `aging`: desglose en los 5 buckets de antigüedad.
      - `vencido_por_grado`: mapa {grado_seccion: Decimal} para top_grados_mora.
    Funciona independientemente de si Cobranza Inteligente está activa o no.
    """
    hoy = hoy or timezone.localdate()

    qs = filtrar_por_sede(
        user,
        Mensualidad.objects.filter(
            pagado=False,
            alumno__activo=True,
        ).exclude(alumno__estatus_financiero='becado'),
        campo='alumno__sede',
        sede_id=sede_id,
    )
    if grado:
        qs = qs.filter(alumno__grado_seccion=grado)

    cuotas = qs.select_related('alumno').only(
        'id', 'mes', 'anio', 'monto_usd', 'monto_pagado',
        'fecha_vencimiento', 'alumno_id', 'alumno__dia_limite_pago',
        'alumno__grado_seccion',
    )

    vencida_usd = ZERO
    vencida_cuotas = 0
    vencida_alumnos = set()

    por_vencer_30d_usd = ZERO
    por_vencer_5d_usd = ZERO
    por_vencer_5d_alumnos = set()

    mora_mayor_30d_usd = ZERO
    mora_mayor_30d_alumnos = set()

    vencido_por_grado = {}

    bucket_stats = {
        clave: {'cuotas': 0, 'alumnos': set(), 'saldo': ZERO}
        for clave, _ in AGING_BUCKETS_DEF
    }

    for m in cuotas:
        saldo = max(m.monto_usd - m.monto_pagado, ZERO)
        if saldo <= ZERO:
            continue

        venc = fecha_vencimiento_mensualidad(m)
        if venc <= hoy:
            dias_atraso = (hoy - venc).days
            vencida_usd += saldo
            vencida_cuotas += 1
            vencida_alumnos.add(m.alumno_id)

            grado_key = m.alumno.grado_seccion or 'Sin grado'
            vencido_por_grado[grado_key] = vencido_por_grado.get(grado_key, ZERO) + saldo

            if dias_atraso > 30:
                mora_mayor_30d_usd += saldo
                mora_mayor_30d_alumnos.add(m.alumno_id)

            if dias_atraso <= 15:
                bkey = '1_15_dias'
            elif dias_atraso <= 30:
                bkey = '16_30_dias'
            elif dias_atraso <= 60:
                bkey = '31_60_dias'
            else:
                bkey = 'mas_60_dias'

            bucket_stats[bkey]['cuotas'] += 1
            bucket_stats[bkey]['alumnos'].add(m.alumno_id)
            bucket_stats[bkey]['saldo'] += saldo
        else:
            dias_para_vencer = (venc - hoy).days
            if dias_para_vencer <= 30:
                por_vencer_30d_usd += saldo
            if dias_para_vencer <= 5:
                por_vencer_5d_usd += saldo
                por_vencer_5d_alumnos.add(m.alumno_id)
                bucket_stats['por_vencer_5d']['cuotas'] += 1
                bucket_stats['por_vencer_5d']['alumnos'].add(m.alumno_id)
                bucket_stats['por_vencer_5d']['saldo'] += saldo

    total_vencido_float = round(float(vencida_usd), 2)
    por_vencer_30d_float = round(float(por_vencer_30d_usd), 2)

    buckets = []
    for clave, etiqueta in AGING_BUCKETS_DEF:
        st = bucket_stats[clave]
        saldo_f = round(float(st['saldo']), 2)
        pct_cartera = 0.0 if clave == 'por_vencer_5d' else _pct(st['saldo'], vencida_usd)
        buckets.append({
            'clave': clave,
            'etiqueta': etiqueta,
            'cuotas': st['cuotas'],
            'alumnos': len(st['alumnos']),
            'saldo_usd': saldo_f,
            'pct_cartera': pct_cartera,
        })

    cartera = {
        'vencida_usd': total_vencido_float,
        'vencida_cuotas': vencida_cuotas,
        'vencida_alumnos': len(vencida_alumnos),
        'por_vencer_30d_usd': por_vencer_30d_float,
        'por_vencer_5d_alumnos': len(por_vencer_5d_alumnos),
        'por_vencer_5d_usd': round(float(por_vencer_5d_usd), 2),
        'mora_mayor_30d_usd': round(float(mora_mayor_30d_usd), 2),
        'mora_mayor_30d_alumnos': len(mora_mayor_30d_alumnos),
    }

    aging = {
        'total_vencido_usd': total_vencido_float,
        'total_vencido_alumnos': len(vencida_alumnos),
        'total_vencido_cuotas': vencida_cuotas,
        'por_vencer_30d_usd': por_vencer_30d_float,
        'buckets': buckets,
    }

    return cartera, aging, vencido_por_grado


def calcular_aging_cartera(user, sede_id=None, grado=None, hoy=None):
    """Devuelve el aging de cartera vencida y por vencer (≤5 días)."""
    _, aging, _ = calcular_cartera_y_mora_por_grado(
        user, sede_id=sede_id, grado=grado, hoy=hoy
    )
    return aging


def calcular_pendientes_operativos(user, sede_id=None, hoy=None):
    """
    Calcula comprobantes del portal pendientes de revisión (individuales y
    grupales vía `mensualidades_incluidas()`) y pagos en revisión, filtrados por sede.
    """
    from portal.models import ComprobantePago

    hoy = hoy or timezone.localdate()
    sede_ids_permitidas = [sede_id] if sede_id is not None else sedes_permitidas_ids(user)

    comp_qs = ComprobantePago.objects.filter(estatus='pendiente').select_related(
        'mensualidad__alumno'
    ).prefetch_related('mensualidades__alumno')

    if sede_ids_permitidas is not None:
        comp_qs = comp_qs.filter(
            Q(mensualidad__alumno__sede_id__in=sede_ids_permitidas)
            | Q(mensualidades__alumno__sede_id__in=sede_ids_permitidas)
        ).distinct()

    comprobantes_por_revisar = 0
    comprobantes_monto = ZERO
    fecha_mas_antigua = None

    for comp in comp_qs:
        cuotas = comp.mensualidades_incluidas()
        if sede_ids_permitidas is not None:
            cuotas = [
                m for m in cuotas
                if m is not None and m.alumno.sede_id in sede_ids_permitidas
            ]
            if not cuotas:
                continue

        comprobantes_por_revisar += 1
        for m in cuotas:
            if m is not None:
                comprobantes_monto += max(m.monto_usd - m.monto_pagado, ZERO)

        f_subida = _fecha_local(comp.fecha_subida)
        if f_subida is not None and (fecha_mas_antigua is None or f_subida < fecha_mas_antigua):
            fecha_mas_antigua = f_subida

    mas_antiguo_dias = (
        max((hoy - fecha_mas_antigua).days, 0)
        if fecha_mas_antigua is not None
        else None
    )

    pagos_en_revision = filtrar_por_sede(
        user,
        Pago.objects.filter(estatus='en_revision'),
        campo='sede',
        sede_id=sede_id,
    ).count()

    return {
        'comprobantes_por_revisar': comprobantes_por_revisar,
        'comprobantes_monto_usd': round(float(comprobantes_monto), 2),
        'comprobantes_mas_antiguo_dias': mas_antiguo_dias,
        'pagos_en_revision': pagos_en_revision,
    }


def construir_top_grados_mora(
    totales_por_grado,
    no_becados_por_grado,
    morosos_por_grado,
    vencido_por_grado,
    limite=5,
):
    """Top N grados ordenados por monto vencido USD descendente."""
    grados_todos = set(totales_por_grado.keys()) | set(morosos_por_grado.keys()) | set(vencido_por_grado.keys())
    filas = []
    for grado in grados_todos:
        if not grado:
            continue
        monto_vencido = round(float(vencido_por_grado.get(grado, ZERO)), 2)
        morosos_g = morosos_por_grado.get(grado, 0)
        if monto_vencido <= 0 and morosos_g <= 0:
            continue
        total_g = totales_por_grado.get(grado, 0)
        base_g = no_becados_por_grado.get(grado, total_g)
        solvencia_pct = (
            round(max(base_g - morosos_g, 0) / base_g * 100.0, 1)
            if base_g > 0
            else None
        )
        filas.append({
            'grado': grado,
            'morosos': morosos_g,
            'total_alumnos': total_g,
            'monto_vencido_usd': monto_vencido,
            'solvencia_pct': solvencia_pct,
        })

    filas.sort(key=lambda r: (-r['monto_vencido_usd'], -r['morosos'], r['grado']))
    return filas[:limite]


def calcular_tendencia_recaudacion(user, meses=6, sede_id=None, hoy=None):
    """
    Serie mensual de recaudación (devengo vs. caja) para los últimos N meses
    hasta el mes actual (inclusive), en orden cronológico.
    """
    hoy = hoy or timezone.localdate()
    meses = max(1, min(int(meses or 6), 24))

    pares = []
    a, m = hoy.year, hoy.month
    for _ in range(meses):
        pares.append((a, m))
        m -= 1
        if m == 0:
            m, a = 12, a - 1
    pares.reverse()

    filtro_m = Q()
    for anio_p, mes_p in pares:
        filtro_m |= Q(anio=anio_p, mes=mes_p)

    mens_qs = filtrar_por_sede(
        user,
        Mensualidad.objects.filter(alumno__activo=True)
        .exclude(alumno__estatus_financiero='becado')
        .filter(filtro_m),
        campo='alumno__sede',
        sede_id=sede_id,
    )
    devengo_por_mes = {
        (row['anio'], row['mes']): (row['exigible'] or ZERO, row['cobrado'] or ZERO)
        for row in mens_qs.values('anio', 'mes').annotate(
            exigible=Sum('monto_usd'),
            cobrado=Sum('monto_pagado'),
        )
    }

    primer_anio, primer_mes = pares[0]
    fecha_inicio = date(primer_anio, primer_mes, 1)
    dt_ini, dt_fin = _rango_fechas_dt(fecha_inicio, hoy)

    pagos_qs = filtrar_por_sede(
        user,
        Pago.objects.filter(
            estatus='completado',
            fecha_pago__gte=dt_ini,
            fecha_pago__lt=dt_fin,
        ),
        campo='sede',
        sede_id=sede_id,
    )
    caja_por_mes = {}
    pagos_count_por_mes = {}
    for fecha_pago, monto_usd in pagos_qs.values_list('fecha_pago', 'monto_usd'):
        f_local = _fecha_local(fecha_pago)
        if f_local is None:
            continue
        key = (f_local.year, f_local.month)
        caja_por_mes[key] = caja_por_mes.get(key, ZERO) + (monto_usd or ZERO)
        pagos_count_por_mes[key] = pagos_count_por_mes.get(key, 0) + 1

    serie = []
    for anio_p, mes_p in pares:
        exigible, cobrado = devengo_por_mes.get((anio_p, mes_p), (ZERO, ZERO))
        caja = caja_por_mes.get((anio_p, mes_p), ZERO)
        serie.append({
            'anio': anio_p,
            'mes': mes_p,
            'etiqueta': f'{MESES_CORTO[mes_p]} {str(anio_p)[2:]}',
            'exigible_usd': round(float(exigible), 2),
            'cobrado_devengo_usd': round(float(cobrado), 2),
            'caja_usd': round(float(caja), 2),
            'cumplimiento_pct': _pct(cobrado, exigible),
            'pagos_count': pagos_count_por_mes.get((anio_p, mes_p), 0),
        })

    return {
        'meses': meses,
        'serie': serie,
    }
