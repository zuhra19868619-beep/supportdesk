from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    # Manager identities (including the pinned owner) are managed only in CRM.
    def get_queryset(self, request):
        return super().get_queryset(request).exclude(role="manager")

    def has_view_permission(self, request, obj=None):
        return (obj is None or obj.role!="manager") and super().has_view_permission(request,obj)

    def has_change_permission(self, request, obj=None):
        return (obj is None or obj.role!="manager") and super().has_change_permission(request,obj)

    def has_delete_permission(self, request, obj=None):
        return (obj is None or obj.role!="manager") and super().has_delete_permission(request,obj)
