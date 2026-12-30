from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMINISTRATOR = "administrator", "Administrator"
        INVESTIGATOR = "investigator", "Investigator"
        ACCOUNTS = "accounts", "Accounts Staff"
        READ_ONLY = "read_only", "Read Only"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.INVESTIGATOR)
    department = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    mfa_enabled = models.BooleanField(default=False)
    mfa_secret = models.CharField(max_length=64, blank=True)

    def can_administer(self):
        return self.role == self.Role.ADMINISTRATOR
