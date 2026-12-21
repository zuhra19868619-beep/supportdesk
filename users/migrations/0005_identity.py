from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('users','0004_managercode')]
    operations = [
        migrations.CreateModel(name='MailChallenge',fields=[
            ('user',models.OneToOneField(primary_key=True,serialize=False,to='users.user',on_delete=models.CASCADE)),
            ('encoded',models.CharField(max_length=256)),
            ('created',models.DateTimeField()),
            ('attempts',models.PositiveSmallIntegerField(default=0))]),
        migrations.CreateModel(name='CustomerIdentity',fields=[
            ('user',models.OneToOneField(primary_key=True,serialize=False,to='users.user',on_delete=models.CASCADE)),
            ('provider',models.CharField(max_length=12)),
            ('subject',models.CharField(max_length=255))],options={'unique_together':{('provider','subject')}})]
