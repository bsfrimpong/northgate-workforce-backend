from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from northgate_backend.modules.companies.models import Company, CompanyMembership
from northgate_backend.modules.core.supabase_auth import SupabaseAuthError, create_auth_user, list_auth_users


User = get_user_model()


class Command(BaseCommand):
    help = "Bootstrap the first platform super admin, company, and company admin."

    def add_arguments(self, parser):
        parser.add_argument("--platform-email", required=True)
        parser.add_argument("--platform-name", required=True)
        parser.add_argument("--company-name", required=True)
        parser.add_argument("--company-slug", required=True)
        parser.add_argument("--company-admin-email", required=True)
        parser.add_argument("--company-admin-name", required=True)
        parser.add_argument("--company-admin-password", default="")
        parser.add_argument("--platform-password", default="")
        parser.add_argument("--activate-company", action="store_true")

    def _ensure_supabase_user(self, email: str, password: str, full_name: str):
        if not password:
            return
        try:
            existing_users = list_auth_users(email)
            if existing_users:
                return
            create_auth_user(email, password, full_name=full_name)
        except SupabaseAuthError as exc:
            raise CommandError(f"Unable to provision Supabase auth user for {email}: {exc}") from exc

    @transaction.atomic
    def handle(self, *args, **options):
        platform_email = options["platform_email"].strip().lower()
        platform_name = options["platform_name"].strip()
        company_name = options["company_name"].strip()
        company_slug = options["company_slug"].strip()
        company_admin_email = options["company_admin_email"].strip().lower()
        company_admin_name = options["company_admin_name"].strip()

        if not all(
            [
                platform_email,
                platform_name,
                company_name,
                company_slug,
                company_admin_email,
                company_admin_name,
            ]
        ):
            raise CommandError("All required fields must be provided.")

        platform_user, _ = User.objects.get_or_create(
            username=platform_email,
            defaults={
                "email": platform_email,
                "first_name": platform_name.split(" ")[0],
                "last_name": " ".join(platform_name.split(" ")[1:]),
            },
        )
        if options["platform_password"]:
            platform_user.set_password(options["platform_password"])
            platform_user.save(update_fields=["password"])
            self._ensure_supabase_user(platform_email, options["platform_password"], platform_name)

        company, company_created = Company.objects.get_or_create(
            slug=company_slug,
            defaults={
                "name": company_name,
                "status": Company.STATUS_ACTIVE if options["activate_company"] else Company.STATUS_PENDING,
            },
        )
        if not company_created and company.name != company_name:
            company.name = company_name
            company.save(update_fields=["name", "updated_at"])
        if options["activate_company"] and company.status != Company.STATUS_ACTIVE:
            company.status = Company.STATUS_ACTIVE
            company.save(update_fields=["status", "updated_at"])

        platform_membership, _ = CompanyMembership.objects.get_or_create(
            company=None,
            auth_user=platform_user,
            role=CompanyMembership.ROLE_PLATFORM_SUPER_ADMIN,
            defaults={
                "full_name": platform_name,
                "email": platform_email,
                "status": CompanyMembership.STATUS_ACTIVE,
            },
        )

        company_admin_user, _ = User.objects.get_or_create(
            username=company_admin_email,
            defaults={
                "email": company_admin_email,
                "first_name": company_admin_name.split(" ")[0],
                "last_name": " ".join(company_admin_name.split(" ")[1:]),
            },
        )
        if options["company_admin_password"]:
            company_admin_user.set_password(options["company_admin_password"])
            company_admin_user.save(update_fields=["password"])
            self._ensure_supabase_user(company_admin_email, options["company_admin_password"], company_admin_name)

        company_membership, _ = CompanyMembership.objects.get_or_create(
            company=company,
            auth_user=company_admin_user,
            role=CompanyMembership.ROLE_COMPANY_ADMIN,
            defaults={
                "full_name": company_admin_name,
                "email": company_admin_email,
                "status": CompanyMembership.STATUS_ACTIVE,
            },
        )

        self.stdout.write(self.style.SUCCESS("Bootstrap access created successfully."))
        self.stdout.write(f"Platform super admin membership ID: {platform_membership.id}")
        self.stdout.write(f"Company admin membership ID: {company_membership.id}")
        self.stdout.write(f"Company ID: {company.id}")
