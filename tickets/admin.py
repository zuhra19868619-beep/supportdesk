from django.contrib import admin
from tickets.models import Category, Ticket, Comment

# Register your models here.
admin.site.register(Category)
admin.site.register(Comment)


class TicketAdmin(admin.ModelAdmin):
    list_display = ('title', 'status', 'category', 'author', 'created_at', 'updated_at')


admin.site.register(Ticket, TicketAdmin)


