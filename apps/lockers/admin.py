"""Administración de casilleros, comandos y actividad."""
from django.contrib import admin

from .crypto import encrypt_code, generate_code
from .models import ActivityLog, DeviceCommand, Locker


@admin.register(Locker)
class LockerAdmin(admin.ModelAdmin):
    list_display = (
        'number',
        'owner',
        'claimed',
        'door_state',
        'online',
        'last_seen',
    )
    list_filter = ('claimed', 'door_state', 'online')
    search_fields = ('number', 'owner__username')
    readonly_fields = (
        'code_enc',
        'updated_at',
        'last_seen',
        'pin_fail_count',
        'pin_locked_until',
    )
    actions = ('regenerar_codigo', 'liberar_casillero')

    @admin.action(description='Regenerar código de 4 dígitos')
    def regenerar_codigo(self, request, queryset):
        for locker in queryset.filter(owner__isnull=False):
            code = generate_code()
            locker.code_enc = encrypt_code(code)
            locker.claimed = False
            locker.save(update_fields=['code_enc', 'claimed', 'updated_at'])
        self.message_user(request, 'Códigos regenerados. Entrégalos al usuario.')

    @admin.action(description='Liberar casillero')
    def liberar_casillero(self, request, queryset):
        queryset.update(
            owner=None,
            claimed=False,
            code_enc='',
            pin_fail_count=0,
            pin_locked_until=None,
        )
        self.message_user(request, 'Casilleros liberados.')


@admin.register(DeviceCommand)
class DeviceCommandAdmin(admin.ModelAdmin):
    list_display = ('request_id', 'locker', 'action', 'status', 'requested_by', 'created_at')
    list_filter = ('action', 'status')
    search_fields = ('request_id', 'locker__number', 'requested_by__username')
    readonly_fields = (
        'locker',
        'action',
        'request_id',
        'status',
        'requested_by',
        'created_at',
        'acked_at',
    )

    def has_add_permission(self, request):
        return False


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'role', 'user', 'locker')
    list_filter = ('role', 'action')
    search_fields = ('action', 'user__username', 'locker__number')
    readonly_fields = ('user', 'role', 'action', 'locker', 'detail', 'created_at')
    date_hierarchy = 'created_at'

    def has_add_permission(self, request):
        return False
