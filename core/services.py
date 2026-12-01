import math
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import Booking

ACTIVE_CAPACITY_STATUSES = (
    Booking.STATUS_PENDING,
    Booking.STATUS_CONFIRMED,
    Booking.STATUS_CANCEL_REQ,
)


def calculate_booking_pricing(item, booking_date, booking_time, return_date=None, return_time=None, driver_option=''):
    """Compute billable units, driver fee, and total price server-side."""
    if item.is_event_venue:
        units = 1
    elif item.is_rental and return_date and return_time:
        start_dt = datetime.combine(booking_date, booking_time)
        end_dt = datetime.combine(return_date, return_time)
        diff_seconds = (end_dt - start_dt).total_seconds()
        if diff_seconds <= 0:
            raise ValueError('Return date & time must be after the booking start date & time.')
        units = max(1, math.ceil(diff_seconds / 3600))
    else:
        dur = item.duration_minutes or 60
        units = max(1, math.ceil(dur / 60))

    extra_per_unit = Decimal('0.00')
    if item.is_vehicle_rental and driver_option == 'With Driver':
        extra_per_unit = item.driver_fee_per_hour or Decimal('0.00')

    effective_rate = item.price + extra_per_unit
    total = (effective_rate * Decimal(units)).quantize(Decimal('0.01'))
    return units, effective_rate, total


def count_overlapping_bookings(item, start_dt, end_dt, exclude_booking_id=None):
    """Count active bookings for a service whose interval overlaps [start_dt, end_dt)."""
    qs = Booking.objects.filter(
        service_item=item,
        status__in=ACTIVE_CAPACITY_STATUSES,
    ).select_related('service_item')

    if exclude_booking_id:
        qs = qs.exclude(booking_id=exclude_booking_id)

    overlapping = 0
    for existing in qs:
        ex_start = existing.get_start_datetime()
        ex_end = existing.get_end_datetime()
        if item.is_event_venue:
            if existing.booking_date == start_dt.date():
                overlapping += 1
        else:
            if start_dt < ex_end and end_dt > ex_start:
                overlapping += 1
    return overlapping


def grant_session_booking_access(request, booking_id):
    """Record a booking ID in the user's own session so guest owners can manage it."""
    owned = list(request.session.get('owned_booking_ids', []))
    if booking_id not in owned:
        owned.append(booking_id)
    request.session['owned_booking_ids'] = owned
    request.session.modified = True


def auto_complete_past_bookings():
    """Automatically complete Confirmed bookings whose end time has passed."""
    now = timezone.localtime()
    confirmed = Booking.objects.filter(status=Booking.STATUS_CONFIRMED).select_related('service_item')
    for b in confirmed:
        if now >= b.get_end_datetime():
            b.status = Booking.STATUS_COMPLETED
            if b.service_item.is_rental and b.asset_status in (Booking.ASSET_SCHEDULED, Booking.ASSET_ACTIVE):
                b.asset_status = Booking.ASSET_RETURNED
            b.save(update_fields=['status', 'asset_status', 'updated_at'])


def send_booking_notification(booking, subject, body):
    """Send transactional email via Django email backend (console in dev)."""
    if not booking.user_email:
        return
    try:
        send_mail(
            subject=f'[Bookiffy] {subject}',
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[booking.user_email],
            fail_silently=True,
        )
    except Exception:
        pass
