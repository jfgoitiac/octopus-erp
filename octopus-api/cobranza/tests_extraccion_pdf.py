"""
Tests unitarios para la extracción de tablas de estados de cuenta en PDF
(`cobranza.conciliacion.extraer_tabla_pdf`).

Cubre:
  - BDT (Banco Digital de los Trabajadores):
      * Fechas DD-MM-YYYY (`01-10-2026`).
      * Encabezado solo en la página 1, con cabecera del titular arriba.
      * Encabezado "Descripción" centrado mientras los textos empiezan pegados a "Código".
      * Páginas 2..N sin encabezado (heredan el esquema de columnas).
      * Pies de página ("En Banco Digital...", "Número de Paginas -> X/12") no se anexan.
      * Última página con filas sin referencia y cuadro de "Resumen" con líneas
        (no debe reemplazar ni contaminar las transacciones).
  - Bancaribe:
      * Fechas DD-MMM-YYYY (`01-JUL-2026`), tabla degenerada y líneas de continuación.
"""
from io import BytesIO
from unittest.mock import patch

from django.test import SimpleTestCase

from .conciliacion import PdfSinTablaError, extraer_tabla_pdf


def _w(text, x0, x1, top):
    return {'text': text, 'x0': float(x0), 'x1': float(x1), 'top': float(top), 'bottom': float(top + 8)}


def _fila_words(tokens_x, top):
    """tokens_x: lista de (texto, x0, x1)."""
    return [_w(t, x0, x1, top) for t, x0, x1 in tokens_x]


class _FakePage:
    def __init__(self, words, table_default=None, table_fragile=None):
        self._words = words
        self._table_default = table_default
        self._table_fragile = table_fragile

    def extract_table(self, table_settings=None):
        if table_settings:
            return self._table_fragile
        return self._table_default

    def extract_words(self, **kwargs):
        return list(self._words)


class _FakePdf:
    def __init__(self, pages):
        self.pages = pages

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _bdt_header_and_meta():
    words = []
    # Cabecera del cliente encima de la tabla (debe ignorarse).
    words += _fila_words([('U.E.', 30, 50), ('COLEG.', 55, 85), ('MARIA', 90, 120)], top=80)
    words += _fila_words([('Código', 30, 60), ('Cuenta:', 64, 95), ('0175-****-2277', 100, 170)], top=95)
    words += _fila_words([('Detalle', 30, 62), ('de', 66, 76), ('Movimientos', 80, 140), ('Saldo', 440, 468), ('Inicial:', 472, 502), ('4.737.849,91', 508, 570)], top=115)
    # Fila de encabezado real (Descripción centrada en [215, 265], montos a la derecha).
    words += _fila_words([
        ('Fecha', 30, 58),
        ('Referencia', 82, 125),
        ('Código', 132, 158),
        ('Descripción', 215, 265),
        ('Débito', 360, 390),
        ('Crédito', 448, 480),
        ('Saldo', 542, 570),
    ], top=138)
    return words


def _bdt_footer(pagina, total):
    words = []
    words += _fila_words([
        ('En', 120, 132), ('Banco', 136, 165), ('Digital', 169, 198), ('de', 202, 214),
        ('los', 218, 232), ('Trabajadores', 236, 295), ('Hacemos', 299, 340), ('Equipo', 344, 378),
        ('Contigo...', 382, 425), ('productos,', 430, 475),
    ], top=740)
    words += _fila_words([
        ('Número', 240, 275), ('de', 279, 290), ('Paginas', 294, 330), ('->', 334, 344), (f'{pagina}/{total}', 348, 370),
    ], top=780)
    return words


def _bdt_tx(top, fecha, ref, codigo, desc_tokens, debito, credito, saldo):
    tokens = [(fecha, 30, 72)]
    if ref:
        tokens.append((ref, 80, 124))
    tokens.append((codigo, 138, 152))
    # Las descripciones en BDT arrancan a la izquierda en x=162, antes de "Descripción" (x=215).
    x = 162
    for tok in desc_tokens:
        ancho = max(12, len(tok) * 4.5)
        tokens.append((tok, x, x + ancho))
        x += ancho + 3
    tokens.append((debito, 390 - len(debito) * 4.5, 390))
    tokens.append((credito, 480 - len(credito) * 4.5, 480))
    tokens.append((saldo, 570 - len(saldo) * 4.5, 570))
    return _fila_words(tokens, top)


class ExtraerTablaPdfBDTTests(SimpleTestCase):
    def test_bdt_multipagina_sin_encabezado_en_paginas_siguientes_y_con_resumen(self):
        # Página 1: cabecera + encabezado + 3 transacciones + pie
        p1_words = _bdt_header_and_meta()
        p1_words += _bdt_tx(158, '01-10-2026', '900033179', 'NC', ['CR.', 'INM.', '0191', '2100024897'], '0,00', '27.500,00', '4.765.349,91')
        p1_words += _bdt_tx(172, '01-10-2026', '934126624', 'ND', ['CR.', 'INM.', '0128', '1301036632'], '24.070,00', '0,00', '4.823.856,55')
        p1_words += _bdt_tx(186, '01-10-2026', '518451804', 'ND', ['COM.VDG', 'CASTIG.BDT/S7B', '451804'], '14,00', '0,00', '4.838.551,45')
        p1_words += _bdt_footer(1, 3)

        # Página 2: SIN encabezado de columnas + 2 transacciones + pie
        p2_words = []
        p2_words += _bdt_tx(140, '05-10-2026', '105033477', 'NC', ['TRANSFERENCIA', 'A', 'TERCEROS'], '0,00', '26.140,08', '4.866.949,58')
        p2_words += _bdt_tx(154, '06-10-2026', '471691466', 'ND', ['CR.', 'INM.', '0102', '0102442240'], '24.080,85', '0,00', '5.040.422,53')
        p2_words += _bdt_footer(2, 3)

        # Página 3: SIN encabezado + 2 transacciones (una sin referencia) + cuadro Resumen + pie.
        # Además simulamos que pdfplumber.extract_table() detecta el cuadro de Resumen con líneas.
        p3_words = []
        p3_words += _bdt_tx(140, '30-10-2026', '731265342', 'NC', ['CR.', 'INM.', '0102', '0001572951'], '0,00', '28.456,00', '3.918.818,24')
        p3_words += _bdt_tx(154, '30-10-2026', '', 'ND', ['CARGO', 'EMISION', 'EDO', 'DE', 'CUENTA'], '54,00', '0,00', '3.918.764,24')
        p3_words += _fila_words([('Resumen', 280, 325)], top=178)
        p3_words += _fila_words([('Saldo', 200, 228), ('Inicial', 232, 260), ('4.737.849,91', 340, 400)], top=194)
        p3_words += _fila_words([('Total', 200, 225), ('Débitos', 229, 265), ('(286)', 269, 292), ('5.742.542,05', 340, 400)], top=208)
        p3_words += _fila_words([('Saldo', 200, 228), ('Final', 232, 256), ('3.923.277,66', 340, 400)], top=222)
        p3_words += _bdt_footer(3, 3)

        tabla_resumen_p3 = [
            ['Saldo Inicial', '4.737.849,91'],
            ['Total Débitos (286)', '5.742.542,05'],
            ['Saldo Final', '3.923.277,66'],
        ]

        fake_pdf = _FakePdf([
            _FakePage(p1_words, table_default=None),
            _FakePage(p2_words, table_default=None),
            _FakePage(p3_words, table_default=tabla_resumen_p3),
        ])

        with patch('pdfplumber.open', return_value=fake_pdf):
            filas = extraer_tabla_pdf(BytesIO(b'%PDF-1.4 fake'))

        # 1 encabezado + 3 (pág 1) + 2 (pág 2) + 2 (pág 3) = 8 filas exactas.
        self.assertEqual(len(filas), 8)
        self.assertEqual(filas[0], ['Fecha', 'Referencia', 'Código', 'Descripción', 'Débito', 'Crédito', 'Saldo'])

        # Página 1: descripción completa en col 3, sin contaminación de Código ni pie de página.
        self.assertEqual(filas[1], ['01-10-2026', '900033179', 'NC', 'CR. INM. 0191 2100024897', '0,00', '27.500,00', '4.765.349,91'])
        self.assertEqual(filas[2], ['01-10-2026', '934126624', 'ND', 'CR. INM. 0128 1301036632', '24.070,00', '0,00', '4.823.856,55'])
        self.assertEqual(filas[3], ['01-10-2026', '518451804', 'ND', 'COM.VDG CASTIG.BDT/S7B 451804', '14,00', '0,00', '4.838.551,45'])

        # Página 2: sin encabezado propio, columnas alineadas idénticamente.
        self.assertEqual(filas[4], ['05-10-2026', '105033477', 'NC', 'TRANSFERENCIA A TERCEROS', '0,00', '26.140,08', '4.866.949,58'])
        self.assertEqual(filas[5], ['06-10-2026', '471691466', 'ND', 'CR. INM. 0102 0102442240', '24.080,85', '0,00', '5.040.422,53'])

        # Página 3: transacciones extraídas (no el Resumen) y sin pie/resumen pegado.
        self.assertEqual(filas[6], ['30-10-2026', '731265342', 'NC', 'CR. INM. 0102 0001572951', '0,00', '28.456,00', '3.918.818,24'])
        self.assertEqual(filas[7], ['30-10-2026', '', 'ND', 'CARGO EMISION EDO DE CUENTA', '54,00', '0,00', '3.918.764,24'])

    def test_bancaribe_con_fecha_mes_texto_y_linea_de_continuacion(self):
        words = []
        words += _fila_words([
            ('Fecha', 30, 60),
            ('Referencia', 90, 145),
            ('Descripción', 170, 230),
            ('Débito', 350, 385),
            ('Crédito', 440, 475),
        ], top=100)
        words += _fila_words([
            ('01-JUL-2026', 30, 80),
            ('428951916672', 90, 155),
            ('ND', 170, 185), ('EMISION', 189, 230),
            ('1.250,50', 350, 390),
        ], top=120)
        # Línea de continuación pegada (salto 12pt)
        words += _fila_words([
            ('DE', 170, 184), ('CUENTA', 188, 226),
        ], top=132)
        words += _fila_words([
            ('02-JUL-2026', 30, 80),
            ('1142001139734', 90, 158),
            ('NC', 170, 185), ('TRANSF', 189, 226),
            ('14.320,00', 440, 485),
        ], top=148)

        tabla_degenerada = [
            ['Fecha', 'Referencia', 'Descripción', 'Débito', 'Crédito'],
            ['01-JUL-2026\n\n02-JUL-2026\n\n03-JUL-2026\n\n04-JUL-2026', '...', '...', '...', '...'],
        ]
        fake_pdf = _FakePdf([_FakePage(words, table_default=tabla_degenerada)])

        with patch('pdfplumber.open', return_value=fake_pdf):
            filas = extraer_tabla_pdf(BytesIO(b'%PDF-1.4 fake'))

        self.assertEqual(len(filas), 3)
        self.assertEqual(filas[1], ['01-JUL-2026', '428951916672', 'ND EMISION DE CUENTA', '1.250,50', ''])
        self.assertEqual(filas[2], ['02-JUL-2026', '1142001139734', 'NC TRANSF', '', '14.320,00'])

    def test_pdf_sin_texto_lanza_error(self):
        fake_pdf = _FakePdf([_FakePage([], table_default=None)])
        with patch('pdfplumber.open', return_value=fake_pdf):
            with self.assertRaises(PdfSinTablaError):
                extraer_tabla_pdf(BytesIO(b'%PDF-1.4 empty'))
