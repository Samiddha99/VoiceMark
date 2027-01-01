"""python manage.py make_superuser you@college.edu : let a portal administrator open the Django admin panel."""
from django.core.management.base import BaseCommand, CommandError

from core.models import User


class Command(BaseCommand):
    help = "Give a portal administrator the right to open the Django admin panel at /admin/."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--remove", action="store_true", help="Take the right away again.")

    def handle(self, *args, email, remove, **options):
        person = User.objects.filter(email=User.objects.normalize_email(email)).first()
        if person is None:
            raise CommandError(f"No account uses {email}. Register your organisation in the portal first.")
        if not remove and not ((person.is_admin or person.is_hoi) and person.is_active):
            raise CommandError(f"{person.full_name} is not an active administrator or Head of Institute.")
        person.is_staff = person.is_superuser = not remove
        person.save(update_fields=["is_staff", "is_superuser"])
        self.stdout.write(self.style.SUCCESS(
            f"{person.full_name} can no longer open the Django admin panel." if remove
            else f"{person.full_name} can now open the Django admin panel at /admin/ with the usual password."))
