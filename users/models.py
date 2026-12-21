from django.db import models
from django.contrib.auth.models import AbstractUser


# Create your models here.
class User(AbstractUser):
    ROLE_CHOICES = (
        ('user', 'User'),
        ('manager', 'Manager'),
        ('admin', 'Admin'),
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='user') 


def __str__(self):
        return self.email


class ManagerCode(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    encoded = models.CharField(max_length=256, editable=False)



class MailChallenge(models.Model):
    user = models.OneToOneField(User, primary_key=True, on_delete=models.CASCADE)
    encoded = models.CharField(max_length=256)
    created = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)


class CustomerIdentity(models.Model):
    user = models.OneToOneField(User, primary_key=True, on_delete=models.CASCADE)
    provider = models.CharField(max_length=12)
    subject = models.CharField(max_length=255)

    class Meta:
        unique_together = [('provider','subject')]
