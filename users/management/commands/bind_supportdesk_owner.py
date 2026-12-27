from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from tickets.models import Operator, Policy
from users.models import StaffOTP, StaffSecurity, User


class Command(BaseCommand):
    help="Первичное закрепление уже проверенного ID владельца; не переназначает существующего владельца."

    def add_arguments(self,parser):
        parser.add_argument("--user-id",type=int,required=True)

    @transaction.atomic
    def handle(self,*args,**opts):
        user=User.objects.select_for_update().filter(pk=opts["user_id"],role="manager",is_active=True).first()
        if not user or Operator.objects.filter(user=user).exists():
            raise CommandError("Нужен активный неоператорский аккаунт менеджера; подтвердите его ID отдельно.")
        config,_=Policy.objects.select_for_update().get_or_create(pk=1)
        if config.chief_id and config.chief_id!=user.pk:
            raise CommandError("Владелец уже закреплён, перенос запрещён.")
        if not config.chief_id:
            config.chief=user
            config.save(update_fields=["chief"])
            StaffOTP.objects.filter(user=user).delete()
            StaffSecurity.objects.filter(user=user).delete()
        self.stdout.write(self.style.SUCCESS(f"Владелец закреплён: ID {user.pk}."))
