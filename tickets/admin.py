from django.contrib import admin
from tickets.models import Category, Ticket, Comment

# Register your models here.
admin.site.register(Category)
admin.site.register(Comment)


class TicketAdmin(admin.ModelAdmin):
    list_display = ('title', 'status', 'category', 'author', 'created_at', 'updated_at')


admin.site.register(Ticket, TicketAdmin)




from .models import Policy
from django.contrib import admin

@admin.register(Policy)
class PolicyAdmin(admin.ModelAdmin):
    readonly_fields=('chief',)
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self,request,obj=None):
        return request.user.is_superuser

    def has_add_permission(self,request):
        return False

    def has_delete_permission(self,request,obj=None):
        return False
