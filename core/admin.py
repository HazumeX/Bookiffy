from django.contrib import admin
from .models import Booking, ServiceCategory, ServiceItem, SupportTicket


@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'display_order')
    ordering = ('display_order', 'name')


@admin.register(ServiceItem)
class ServiceItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'service_type', 'price', 'max_capacity', 'is_active')
    list_filter = ('category', 'service_type', 'is_active')
    search_fields = ('title', 'description')


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        'booking_id', 'user_name', 'service_item', 'booking_date',
        'booking_time', 'total_price', 'payment_status', 'status',
    )
    list_filter = ('status', 'payment_status', 'payment_method', 'service_item__category')
    search_fields = ('booking_id', 'user_name', 'user_email', 'user_phone')


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    list_display = ('ticket_ref', 'sender_name', 'topic', 'status', 'created_at')
    list_filter = ('status', 'topic')
    search_fields = ('ticket_ref', 'sender_name', 'sender_contact', 'message')
