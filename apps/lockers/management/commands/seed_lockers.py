"""Crea los casilleros por defecto de forma idempotente."""
from django.core.management.base import BaseCommand

from apps.lockers.models import Locker


class Command(BaseCommand):
    help = 'Crea los casilleros iniciales (8 por defecto), todos libres.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--count',
            type=int,
            default=8,
            help='Número de casilleros a garantizar (por defecto 8).',
        )

    def handle(self, *args, **options):
        count = options['count']
        created = 0
        for number in range(1, count + 1):
            _, was_created = Locker.objects.get_or_create(number=number)
            created += int(was_created)
        total = Locker.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f'Casilleros creados: {created}. Total actual: {total}.'
            )
        )
