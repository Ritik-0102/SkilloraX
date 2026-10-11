from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User

@admin.register(User)
class SkilloraXUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("SkilloraX profile", {"fields": ("role", "display_name")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("SkilloraX profile", {"fields": ("email", "role", "display_name")}),
    )
    list_display = ("username", "email", "role", "is_staff", "is_active")
    list_filter = ("role", "is_staff", "is_active")
