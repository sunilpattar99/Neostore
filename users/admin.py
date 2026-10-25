from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import NeoStoreUser


# Register your models here.


@admin.register(NeoStoreUser)
class NeoStoreUserAdmin(UserAdmin):
    model = NeoStoreUser
    list_display = ['email', 'username', 'phone_number', 'is_staff']
    fieldsets = UserAdmin.fieldsets + (
        ('NeoStore Info', {'fields': ('phone_number', 'address')}),
    )