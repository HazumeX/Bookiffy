from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.models import User
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.http import require_POST

from .auth_helpers import get_admin_user
from .models import Booking, ServiceCategory, ServiceItem, SupportTicket
from .services import (
    auto_complete_past_bookings,
    calculate_booking_pricing,
    count_overlapping_bookings,
    grant_session_booking_access,
    send_booking_notification,
)


def landing_page(request):
    featured_services = ServiceItem.objects.filter(is_active=True).select_related('category')[:4]
    return render(request, 'core/landing.html', {'featured_services': featured_services})


def home_view(request):
    categories = ServiceCategory.objects.all()
    selected_cat = request.GET.get('category', '').strip()
    search_query = request.GET.get('q', '').strip()

    services = ServiceItem.objects.filter(is_active=True).select_related('category')
    if selected_cat.isdigit():
        services = services.filter(category_id=int(selected_cat))
    if search_query:
        services = services.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(category__name__icontains=search_query)
        )

    return render(request, 'core/home.html', {
        'categories': categories,
        'services': services,
        'selected_cat': selected_cat,
        'search_query': search_query,
    })


def about_view(request):
    return render(request, 'core/about.html')


def customer_support_view(request):
    ticket_ref = None

    if request.method == 'POST':
        sender_name = (request.POST.get('name') or '').strip()
        sender_contact = (request.POST.get('contact') or '').strip()
        booking_id_input = (request.POST.get('booking_id') or '').strip().upper()
        topic = (request.POST.get('topic') or 'General Inquiry').strip()
        message_text = (request.POST.get('message') or '').strip()

        if sender_name and sender_contact and message_text:
            linked_booking = None
            if booking_id_input:
                linked_booking = Booking.objects.filter(booking_id__iexact=booking_id_input).first()

            ticket = SupportTicket.objects.create(
                customer=request.user if request.user.is_authenticated else None,
                booking=linked_booking,
                booking_id_input=booking_id_input,
                sender_name=sender_name,
                sender_contact=sender_contact,
                topic=topic,
                message=message_text,
            )
            ticket_ref = ticket.ticket_ref
            messages.success(
                request,
                f"Your support request ({ticket.ticket_ref}) for '{topic}' has been saved. Our staff will respond shortly.",
            )
        else:
            messages.error(request, 'Please complete your name, contact details, and message.')

    my_tickets = []
    if request.user.is_authenticated:
        my_tickets = SupportTicket.objects.filter(customer=request.user)[:5]

    return render(request, 'core/customer_support.html', {
        'ticket_ref': ticket_ref,
        'my_tickets': my_tickets,
    })


def service_detail_view(request, item_id):
    item = get_object_or_404(ServiceItem, pk=item_id, is_active=True)
    today = timezone.localdate()

    if request.method == 'POST':
        full_name = (request.POST.get('full_name') or '').strip()
        phone = (request.POST.get('phone') or '').strip()
        b_date_raw = (request.POST.get('booking_date') or '').strip()
        b_time_raw = (request.POST.get('booking_time') or '').strip()
        r_date_raw = (request.POST.get('return_date') or '').strip() if item.is_rental else ''
        r_time_raw = (request.POST.get('return_time') or '').strip() if item.is_rental else ''
        customer_address = (request.POST.get('customer_address') or '').strip() if item.is_home_service else ''
        driver_option = (request.POST.get('driver_option') or 'Self-Drive').strip() if item.is_vehicle_rental else ''
        special_request = (request.POST.get('requests') or '').strip()
        agreed = request.POST.get('agree_rules')

        b_date = parse_date(b_date_raw)
        b_time = parse_time(b_time_raw)
        r_date = parse_date(r_date_raw) if r_date_raw else None
        r_time = parse_time(r_time_raw) if r_time_raw else None

        error = None
        if not agreed:
            error = "Please agree to Bookiffy's Rules & Regulations before continuing."
        elif not full_name or not phone:
            error = 'Full name and phone number are required.'
        elif item.is_home_service and not customer_address:
            error = 'Please enter your complete home service address.'
        elif not b_date or not b_time:
            error = 'Please select a valid booking date and time.'
        elif b_date < today:
            error = 'Booking date cannot be in the past.'
        elif b_date == today and timezone.make_aware(
            datetime.combine(b_date, b_time), timezone.get_current_timezone()
        ) < timezone.localtime() - timedelta(minutes=5):
            error = 'Booking time cannot be in the past.'
        elif item.is_rental and (not r_date or not r_time):
            error = 'Please select both a valid return date and return time for this rental.'

        units = 1
        if not error:
            try:
                units, _, _ = calculate_booking_pricing(
                    item, b_date, b_time, r_date, r_time, driver_option
                )
            except ValueError as exc:
                error = str(exc)

        if not error:
            start_dt = timezone.make_aware(datetime.combine(b_date, b_time), timezone.get_current_timezone())
            if item.is_rental and r_date and r_time:
                end_dt = timezone.make_aware(datetime.combine(r_date, r_time), timezone.get_current_timezone())
            else:
                end_dt = start_dt + timedelta(minutes=(item.duration_minutes or 60) * units)

            overlap_count = count_overlapping_bookings(item, start_dt, end_dt)
            if overlap_count >= item.max_capacity:
                error = (
                    f'Sorry, all {item.max_capacity} slot(s) for {item.title} are already booked '
                    f'during that schedule. Please pick another date or time.'
                )

        if error:
            messages.error(request, error)
            return render(request, 'core/service_detail.html', {
                'item': item,
                'today_iso': today.isoformat(),
                'form_data': request.POST,
            })

        request.session['pending_booking'] = {
            'item_id': item.id,
            'booking_date': b_date.isoformat(),
            'booking_time': b_time.strftime('%H:%M'),
            'return_date': r_date.isoformat() if r_date else '',
            'return_time': r_time.strftime('%H:%M') if r_time else '',
            'user_name': full_name,
            'user_phone': phone,
            'customer_address': customer_address,
            'driver_option': driver_option,
            'special_request': special_request,
        }
        return redirect('checkout')

    prefill_name = ''
    if request.user.is_authenticated:
        prefill_name = request.user.get_full_name().strip() or request.user.username

    return render(request, 'core/service_detail.html', {
        'item': item,
        'today_iso': today.isoformat(),
        'form_data': {'full_name': prefill_name},
    })


def checkout_view(request):
    pending = request.session.get('pending_booking')
    if not pending or not pending.get('item_id'):
        messages.error(request, 'Please choose a service and schedule first.')
        return redirect('home')

    item = get_object_or_404(ServiceItem, pk=pending['item_id'], is_active=True)
    b_date = parse_date(pending['booking_date'])
    b_time = parse_time(pending['booking_time'])
    r_date = parse_date(pending['return_date']) if pending.get('return_date') else None
    r_time = parse_time(pending['return_time']) if pending.get('return_time') else None
    driver_option = pending.get('driver_option', '')

    try:
        units, effective_rate, computed_total = calculate_booking_pricing(
            item, b_date, b_time, r_date, r_time, driver_option
        )
    except ValueError:
        messages.error(request, 'Invalid booking schedule. Please select your dates again.')
        return redirect('service_detail', item_id=item.id)

    if request.method == 'POST':
        user_email = (request.POST.get('email') or '').strip()
        payment_method = (request.POST.get('payment_method') or Booking.PAYMENT_GCASH).strip()
        payment_ref = (request.POST.get('payment_reference') or '').strip()

        valid_methods = {c[0] for c in Booking.PAYMENT_METHOD_CHOICES}
        if payment_method not in valid_methods:
            payment_method = Booking.PAYMENT_GCASH

        if not user_email:
            messages.error(request, 'Please enter an email address for your booking confirmation.')
            return redirect('checkout')

        if payment_method in (Booking.PAYMENT_GCASH, Booking.PAYMENT_MAYA, Booking.PAYMENT_BANK) and not payment_ref:
            messages.error(request, f'Please provide your {payment_method} reference or account number.')
            return redirect('checkout')

        start_dt = timezone.make_aware(datetime.combine(b_date, b_time), timezone.get_current_timezone())
        if item.is_rental and r_date and r_time:
            end_dt = timezone.make_aware(datetime.combine(r_date, r_time), timezone.get_current_timezone())
        else:
            end_dt = start_dt + timedelta(minutes=(item.duration_minutes or 60) * units)

        overlap_count = count_overlapping_bookings(item, start_dt, end_dt)
        if overlap_count >= item.max_capacity:
            final_status = Booking.STATUS_DECLINED
            payment_status = Booking.PAY_STATUS_UNPAID
            decline_msg = (
                f'All {item.max_capacity} slot(s) for {item.title} became full for this schedule. '
                f'Please book again with another date or time.'
            )
        else:
            # E-wallet / Bank Transfer bookings with reference are Confirmed & Paid; Pay at Venue awaits staff confirmation
            if payment_method == Booking.PAYMENT_VENUE:
                final_status = Booking.STATUS_PENDING
                payment_status = Booking.PAY_STATUS_UNPAID
            else:
                final_status = Booking.STATUS_CONFIRMED
                payment_status = Booking.PAY_STATUS_PAID
            decline_msg = ''

        booking = Booking.objects.create(
            customer=request.user if request.user.is_authenticated else None,
            user_name=pending.get('user_name') or 'Guest',
            user_email=user_email,
            user_phone=pending.get('user_phone') or '',
            customer_address=pending.get('customer_address', ''),
            service_item=item,
            booking_date=b_date,
            booking_time=b_time,
            return_date=r_date,
            return_time=r_time,
            booked_units=units,
            driver_option=driver_option,
            special_request=pending.get('special_request', ''),
            total_price=computed_total,
            payment_method=payment_method,
            payment_status=payment_status,
            payment_reference=payment_ref,
            status=final_status,
            decline_reason=decline_msg,
        )

        grant_session_booking_access(request, booking.booking_id)
        request.session['last_booking_id'] = booking.booking_id
        request.session.pop('pending_booking', None)

        send_booking_notification(
            booking,
            f'Booking {booking.booking_id} ({booking.status})',
            (
                f'Hi {booking.user_name},\n\n'
                f'Your booking for {item.title} is currently {booking.status}.\n'
                f'Booking ID: {booking.booking_id}\n'
                f'Access PIN (keep private): {booking.access_pin}\n'
                f'Schedule: {booking.booking_date} at {booking.booking_time}\n'
                f'Total: PHP {booking.total_price}\n'
            ),
        )
        return redirect('booking_confirm')

    default_email = request.user.email if request.user.is_authenticated else ''
    return render(request, 'core/checkout.html', {
        'item': item,
        'pending': pending,
        'total_units': units,
        'effective_rate': effective_rate,
        'computed_total': computed_total,
        'default_email': default_email,
    })


def booking_confirm_view(request):
    b_id = request.session.get('last_booking_id')
    booking = Booking.objects.select_related('service_item').filter(booking_id=b_id).first() if b_id else None
    return render(request, 'core/booking_confirm.html', {'booking': booking})


def ticket_view(request, booking_id):
    booking = get_object_or_404(Booking.objects.select_related('service_item'), booking_id=booking_id)
    if not booking.is_owned_by(request.user, request.session, admin_user=get_admin_user(request)):
        messages.error(
            request,
            'Access denied. Please sign in or verify your Booking ID and Email / Access PIN to view this ticket.',
        )
        return redirect('lookup_booking')
    return render(request, 'core/ticket.html', {'booking': booking})


def my_bookings_view(request):
    auto_complete_past_bookings()

    # STRICT OWNERSHIP FILTER: Users ONLY see their own bookings (never other customers' records)
    session_ids = request.session.get('owned_booking_ids', [])
    if request.user.is_authenticated:
        bookings = Booking.objects.filter(
            Q(customer=request.user) | Q(booking_id__in=session_ids)
        ).select_related('service_item').order_by('-created_at')
    elif session_ids:
        bookings = Booking.objects.filter(
            booking_id__in=session_ids
        ).select_related('service_item').order_by('-created_at')
    else:
        bookings = Booking.objects.none()

    # Public verified customer reviews (only visible reviews, never exposing private info)
    reviews = Booking.objects.filter(
        rating__isnull=False,
        is_review_visible=True,
    ).select_related('service_item').order_by('-updated_at')[:12]

    return render(request, 'core/my_bookings.html', {
        'bookings': bookings,
        'reviews': reviews,
    })


def lookup_booking_view(request):
    if request.method == 'POST':
        search_id = (request.POST.get('search_id') or '').strip().upper()
        verify_secret = (request.POST.get('verify_secret') or '').strip()

        booking = Booking.objects.filter(booking_id__iexact=search_id).first()
        if booking and verify_secret and (
            verify_secret.lower() == (booking.user_email or '').strip().lower()
            or verify_secret.upper() == (booking.access_pin or '').strip().upper()
        ):
            grant_session_booking_access(request, booking.booking_id)
            messages.success(request, f'Booking {booking.booking_id} verified! You can now view or manage it.')
            return redirect('ticket', booking_id=booking.booking_id)

        messages.error(
            request,
            'No matching booking found. Please check both your Booking ID and your Email or 6-character Access PIN.',
        )

    return render(request, 'core/lookup_booking.html')


@require_POST
def request_cancellation_view(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)

    # STRICT OWNERSHIP CHECK — prevents any other user from cancelling someone else's booking
    if not booking.is_owned_by(request.user, request.session):
        messages.error(request, 'Unauthorized: You can only cancel your own bookings.')
        return redirect('my_bookings')

    if booking.status not in (Booking.STATUS_PENDING, Booking.STATUS_CONFIRMED):
        messages.error(
            request,
            f'Booking {booking_id} cannot be cancelled while its status is "{booking.status}".',
        )
        return redirect('my_bookings')

    reason = (request.POST.get('cancel_reason') or '').strip()
    if not reason:
        messages.error(request, 'Please select a reason for cancellation.')
        return redirect('my_bookings')

    booking.status = Booking.STATUS_CANCEL_REQ
    booking.cancellation_reason = reason
    if booking.payment_status == Booking.PAY_STATUS_PAID:
        booking.payment_status = Booking.PAY_STATUS_REFUND_PENDING
    booking.save(update_fields=['status', 'cancellation_reason', 'payment_status', 'updated_at'])

    send_booking_notification(
        booking,
        f'Cancellation Requested ({booking.booking_id})',
        f'Hi {booking.user_name}, your cancellation request for {booking.booking_id} ({reason}) is under admin review.',
    )
    messages.success(
        request,
        f'Cancellation request for {booking.booking_id} has been submitted for admin review.',
    )
    return redirect('my_bookings')


@require_POST
def rate_booking(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)

    # STRICT OWNERSHIP CHECK — prevents strangers from forging ratings
    if not booking.is_owned_by(request.user, request.session):
        messages.error(request, 'Unauthorized: You can only rate your own completed bookings.')
        return redirect('my_bookings')

    if booking.status != Booking.STATUS_COMPLETED:
        messages.error(request, 'Only completed bookings can be rated.')
        return redirect('my_bookings')

    if booking.rating is not None:
        messages.error(request, 'You have already submitted a rating for this booking.')
        return redirect('my_bookings')

    raw_rating = (request.POST.get('rating') or '').strip()
    feedback = (request.POST.get('feedback') or '').strip()

    try:
        rating_val = int(raw_rating)
        if not (1 <= rating_val <= 5):
            raise ValueError
    except ValueError:
        messages.error(request, 'Please choose a valid rating between 1 and 5 stars.')
        return redirect('my_bookings')

    booking.rating = rating_val
    booking.feedback = feedback
    booking.save(update_fields=['rating', 'feedback', 'updated_at'])
    messages.success(request, f'Thank you for rating {booking.service_item.title}!')
    return redirect('my_bookings')


# ==========================================
# CUSTOMER AUTHENTICATION (NON-STAFF ONLY)
# ==========================================

def customer_signup_view(request):
    if request.user.is_authenticated:
        return redirect('my_bookings')

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        full_name = (request.POST.get('full_name') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''
        confirm_password = request.POST.get('confirm_password') or ''

        if not username or not email or not password:
            messages.error(request, 'All fields are required.')
        elif password != confirm_password:
            messages.error(request, 'Passwords do not match.')
        elif len(password) < 6:
            messages.error(request, 'Password must be at least 6 characters long.')
        elif User.objects.filter(username__iexact=username).exists():
            messages.error(request, 'That username is already taken.')
        else:
            name_parts = full_name.split(' ', 1)
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=name_parts[0] if name_parts else '',
                last_name=name_parts[1] if len(name_parts) > 1 else '',
            )
            # Explicitly non-staff customer account
            user.is_staff = False
            user.is_superuser = False
            user.save()

            # Attach any bookings made in this guest session to the new customer account
            session_ids = request.session.get('owned_booking_ids', [])
            if session_ids:
                Booking.objects.filter(booking_id__in=session_ids, customer__isnull=True).update(customer=user)

            auth_login(request, user)
            messages.success(request, f'Welcome to Bookiffy, {user.username}!')
            return redirect('my_bookings')

    return render(request, 'core/customer_signup.html')


def customer_login_view(request):
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        user = authenticate(request, username=username, password=password)

        if user is not None:
            if user.is_staff:
                messages.info(request, 'Staff accounts should sign in via the Staff / Admin Portal.')
                return redirect('admin_login')
            auth_login(request, user)
            session_ids = request.session.get('owned_booking_ids', [])
            if session_ids:
                Booking.objects.filter(booking_id__in=session_ids, customer__isnull=True).update(customer=user)
            messages.success(request, f'Signed in as {user.username}!')
            return redirect('my_bookings')

        messages.error(request, 'Invalid username or password.')

    return render(request, 'core/customer_login.html')


def logout_view(request):
    auth_logout(request)
    messages.success(request, 'You have been signed out of the customer app.')
    return redirect('home')
