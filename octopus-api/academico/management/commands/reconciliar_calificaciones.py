from django.core.management.base import BaseCommand, CommandError

from academico.calificaciones import reconciliar_fuente_calificacion
from academico.models import Lapso, Materia


class Command(BaseCommand):
    help = 'Selecciona explícitamente la fuente canónica para una materia y lapso coexistentes.'

    def add_arguments(self, parser):
        parser.add_argument('--materia', type=int, required=True)
        parser.add_argument('--lapso', type=int, required=True)
        parser.add_argument('--motor', choices=('legacy', 'plan'), required=True)

    def handle(self, *args, **options):
        materia = Materia.objects.filter(pk=options['materia']).first()
        lapso = Lapso.objects.filter(pk=options['lapso']).first()
        if materia is None or lapso is None:
            raise CommandError('Materia o lapso inexistente.')

        try:
            config = reconciliar_fuente_calificacion(
                materia, lapso, options['motor'], origen='reconciliacion_manual',
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.SUCCESS(
            f'Fuente canónica actualizada: materia={materia.id}, lapso={lapso.id}, motor={config.motor}.'
        ))
