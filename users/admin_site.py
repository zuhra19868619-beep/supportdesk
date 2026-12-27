from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError


class MaintenanceLogin(AdminAuthenticationForm):
    def confirm_login_allowed(self,user):
        super().confirm_login_allowed(user)
        if user.role=="manager":
            raise ValidationError("Менеджеры входят через SupportDesk с кодом из письма.")


class MaintenanceAdminSite(AdminSite):
    login_form=MaintenanceLogin

    def has_permission(self,request):
        return super().has_permission(request) and request.user.role!="manager"
