import re
import unicodedata


class ConciliadorBancario:
    @staticmethod
    def conciliar_zelle(referencia_bancaria, monto_recibido):
        """
        Busca un pago pendiente que coincida con la referencia y el monto.
        """
        from .models import Pago
        try:
            pago = Pago.objects.get(referencia=referencia_bancaria, monto_usd=monto_recibido)
            return {"status": "conciliado", "pago_id": pago.id}
        except Pago.DoesNotExist:
            return {"status": "no_encontrado", "referencia": referencia_bancaria}


class PdfSinTablaError(Exception):
    """El PDF no tiene tablas/texto extraíble (ej. es un escaneo/imagen)."""



# Distintos bancos exportan el PDF con estructuras muy distintas: unos traen
# líneas/bordes de tabla reales, otros solo texto alineado por espacios sin
# ningún borde. No asumimos el formato de ningún banco en particular — se
# prueba cada estrategia de pdfplumber en orden y se usa la primera que
# efectivamente encuentre filas en la página.
_ESTRATEGIAS_TABLA = [
    {},  # default: detecta bordes/líneas reales de la tabla
]

# Estas dos infieren columnas por alineación de texto en vez de líneas reales,
# lo cual es más frágil (ej. rompe palabras sueltas en columnas cuando el PDF
# no tiene ninguna línea de tabla en absoluto). Solo se intentan como último
# recurso, después de que falla el fallback por posición de palabras
# (`_extraer_tabla_por_palabras`), que es más confiable cuando hay un
# encabezado detectable.
_ESTRATEGIAS_TABLA_FRAGILES = [
    {'vertical_strategy': 'text', 'horizontal_strategy': 'text'},
    {'vertical_strategy': 'text', 'horizontal_strategy': 'lines'},
]


def _tabla_es_degenerada(tabla):
    """
    Cuando una tabla solo tiene borde exterior y ninguna línea horizontal
    entre filas de transacción (ej. algunos estados de cuenta de Bancaribe),
    pdfplumber.extract_table() agrupa TODAS las transacciones de la página
    en una sola fila, con cada columna llena de valores separados por "\n".
    Esa fila pasa el chequeo de "len(tabla) > 1" pero es basura: detectamos
    el patrón para descartarla y usar el fallback por posición de palabras.
    """
    return any(
        isinstance(celda, str) and celda.count('\n') > 3
        for fila in tabla
        for celda in fila
    )


_TERMINOS_ENCABEZADO_FECHA = ('fecha',)
_TERMINOS_ENCABEZADO_REF = ('referencia', 'documento', 'comprobante', 'operacion', 'transaccion')

# Nombres de columna que nunca deben fusionarse con la columna anterior
# aunque estén visualmente cerca (ej. "Fecha  Referencia  Código" en BDT).
_ENCABEZADOS_INDEPENDIENTES = frozenset({
    'fecha', 'referencia', 'codigo', 'descripcion', 'concepto', 'detalle',
    'debito', 'credito', 'monto', 'saldo', 'tipo', 'oficina', 'documento',
    'comprobante', 'operacion', 'transaccion',
})

# Formatos de fecha al inicio de una fila de movimiento bancario:
# DD-MM-YYYY, DD/MM/YYYY, DD.MM.YYYY, YYYY-MM-DD, DD-MMM-YYYY (con hora opcional).
_RE_FECHA_INICIO = re.compile(
    r'^(?:'
    r'\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}'
    r'|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}'
    r'|\d{1,2}[-/ ]+[A-Za-zñÑ]{3,}\.?[-/ ,]*\d{2,4}'
    r')(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$'
)

# Líneas de cierre/resumen/pie de página que nunca deben anexarse como
# continuación de la última transacción de la página.
_RE_BLOQUE_CIERRE = re.compile(
    r'^(?:'
    r'resumen\b'
    r'|saldo\s+(?:inicial|final|anterior|actual|disponible)'
    r'|total(?:es)?\b'
    r'|sub\s*total\b'
    r'|numero\s+de\s+paginas?\b'
    r'|pagina\s+\d+'
    r')'
)


def _norm(s):
    s = unicodedata.normalize('NFD', s or '')
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return s.lower().strip()


def _es_fila_encabezado(texto_norm):
    return (
        any(t in texto_norm for t in _TERMINOS_ENCABEZADO_FECHA)
        and any(t in texto_norm for t in _TERMINOS_ENCABEZADO_REF)
    )


def _agrupar_por_fila(words, tol=3):
    """Agrupa palabras del PDF que comparten la misma línea (coordenada Y)."""
    filas = []
    for w in sorted(words, key=lambda w: w['top']):
        for fila in filas:
            if abs(fila[0]['top'] - w['top']) <= tol:
                fila.append(w)
                break
        else:
            filas.append([w])
    return filas


def _es_fila_con_fecha(fila_ordenada):
    if not fila_ordenada:
        return False
    primera = fila_ordenada[0]['text'].strip()
    if _RE_FECHA_INICIO.match(primera):
        return True
    # Fechas separadas por espacios (ej. "01 JUL 2026")
    if len(fila_ordenada) >= 3:
        tres = ' '.join(w['text'].strip() for w in fila_ordenada[:3])
        if _RE_FECHA_INICIO.match(tres):
            return True
    return False


def _calcular_limites_columnas(columnas, filas_datos):
    """
    Calcula los límites horizontales [izq, der) de cada columna.
    Usa los huecos verticales reales (gutters) de las filas de datos cuando
    existen — esto resuelve encabezados centrados o alineados a la derecha
    (ej. BDT, donde "Descripción" está centrada pero el texto arranca justo
    después de "Código") — y cae al punto medio entre encabezados si no hay
    hueco claro.
    """
    n = len(columnas)
    if n == 1:
        return [(0, float('inf'))]

    # Proyección horizontal de todas las palabras en filas de transacción.
    intervalos = sorted(
        (w['x0'], w['x1'])
        for fila in filas_datos
        for w in fila
    )
    fusionados = []
    for x0, x1 in intervalos:
        if fusionados and x0 <= fusionados[-1][1]:
            if x1 > fusionados[-1][1]:
                fusionados[-1] = (fusionados[-1][0], x1)
        else:
            fusionados.append((x0, x1))

    huecos = [
        (fusionados[k][1], fusionados[k + 1][0])
        for k in range(len(fusionados) - 1)
        if fusionados[k + 1][0] - fusionados[k][1] >= 3.0
    ]

    fronteras = [0.0]
    for i in range(1, n):
        prev_col = columnas[i - 1]
        col = columnas[i]
        piso = max(fronteras[-1], prev_col['x0'])

        # Primero buscamos el hueco más ancho entre prev_col.x0 y col.x0
        # (evita elegir un hueco a la derecha de una columna centrada).
        candidatos = [
            g for g in huecos
            if piso < (g[0] + g[1]) / 2 < col['x0']
        ]
        if not candidatos:
            candidatos = [
                g for g in huecos
                if piso < (g[0] + g[1]) / 2 < col['x1']
            ]

        if candidatos:
            mejor = max(candidatos, key=lambda g: g[1] - g[0])
            frontera = (mejor[0] + mejor[1]) / 2
        else:
            frontera = max(fronteras[-1] + 1.0, (prev_col['x1'] + col['x0']) / 2)

        fronteras.append(frontera)

    fronteras.append(float('inf'))
    return [(fronteras[i], fronteras[i + 1]) for i in range(n)]


def _extraer_tabla_por_palabras(page, esquema_previo=None):
    """
    Reconstruye filas de transacción a partir de la posición (X, Y) de cada
    palabra del PDF, para páginas donde no hay líneas horizontales que
    separen una fila de otra (ver `_tabla_es_degenerada`).

    Los límites de columna se calculan dinámicamente a partir de la fila de
    encabezado y los huecos reales entre columnas en los datos. Si una página
    de continuación no repite el encabezado (ej. páginas 2..N de BDT),
    reutiliza `esquema_previo` de la última página con encabezado.

    Devuelve `(filas, esquema)` o `(None, esquema_previo)`.
    """
    words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
    if not words:
        return None, esquema_previo

    filas_palabras = sorted(_agrupar_por_fila(words), key=lambda fila: fila[0]['top'])

    header_words = None
    header_top = None
    for fila in filas_palabras:
        fila_ordenada = sorted(fila, key=lambda w: w['x0'])
        texto_norm = ' '.join(_norm(w['text']) for w in fila_ordenada)
        if _es_fila_encabezado(texto_norm):
            header_words = fila_ordenada
            header_top = fila[0]['top']
            break

    tiene_header_propio = header_words is not None

    if tiene_header_propio:
        # Fusiona palabras del encabezado separadas solo por un espacio normal
        # (ej. "Nro. Ref.") para que cuenten como una sola columna, pero nunca
        # fusiona columnas vecinas con encabezados independientes cercanos
        # (ej. "Fecha  Referencia  Código" en BDT).
        alturas = [w['bottom'] - w['top'] for w in header_words if 'bottom' in w and w['bottom'] > w['top']]
        altura_ref = (sum(alturas) / len(alturas)) if alturas else 9.0
        umbral_espacio = min(8.0, max(4.0, altura_ref * 0.75))

        columnas = []
        for w in header_words:
            es_col_propia = _norm(w['text']) in _ENCABEZADOS_INDEPENDIENTES
            if columnas and not es_col_propia and (w['x0'] - columnas[-1]['x1']) < umbral_espacio:
                columnas[-1]['x1'] = w['x1']
                columnas[-1]['text'] += ' ' + w['text']
            else:
                columnas.append({'x0': w['x0'], 'x1': w['x1'], 'text': w['text']})

        filas_candidatas = [
            sorted(f, key=lambda w: w['x0'])
            for f in filas_palabras
            if f[0]['top'] > header_top + 3
        ]
        filas_datos_fecha = [f for f in filas_candidatas if _es_fila_con_fecha(f)]
        limites = _calcular_limites_columnas(columnas, filas_datos_fecha)
        esquema = {'columnas': columnas, 'limites': limites}
    elif esquema_previo is not None:
        columnas = esquema_previo['columnas']
        limites = esquema_previo['limites']
        esquema = esquema_previo
        filas_candidatas = [sorted(f, key=lambda w: w['x0']) for f in filas_palabras]
    else:
        return None, esquema_previo

    # Separación vertical típica entre filas de transacción (para distinguir
    # líneas de continuación reales de pies de página o bloques de resumen).
    tops_fecha = [f[0]['top'] for f in filas_candidatas if _es_fila_con_fecha(f)]
    if len(tops_fecha) >= 2:
        deltas = sorted(
            tops_fecha[k + 1] - tops_fecha[k]
            for k in range(len(tops_fecha) - 1)
            if tops_fecha[k + 1] > tops_fecha[k]
        )
        dy_base = deltas[len(deltas) // 2] if deltas else 14.0
        max_salto_continuacion = max(24.0, dy_base * 1.8)
    else:
        max_salto_continuacion = 24.0

    def columna_de(x_centro):
        for i, (izq, der) in enumerate(limites):
            if izq <= x_centro < der:
                return i
        return len(columnas) - 1

    filas = [[col['text'] for col in columnas]] if tiene_header_propio else []
    fila_actual = None
    ultima_fila_top = None

    for fila_ordenada in filas_candidatas:
        texto_norm = ' '.join(_norm(w['text']) for w in fila_ordenada)
        if _es_fila_encabezado(texto_norm):
            continue

        celdas = [[] for _ in columnas]
        for w in fila_ordenada:
            centro = (w['x0'] + w['x1']) / 2
            celdas[columna_de(centro)].append(w['text'])
        celdas = [' '.join(c) for c in celdas]

        fila_top = fila_ordenada[0]['top']
        tiene_fecha = bool(_RE_FECHA_INICIO.match(celdas[0].strip()))

        if tiene_fecha:
            fila_actual = celdas
            ultima_fila_top = fila_top
            filas.append(fila_actual)
        elif fila_actual is not None:
            # Solo anexamos si está pegada a la fila anterior y no es un
            # bloque de cierre/resumen/pie de página.
            salto = fila_top - ultima_fila_top if ultima_fila_top is not None else 0
            if salto > max_salto_continuacion or _RE_BLOQUE_CIERRE.match(texto_norm):
                fila_actual = None
                ultima_fila_top = None
                continue
            for i, val in enumerate(celdas):
                if val:
                    fila_actual[i] = (fila_actual[i] + ' ' + val).strip()
            ultima_fila_top = fila_top

    min_filas = 2 if tiene_header_propio else 1
    if len(filas) >= min_filas:
        return filas, esquema
    return None, esquema


def _extraer_tabla_pagina(page, esquema_previo=None):
    # Si una página previa ya definió un esquema por palabras (tabla sin
    # cuadrícula, como BDT o Bancaribe), intentamos ese mismo extractor
    # primero para no capturar cuadros auxiliares con líneas (ej. "Resumen"
    # al final de la última página) en lugar de las transacciones.
    if esquema_previo is not None:
        tabla, esquema = _extraer_tabla_por_palabras(page, esquema_previo=esquema_previo)
        if tabla:
            return tabla, esquema

    for settings in _ESTRATEGIAS_TABLA:
        tabla = page.extract_table(table_settings=settings) if settings else page.extract_table()
        if tabla and len(tabla) > 1 and not _tabla_es_degenerada(tabla):
            return tabla, esquema_previo

    if esquema_previo is None:
        tabla, esquema = _extraer_tabla_por_palabras(page)
        if tabla:
            return tabla, esquema

    for settings in _ESTRATEGIAS_TABLA_FRAGILES:
        tabla = page.extract_table(table_settings=settings)
        if tabla and len(tabla) > 1 and not _tabla_es_degenerada(tabla):
            return tabla, esquema_previo
    return None, esquema_previo


def extraer_tabla_pdf(archivo):
    """
    Extrae filas de un estado de cuenta en PDF y las devuelve como
    list[list[str]], en el mismo formato que produce
    XLSX.utils.sheet_to_json(ws, { header: 1 }) en el frontend, para que
    bankParsers.js::parseStatement() pueda procesarlas sin cambios.

    Genérico para cualquier banco: no hardcodea columnas ni layout de un
    banco específico (esa detección ya la hace parseStatement() por nombre
    de encabezado). Solo funciona con PDFs de texto real (no escaneados) —
    pdfplumber no hace OCR. Si a futuro un banco solo entrega PDFs
    escaneados habría que agregar pytesseract, que no se implementa aquí.
    """
    import pdfplumber

    filas = []
    esquema_previo = None
    with pdfplumber.open(archivo) as pdf:
        for page in pdf.pages:
            tabla, esquema_previo = _extraer_tabla_pagina(page, esquema_previo=esquema_previo)
            if not tabla:
                continue
            for fila in tabla:
                filas.append(['' if celda is None else str(celda).strip() for celda in fila])

    if not filas:
        raise PdfSinTablaError(
            'No se detectó ninguna tabla en el PDF. Verifica que sea un estado '
            'de cuenta con texto real (no una imagen escaneada).'
        )

    return filas