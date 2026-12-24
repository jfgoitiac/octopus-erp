from django.contrib import admin

from .models import FeedbackDashboard


@admin.register(FeedbackDashboard)
class FeedbackDashboardAdmin(admin.ModelAdmin):
    list_display = ('id', 'dashboard', 'tipo', 'estado', 'sede', 'usuario', 'creado_en')
    list_filter = ('dashboard', 'tipo', 'estado', 'sede')
    search_fields = ('dashboard', 'usuario__username', 'usuario__first_name', 'usuario__last_name')
    readonly_fields = ('creado_en',)
