from collections import Counter

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import migrations


def seed(apps,schema_editor):
    db=schema_editor.connection.alias
    user=apps.get_model("users","User")
    staff=apps.get_model("users","StaffSecurity")
    policy=apps.get_model("tickets","Policy")
    owner=policy.objects.using(db).filter(pk=1).values_list("chief_id",flat=True).first()
    def normalized(value):
        return (value or "").strip().casefold()
    emails=Counter(normalized(e) for e in user.objects.using(db).values_list("email",flat=True).iterator())
    reserved="zuhra19868619@gmail.com"
    for row in user.objects.using(db).filter(role="manager").iterator():
        email=normalized(row.email)
        address=None
        if row.pk!=owner and email and emails[email]==1:
            try:
                validate_email(email)
                local,domain=email.rsplit("@",1)
                alias=local.split("+",1)[0].replace(".","")+"@gmail.com" if domain in ("gmail.com","googlemail.com") else email
                if alias!=reserved and not user.objects.using(db).filter(username__iexact=email).exclude(pk=row.pk).exists():
                    address=email
            except ValidationError:
                pass
        staff.objects.using(db).get_or_create(user_id=row.pk,defaults={"email":address})


class Migration(migrations.Migration):
    dependencies=[("users","0006_loginlimit_securityevent_staffotp_staffsecurity"),("tickets","0026_alter_policy_chief")]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
