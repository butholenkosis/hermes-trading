"""
Change a user's access tier.

    python manage.py set_role you@example.com premium
    python manage.py set_role admin@example.com admin
    python manage.py set_role --all-seeded premium      # seed_user_* accounts
"""
from django.core.management.base import BaseCommand, CommandError

from trading_app.models import User


class Command(BaseCommand):
    help = 'Set a user role: retail, premium or admin'

    def add_arguments(self, p):
        p.add_argument('email', nargs='?')
        p.add_argument('role', choices=[r for r, _ in User.ROLE_CHOICES])
        p.add_argument('--all-seeded', action='store_true')

    def handle(self, *a, **o):
        if o['all_seeded']:
            n = User.objects.filter(email__endswith='@hermes.test').update(role=o['role'])
            self.stdout.write(self.style.SUCCESS(f'{n} seeded users are now {o["role"]}'))
            return
        if not o['email']:
            raise CommandError('Give an email or --all-seeded')
        n = User.objects.filter(email__iexact=o['email']).update(role=o['role'])
        if not n:
            raise CommandError(f'No user with email {o["email"]}')
        self.stdout.write(self.style.SUCCESS(f'{o["email"]} is now {o["role"]}'))
