from django.contrib.admin.apps import AdminConfig


class SupportDeskAdminConfig(AdminConfig):
    default_site="users.admin_site.MaintenanceAdminSite"
