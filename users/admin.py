from django.contrib import admin
from users.models import User
from django.contrib.auth.admin import UserAdmin

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('Дополнительная информация', {'fields': ('role',)}),
    )

from .models import ManagerCode


@admin.register(ManagerCode)
class ManagerCodeAdmin(admin.ModelAdmin):
    list_display = ('user',)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
