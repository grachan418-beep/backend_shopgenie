import sys
from django.core.management.base import BaseCommand, CommandError
from accounts.models import CustomUser


class Command(BaseCommand):
    help = "Creates a developer account for ShopGenie Developer Console."

    def add_arguments(self, parser):
        parser.add_argument("--email", type=str, help="Developer email address")
        parser.add_argument("--username", type=str, help="Developer username")
        parser.add_argument("--password", type=str, help="Developer password")

    def handle(self, *args, **options):
        email = options.get("email")
        username = options.get("username")
        password = options.get("password")

        if not email:
            email = input("Developer Email: ").strip()
        if not username:
            username = input("Developer Username: ").strip()
        if not password:
            import getpass
            password = getpass.getpass("Developer Password: ")

        if not email or not username or not password:
            raise CommandError("Email, username, and password are all required.")

        if CustomUser.objects.filter(email=email).exists():
            user = CustomUser.objects.get(email=email)
            if user.role != CustomUser.Role.DEVELOPER:
                raise CommandError(f"User with email {email} already exists with role '{user.role}'. Cannot convert automatically.")
            user.username = username
            user.set_password(password)
            user.is_active = True
            user.save()
            self.stdout.write(self.style.SUCCESS(f"Successfully updated developer account: {email}"))
            return

        if CustomUser.objects.filter(username=username).exists():
            raise CommandError(f"User with username '{username}' already exists.")

        user = CustomUser.objects.create_user(
            email=email,
            username=username,
            password=password,
            role=CustomUser.Role.DEVELOPER,
            is_staff=True,
            is_active=True,
        )
        self.stdout.write(self.style.SUCCESS(f"Successfully created developer account: {user.email} (Username: {user.username})"))
