import uuid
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

class StaffSecurity(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="staff_security")
    email = models.EmailField(max_length=254, null=True, blank=True, unique=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    epoch = models.UUIDField(default=uuid.uuid4, editable=False)
    sent_at = models.DateTimeField(null=True, blank=True)


class StaffOTP(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    epoch = models.UUIDField()
    binding = models.CharField(max_length=64)
    digest = models.CharField(max_length=64)
    created = models.DateTimeField()
    sent = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used = models.BooleanField(default=False)


class LoginLimit(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    expires = models.DateTimeField(db_index=True)


class SecurityEvent(models.Model):
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    kind = models.CharField(max_length=40)
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    ip = models.GenericIPAddressField(null=True)
    client = models.CharField(max_length=100, blank=True)
