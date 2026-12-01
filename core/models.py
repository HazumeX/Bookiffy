import secrets
import string
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class ServiceCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Service categories'

    def __str__(self):
        return self.name


class ServiceItem(models.Model):
    SERVICE_TYPE_HOME = 'home_service'
    SERVICE_TYPE_VEHICLE = 'vehicle_rental'
    SERVICE_TYPE_VENUE = 'event_venue'
    SERVICE_TYPE_EQUIPMENT = 'equipment_rental'

    SERVICE_TYPE_CHOICES = [
        (SERVICE_TYPE_HOME, 'Spa & Home Service'),
        (SERVICE_TYPE_VEHICLE, 'Vehicle Rental'),
        (SERVICE_TYPE_VENUE, 'Event & Venue Space'),
        (SERVICE_TYPE_EQUIPMENT, 'Equipment & Gear Rental'),
    ]

    category = models.ForeignKey(
        ServiceCategory,
        on_delete=models.CASCADE,
        related_name='services',
    )
    title = models.CharField(max_length=200)
    service_type = models.CharField(
        max_length=30,
        choices=SERVICE_TYPE_CHOICES,
        default=SERVICE_TYPE_HOME,
    )
    price = models.DecimalField(max_digits=10, decimal_places=2)
    driver_fee_per_hour = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text='Extra hourly rate when customer chooses With Driver (vehicle rentals).',
    )
    description = models.TextField(blank=True)
    image_url = models.CharField(
        max_length=500,
        blank=True,
        default='core/images/hot_stone.jpg',
        help_text='Static path (e.g., core/images/vios_2023.jpg) or image URL.',
    )
    max_capacity = models.PositiveIntegerField(default=5)
    duration_minutes = models.PositiveIntegerField(default=60)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['category__display_order', 'title']

    def __str__(self):
        return self.title

    @property
    def is_home_service(self):
        return self.service_type == self.SERVICE_TYPE_HOME

    @property
    def is_vehicle_rental(self):
        return self.service_type == self.SERVICE_TYPE_VEHICLE

    @property
    def is_equipment_rental(self):
        return self.service_type == self.SERVICE_TYPE_EQUIPMENT

    @property
    def is_rental(self):
        return self.service_type in (self.SERVICE_TYPE_VEHICLE, self.SERVICE_TYPE_EQUIPMENT)

    @property
    def is_event_venue(self):
        return self.service_type == self.SERVICE_TYPE_VENUE

    @property
    def billing_unit_label(self):
        return 'event' if self.is_event_venue else 'hr'


class Booking(models.Model):
    STATUS_PENDING = 'Pending'
    STATUS_CONFIRMED = 'Confirmed'
    STATUS_COMPLETED = 'Completed'
    STATUS_CANCEL_REQ = 'Cancellation Requested'
    STATUS_CANCELLED = 'Cancelled'
    STATUS_DECLINED = 'Declined'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_CONFIRMED, 'Confirmed'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCEL_REQ, 'Cancellation Requested'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_DECLINED, 'Declined'),
    ]

    PAYMENT_GCASH = 'GCash'
    PAYMENT_MAYA = 'Maya'
    PAYMENT_BANK = 'Bank Transfer'
    PAYMENT_VENUE = 'Pay at Venue'

    PAYMENT_METHOD_CHOICES = [
        (PAYMENT_GCASH, 'GCash'),
        (PAYMENT_MAYA, 'Maya'),
        (PAYMENT_BANK, 'Bank Transfer'),
        (PAYMENT_VENUE, 'Cash / Pay at Venue'),
    ]

    PAY_STATUS_UNPAID = 'Unpaid'
    PAY_STATUS_PAID = 'Paid'
    PAY_STATUS_REFUND_PENDING = 'Refund Pending'
    PAY_STATUS_REFUNDED = 'Refunded'

    PAYMENT_STATUS_CHOICES = [
        (PAY_STATUS_UNPAID, 'Unpaid'),
        (PAY_STATUS_PAID, 'Paid'),
        (PAY_STATUS_REFUND_PENDING, 'Refund Pending'),
        (PAY_STATUS_REFUNDED, 'Refunded'),
    ]

    ASSET_SCHEDULED = 'Scheduled'
    ASSET_ACTIVE = 'Active / In Use'
    ASSET_RETURNED = 'Returned'
    ASSET_LOCKED = 'Engine Locked'
    ASSET_ALERT = 'Alert Triggered'

    ASSET_STATUS_CHOICES = [
        (ASSET_SCHEDULED, 'Scheduled'),
        (ASSET_ACTIVE, 'Active / In Use'),
        (ASSET_RETURNED, 'Returned'),
        (ASSET_LOCKED, 'Engine Locked'),
        (ASSET_ALERT, 'Alert Triggered'),
    ]

    booking_id = models.CharField(max_length=20, unique=True, db_index=True)
    access_pin = models.CharField(max_length=10, blank=True)
    customer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bookings',
    )

    user_name = models.CharField(max_length=120)
    user_email = models.EmailField()
    user_phone = models.CharField(max_length=30)
    customer_address = models.TextField(blank=True)

    service_item = models.ForeignKey(
        ServiceItem,
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    booking_date = models.DateField()
    booking_time = models.TimeField()
    return_date = models.DateField(null=True, blank=True)
    return_time = models.TimeField(null=True, blank=True)
    booked_units = models.PositiveIntegerField(default=1)

    driver_option = models.CharField(max_length=30, blank=True)
    special_request = models.TextField(blank=True)

    is_extended = models.BooleanField(default=False)
    extension_hours = models.PositiveIntegerField(default=0)

    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(
        max_length=50,
        choices=PAYMENT_METHOD_CHOICES,
        default=PAYMENT_GCASH,
    )
    payment_status = models.CharField(
        max_length=30,
        choices=PAYMENT_STATUS_CHOICES,
        default=PAY_STATUS_UNPAID,
    )
    payment_reference = models.CharField(max_length=80, blank=True)

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    cancellation_reason = models.TextField(blank=True)
    decline_reason = models.TextField(blank=True)
    admin_notes = models.TextField(blank=True)

    asset_status = models.CharField(
        max_length=30,
        choices=ASSET_STATUS_CHOICES,
        default=ASSET_SCHEDULED,
    )
    last_known_location = models.CharField(
        max_length=150,
        default='Kidapawan City Hub (GPS Ready)',
    )

    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    is_review_visible = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.booking_id} - {self.user_name}'

    @classmethod
    def generate_unique_booking_id(cls):
        for _ in range(30):
            candidate = 'BK-' + ''.join(secrets.choice(string.digits) for _ in range(6))
            if not cls.objects.filter(booking_id=candidate).exists():
                return candidate
        return 'BK-' + secrets.token_hex(4).upper()

    @classmethod
    def generate_access_pin(cls):
        alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
        return ''.join(secrets.choice(alphabet) for _ in range(6))

    def save(self, *args, **kwargs):
        if not self.booking_id:
            self.booking_id = self.generate_unique_booking_id()
        if not self.access_pin:
            self.access_pin = self.generate_access_pin()
        super().save(*args, **kwargs)

    def get_start_datetime(self):
        dt = datetime.combine(self.booking_date, self.booking_time)
        return timezone.make_aware(dt, timezone.get_current_timezone())

    def get_end_datetime(self):
        if self.return_date and self.return_time:
            end_dt = datetime.combine(self.return_date, self.return_time)
            end_dt = timezone.make_aware(end_dt, timezone.get_current_timezone())
            if self.extension_hours:
                end_dt += timedelta(hours=self.extension_hours)
            return end_dt
        total_minutes = (self.service_item.duration_minutes or 60) * max(1, self.booked_units)
        total_minutes += self.extension_hours * 60
        return self.get_start_datetime() + timedelta(minutes=total_minutes)

    @property
    def is_overdue(self):
        if not self.service_item.is_rental:
            return False
        if self.status not in (self.STATUS_CONFIRMED, self.STATUS_PENDING):
            return False
        if self.asset_status == self.ASSET_RETURNED:
            return False
        return timezone.localtime() > self.get_end_datetime()

    def is_owned_by(self, user, session, admin_user=None):
        """Strict ownership check: owner account, verified session booking, or staff."""
        if admin_user and admin_user.is_authenticated and admin_user.is_staff:
            return True
        if user.is_authenticated and user.is_staff:
            return True
        if user.is_authenticated and self.customer_id and self.customer_id == user.id:
            return True
        session_ids = session.get('owned_booking_ids', [])
        if self.booking_id in session_ids:
            return True
        return False


class SupportTicket(models.Model):
    STATUS_OPEN = 'Open'
    STATUS_IN_PROGRESS = 'In Progress'
    STATUS_RESOLVED = 'Resolved'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Open'),
        (STATUS_IN_PROGRESS, 'In Progress'),
        (STATUS_RESOLVED, 'Resolved'),
    ]

    ticket_ref = models.CharField(max_length=20, unique=True, db_index=True)
    customer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='support_tickets',
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='support_tickets',
    )
    booking_id_input = models.CharField(max_length=30, blank=True)
    sender_name = models.CharField(max_length=120)
    sender_contact = models.CharField(max_length=120)
    topic = models.CharField(max_length=100, default='General Inquiry')
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    staff_response = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.ticket_ref} - {self.topic} ({self.status})'

    @classmethod
    def generate_unique_ref(cls):
        for _ in range(30):
            candidate = 'SUP-' + ''.join(secrets.choice(string.digits) for _ in range(5))
            if not cls.objects.filter(ticket_ref=candidate).exists():
                return candidate
        return 'SUP-' + secrets.token_hex(3).upper()

    def save(self, *args, **kwargs):
        if not self.ticket_ref:
            self.ticket_ref = self.generate_unique_ref()
        super().save(*args, **kwargs)
