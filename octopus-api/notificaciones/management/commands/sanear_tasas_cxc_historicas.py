"""Auditoría y saneamiento explícito de ventas CxC legacy sin tasa ni total_ves.

Uso recomendado:
  1. Auditar (sin escribir en BD):
     python manage.py sanear_tasas_cxc_historicas
  2. Aplicar backfill usando exclusivamente la tasa histórica vigente en la fecha
     de cada venta (nunca la tasa actual posterior):
     python manage.py sanear_tasas_cxc_historicas --aplicar
  3. Regularizar una venta puntual con tasa aprobada por administración:
     python manage.py sanear_tasas_cxc_historicas --venta-id 42 --tasa-manual 45.50 --aplicar
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import F, Q

from cantina.models import CargoCantina, TasaCantina, VentaCantina
from cobranza.models import TasaCambio


CERO = Decimal('0.00')
CENTAVO = Decimal('0.01')


def resolver_tasa_historica_para_fecha(fecha_venta):
    """Devuelve `(valor_bs, fuente)` vigente en `fecha_venta`, o `(None, None)`.

    Replica la regla de `cantina.utils.tasa_cantina_activa()`, pero acotada
    estrictamente a registros `<= fecha_venta` para no usar nunca tasas posteriores.
    """
    modo = (
        TasaCantina.objects.filter(vigente_desde__lte=fecha_venta)
        .order_by('-vigente_desde', '-id')
        .first()
    )
    if modo and modo.fuente == 'manual' and modo.valor_bs and modo.valor_bs > 0:
        return modo.valor_bs, f'TasaCantina manual ({modo.vigente_desde:%Y-%m-%d})'

    tasa_bcv = (
        TasaCambio.objects.filter(fecha__lte=fecha_venta)
        .order_by('-fecha', '-id')
        .first()
    )
    if tasa_bcv and tasa_bcv.valor_bs and tasa_bcv.valor_bs > 0:
        return tasa_bcv.valor_bs, f'TasaCambio BCV ({tasa_bcv.fecha:%Y-%m-%d})'

    return None, None


class Command(BaseCommand):
    help = (
        'Audita y opcionalmente sanea ventas CxC legacy sin tasa_aplicada ni '
        'total_ves válidos, usando solo tasas históricas de la fecha de venta '
        'o una tasa manual aprobada explícitamente.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--aplicar',
            action='store_true',
            help='Aplica los cambios en BD. Sin este flag solo ejecuta auditoría (dry-run).',
        )
        parser.add_argument(
            '--incluir-pagados',
            action='store_true',
            help='Incluye también cargos ya pagados (por defecto solo pendientes).',
        )
        parser.add_argument(
            '--venta-id',
            type=int,
            default=None,
            help='Restringe la operación a una VentaCantina específica.',
        )
        parser.add_argument(
            '--tasa-manual',
            type=str,
            default=None,
            help='Tasa explícita aprobada por administración (requiere --venta-id).',
        )

    def handle(self, *args, **options):
        aplicar = options['aplicar']
        incluir_pagados = options['incluir_pagados']
        venta_id = options['venta_id']
        tasa_manual_raw = options['tasa_manual']

        tasa_manual = None
        if tasa_manual_raw is not None:
            if venta_id is None:
                raise CommandError('--tasa-manual requiere especificar --venta-id para evitar sobrescrituras masivas.')
            try:
                tasa_manual = Decimal(tasa_manual_raw)
            except InvalidOperation as exc:
                raise CommandError(f'Tasa manual inválida: {tasa_manual_raw}') from exc
            if tasa_manual <= 0:
                raise CommandError('La tasa manual debe ser mayor que cero.')

        qs = (
            CargoCantina.objects.exclude(estado='anulado')
            .select_related('venta')
            .filter(
                Q(venta__tasa_aplicada__isnull=True) | Q(venta__tasa_aplicada__lte=0),
                Q(venta__total_ves__isnull=True) | Q(venta__total_ves__lte=0),
            )
            .order_by('creado_en', 'id')
        )
        if not incluir_pagados:
            qs = qs.filter(monto_usd__gt=F('monto_pagado'))
        if venta_id is not None:
            qs = qs.filter(venta_id=venta_id)

        cargos = list(qs)
        if not cargos:
            self.stdout.write(self.style.SUCCESS('No se encontraron cargos CxC sin tasa ni total_ves histórico.'))
            return

        modo_txt = 'APLICAR' if aplicar else 'DRY-RUN (sin cambios)'
        self.stdout.write(f'[{modo_txt}] Cargos CxC legacy detectados: {len(cargos)}')

        actualizados = 0
        sin_tasa = 0

        with transaction.atomic():
            for cargo in cargos:
                venta = cargo.venta
                if tasa_manual is not None:
                    tasa, fuente = tasa_manual, 'Tasa manual administrativa'
                else:
                    tasa, fuente = resolver_tasa_historica_para_fecha(venta.creado_en)

                if tasa is None:
                    sin_tasa += 1
                    self.stdout.write(
                        self.style.WARNING(
                            f'  OMITIDO cargo={cargo.id} venta={venta.id} fecha={venta.creado_en:%Y-%m-%d} '
                            f'area={cargo.area} total_usd={venta.total_usd}: SIN_TASA_HISTORICA'
                        )
                    )
                    continue

                total_ves = (venta.total_usd * tasa).quantize(CENTAVO, rounding=ROUND_HALF_UP)
                if aplicar:
                    VentaCantina.objects.filter(pk=venta.pk).update(
                        tasa_aplicada=tasa,
                        total_ves=total_ves,
                    )
                    actualizados += 1
                    estado = 'ACTUALIZADO'
                else:
                    estado = 'PROPUESTO'

                self.stdout.write(
                    f'  {estado} cargo={cargo.id} venta={venta.id} fecha={venta.creado_en:%Y-%m-%d} '
                    f'area={cargo.area} tasa={tasa} total_ves={total_ves} fuente="{fuente}"'
                )

        if aplicar:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Resumen: {actualizados} ventas saneadas, {sin_tasa} omitidas sin tasa histórica.'
                )
            )
        else:
            self.stdout.write(
                f'Resumen dry-run: {len(cargos) - sin_tasa} saneables, {sin_tasa} sin tasa histórica. '
                'Ejecuta con --aplicar para guardar cambios.'
            )
