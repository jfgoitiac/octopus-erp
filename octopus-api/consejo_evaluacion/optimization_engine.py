"""Motor determinista de sugerencias y simulación académica (Fase F4).

Propiedades garantizadas:
- 100 % determinista, sin IA ni efectos secundarios (función pura sobre estructuras inmutables).
- Aritmética ``Decimal`` exacta según la escala, decimales y método de redondeo de ``config``.
- Si faltan reglas obligatorias en ``config``, no sugiere (``estado='reglas_incompletas'``).
- Excluye materias bloqueadas por docente, no elegibles o que no cuentan para promedio.
- Distingue matemáticamente entre ``objetivo_ya_alcanzado``, ``factible``,
  ``imposible`` (imposibilidad demostrada por cota superior) y ``truncado``
  (presupuesto combinatorio agotado).
- Desempate estable por: (1) menor total de puntos ajustados, (2) menor cantidad
  de materias modificadas, (3) menor ajuste máximo individual, (4) tupla ordenada
  de ``(materia_id, ajuste)``.
"""

from decimal import Decimal, InvalidOperation

from .preparation import cuantizar


AVISO_INFORMATIVO = (
    'Las sugerencias son exclusivamente informativas y no constituyen fundamento '
    'académico suficiente; cualquier ajuste requiere criterio pedagógico y aprobación docente.'
)

CLAVES_CONFIG_OBLIGATORIAS = (
    'escala_minima',
    'escala_maxima',
    'umbral_aprobatorio',
    'max_ajuste_por_materia',
    'max_ajuste_por_estudiante',
)


def _to_dec(val):
    if val is None or val == '':
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _calcular_promedio_ponderado(notas_con_peso, decimales, redondeo_promedio):
    total_peso = sum((peso for _, peso in notas_con_peso), Decimal('0'))
    if total_peso <= 0:
        return None
    suma = sum((nota * peso for nota, peso in notas_con_peso), Decimal('0'))
    return cuantizar(suma / total_peso, decimales, redondeo_promedio)


def simular_ajustes_academicos(*, materias, promedio_objetivo, config):
    """Calcula alternativas factibles ordenadas para alcanzar ``promedio_objetivo``."""
    # 1. Validar que existan reglas obligatorias en la configuración congelada
    if not isinstance(config, dict):
        return _respuesta_vacia('reglas_incompletas', 'Falta la configuración institucional.')

    faltantes = [k for k in CLAVES_CONFIG_OBLIGATORIAS if _to_dec(config.get(k)) is None]
    if faltantes:
        return _respuesta_vacia(
            'reglas_incompletas',
            f'Faltan reglas obligatorias en configuración: {", ".join(faltantes)}.',
        )

    escala_min = _to_dec(config['escala_minima'])
    escala_max = _to_dec(config['escala_maxima'])
    max_mat = _to_dec(config['max_ajuste_por_materia'])
    max_est = _to_dec(config['max_ajuste_por_estudiante'])
    decimales = int(config.get('decimales_calculo', 2))
    redondeo_nota = config.get('metodo_redondeo', 'ROUND_HALF_UP')
    redondeo_prom = config.get('redondeo_promedio', 'ROUND_HALF_UP')

    objetivo = _to_dec(promedio_objetivo)
    if objetivo is None or objetivo < escala_min or objetivo > escala_max:
        return _respuesta_vacia(
            'entrada_invalida',
            f'El promedio objetivo debe estar entre {escala_min} y {escala_max}.',
        )

    if max_mat < 0 or max_est < 0 or escala_max <= escala_min:
        return _respuesta_vacia('reglas_incompletas', 'Rangos de configuración inválidos.')

    presupuesto = config.get('presupuesto_motor_sugerencias') or {}
    max_materias_comb = max(1, int(presupuesto.get('max_materias_combinacion', 3)))
    max_alternativas = max(1, min(50, int(presupuesto.get('max_alternativas', 10))))
    max_nodos = max(50, min(50000, int(presupuesto.get('max_nodos_busqueda', 5000))))
    paso = _to_dec(presupuesto.get('paso_ajuste', '0.50'))
    if paso is None or paso <= 0:
        paso = Decimal('0.50')

    # 2. Normalizar materias que cuentan para promedio (sin mutar la entrada)
    activas = []
    for m in materias or []:
        if not m.get('cuenta_para_promedio', True):
            continue
        nota = _to_dec(m.get('nota_actual'))
        if nota is None:
            continue
        peso = _to_dec(m.get('peso', '1'))
        if peso is None or peso <= 0:
            return _respuesta_vacia('entrada_invalida', 'Todas las ponderaciones deben ser positivas.')
        activas.append({
            'materia_id': int(m['materia_id']),
            'materia_nombre': str(m.get('materia_nombre') or m.get('nombre') or f"Materia {m['materia_id']}"),
            'nota_actual': cuantizar(nota, decimales, redondeo_nota),
            'peso': peso,
            'bloqueada': bool(m.get('bloqueada', False)),
            'elegible': bool(m.get('elegible', True)),
        })

    if not activas:
        return _respuesta_vacia('entrada_invalida', 'No hay materias con calificación válida para simular.')

    # Orden determinista por materia_id
    activas.sort(key=lambda x: x['materia_id'])
    promedio_actual = _calcular_promedio_ponderado(
        [(m['nota_actual'], m['peso']) for m in activas],
        decimales,
        redondeo_prom,
    )

    if promedio_actual >= objetivo:
        return {
            'estado': 'objetivo_ya_alcanzado',
            'busqueda_truncada': False,
            'promedio_original': str(promedio_actual),
            'promedio_objetivo': str(objetivo),
            'nodos_explorados': 0,
            'alternativas': [],
            'aviso': AVISO_INFORMATIVO,
            'mensaje': 'El estudiante ya alcanza o supera el promedio objetivo.',
        }

    # 3. Calcular cota superior real (imposibilidad demostrada)
    elegibles = []
    for m in activas:
        if m['bloqueada'] or not m['elegible']:
            continue
        margen = min(max_mat, escala_max - m['nota_actual'])
        if margen > 0:
            elegibles.append({**m, 'margen_max': cuantizar(margen, decimales, redondeo_nota)})

    if not elegibles or max_est == 0:
        return {
            'estado': 'imposible',
            'busqueda_truncada': False,
            'promedio_original': str(promedio_actual),
            'promedio_objetivo': str(objetivo),
            'nodos_explorados': 0,
            'alternativas': [],
            'aviso': AVISO_INFORMATIVO,
            'mensaje': 'No existen materias elegibles y desbloqueadas con margen de ajuste.',
        }

    # Asignación greedy por mayor peso para demostrar cota superior máxima alcanzable
    restante_est = max_est
    max_notas_teoricas = {m['materia_id']: m['nota_actual'] for m in activas}
    for m in sorted(elegibles, key=lambda x: (-x['peso'], x['materia_id'])):
        add = min(m['margen_max'], restante_est)
        max_notas_teoricas[m['materia_id']] = m['nota_actual'] + add
        restante_est -= add
        if restante_est <= 0:
            break

    promedio_max_teorico = _calcular_promedio_ponderado(
        [(max_notas_teoricas[m['materia_id']], m['peso']) for m in activas],
        decimales,
        redondeo_prom,
    )
    if promedio_max_teorico < objetivo:
        return {
            'estado': 'imposible',
            'busqueda_truncada': False,
            'promedio_original': str(promedio_actual),
            'promedio_objetivo': str(objetivo),
            'promedio_maximo_alcanzable': str(promedio_max_teorico),
            'nodos_explorados': 0,
            'alternativas': [],
            'aviso': AVISO_INFORMATIVO,
            'mensaje': (
                f'Objetivo matemáticamente inalcanzable: el máximo promedio posible bajo '
                f'las reglas vigentes es {promedio_max_teorico}.'
            ),
        }

    # 4. Búsqueda determinista acotada (DFS con poda por presupuesto y cota)
    # Generar pasos discretos válidos por materia elegible
    opciones_por_materia = []
    for m in elegibles:
        deltas = []
        actual = paso
        while actual <= m['margen_max']:
            deltas.append(cuantizar(actual, decimales, redondeo_nota))
            actual += paso
        if not deltas or deltas[-1] < m['margen_max']:
            deltas.append(m['margen_max'])
        opciones_por_materia.append((m, deltas))

    soluciones = []
    nodos = 0
    truncado = False
    base_notas = {m['materia_id']: m['nota_actual'] for m in activas}

    def dfs(idx, elegidas, suma_ajustes):
        nonlocal nodos, truncado
        if truncado:
            return
        nodos += 1
        if nodos > max_nodos:
            truncado = True
            return

        if elegidas:
            notas_sim = dict(base_notas)
            for mat_obj, delta in elegidas:
                notas_sim[mat_obj['materia_id']] = mat_obj['nota_actual'] + delta
            prom_sim = _calcular_promedio_ponderado(
                [(notas_sim[m['materia_id']], m['peso']) for m in activas],
                decimales,
                redondeo_prom,
            )
            if prom_sim >= objetivo:
                soluciones.append((elegidas.copy(), suma_ajustes, prom_sim))
                # No añadir más puntos a una combinación que ya alcanzó el objetivo
                return

        if len(elegidas) >= max_materias_comb or idx >= len(opciones_por_materia):
            return

        mat_obj, deltas = opciones_por_materia[idx]
        # Rama 1: no modificar esta materia
        dfs(idx + 1, elegidas, suma_ajustes)
        # Rama 2: probar incrementos ordenados de menor a mayor
        for delta in deltas:
            if suma_ajustes + delta > max_est:
                break
            elegidas.append((mat_obj, delta))
            dfs(idx + 1, elegidas, suma_ajustes + delta)
            elegidas.pop()

    dfs(0, [], Decimal('0'))

    # 5. Ordenamiento determinista y desempate estable
    def _clave_orden(item):
        elegidas, total_pts, _ = item
        max_ind = max(d for _, d in elegidas)
        tie_break = tuple((m['materia_id'], d) for m, d in elegidas)
        return (total_pts, len(elegidas), max_ind, tie_break)

    soluciones.sort(key=_clave_orden)
    top_soluciones = soluciones[:max_alternativas]

    alternativas = []
    for idx_sol, (elegidas, total_pts, prom_sim) in enumerate(top_soluciones, start=1):
        alternativas.append({
            'ranking': idx_sol,
            'total_puntos_ajustados': str(cuantizar(total_pts, decimales, redondeo_nota)),
            'cantidad_materias_modificadas': len(elegidas),
            'promedio_original': str(promedio_actual),
            'promedio_simulado': str(prom_sim),
            'ajustes': [
                {
                    'materia_id': m['materia_id'],
                    'materia_nombre': m['materia_nombre'],
                    'nota_original': str(m['nota_actual']),
                    'ajuste': str(delta),
                    'nota_simulada': str(cuantizar(m['nota_actual'] + delta, decimales, redondeo_nota)),
                }
                for m, delta in elegidas
            ],
        })

    if alternativas:
        estado = 'factible'
        mensaje = f'Se encontraron {len(alternativas)} alternativas factibles.'
    elif truncado:
        estado = 'truncado'
        mensaje = (
            'La búsqueda alcanzó el presupuesto técnico máximo sin hallar una combinación; '
            'el objetivo podría requerir más materias simultáneas o un paso más fino.'
        )
    else:
        estado = 'imposible'
        mensaje = 'No existe ninguna combinación válida dentro del límite de materias simultáneas configurado.'

    return {
        'estado': estado,
        'busqueda_truncada': truncado,
        'promedio_original': str(promedio_actual),
        'promedio_objetivo': str(objetivo),
        'nodos_explorados': nodos,
        'alternativas': alternativas,
        'aviso': AVISO_INFORMATIVO,
        'mensaje': mensaje,
    }


def _respuesta_vacia(estado, mensaje):
    return {
        'estado': estado,
        'busqueda_truncada': False,
        'promedio_original': None,
        'promedio_objetivo': None,
        'nodos_explorados': 0,
        'alternativas': [],
        'aviso': AVISO_INFORMATIVO,
        'mensaje': mensaje,
    }
