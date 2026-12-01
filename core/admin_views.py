import csv
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, logout as auth_logout
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Avg, Count, ProtectedError, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.http import require_POST

from .auth_helpers import clear_admin_session_cookie, get_admin_user, set_admin_session_cookie
from .models import Booking, ServiceCategory, ServiceItem, SupportTicket
from .services import (
    ACTIVE_CAPACITY_STATUSES,
    auto_complete_past_bookings,
    calculate_booking_pricing,
    send_booking_notification,
)


def staff_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        admin_user = get_admin_user(request)
        if not admin_user:
            messages.error(request, 'Please sign in with an authorized staff or admin account.')
            return redirect('admin_login')
        request.admin_user = admin_user
        return view_func(request, *args, **kwargs)
    return _wrapped


def superuser_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        admin_user = get_admin_user(request)
        if not admin_user:
            return redirect('admin_login')
        if not admin_user.is_superuser:
            messages.error(request, 'Only Superusers have permission to perform this action.')
            return redirect('admin_dashboard')
        request.admin_user = admin_user
        return view_func(request, *args, **kwargs)
    return _wrapped


def _admin_nav_counts(request=None):
    admin_user = getattr(request, 'admin_user', None) if request else None
    return {
        'admin_user': admin_user,
        'is_superuser': bool(admin_user and admin_user.is_superuser),
        'pending_count': Booking.objects.filter(status=Booking.STATUS_PENDING).count(),
        'cancel_req_count': Booking.objects.filter(status=Booking.STATUS_CANCEL_REQ).count(),
        'open_tickets_count': SupportTicket.objects.filter(
            status__in=[SupportTicket.STATUS_OPEN, SupportTicket.STATUS_IN_PROGRESS]
        ).count(),
    }


def _filter_bookings_by_period(qs, filter_type, today):
    if filter_type == 'today':
        return qs.filter(booking_date=today), today.strftime('%b %d, %Y')
    if filter_type == 'week':
        start_of_week = today - timedelta(days=today.weekday())
        return qs.filter(booking_date__gte=start_of_week, booking_date__lte=start_of_week + timedelta(days=6)), f'Week of {start_of_week.strftime("%b %d")}'
    if filter_type == 'month':
        return qs.filter(booking_date__year=today.year, booking_date__month=today.month), today.strftime('%B %Y')
    if filter_type == 'year':
        return qs.filter(booking_date__year=today.year), str(today.year)
    return qs, 'All Time'


def admin_login_view(request):
    current_admin = get_admin_user(request)

    if request.method == 'POST':
        u = (request.POST.get('username') or '').strip()
        p = request.POST.get('password') or ''
        user = authenticate(request, username=u, password=p)
        if user is not None and user.is_staff:
            # Independent admin cookie: NEVER overwrites or logs out a customer logged in on another tab!
            response = redirect('admin_dashboard')
            return set_admin_session_cookie(response, user)
        messages.error(request, 'Invalid staff/admin credentials or unauthorized account.')

    return render(request, 'core/admin_login.html', {'current_admin': current_admin})


def admin_logout_view(request):
    """Logs out ONLY the Admin Portal session, keeping any customer session in other tabs intact."""
    if request.user.is_authenticated and request.user.is_staff:
        auth_logout(request)
    response = redirect('admin_login')
    clear_admin_session_cookie(response)
    messages.success(request, 'Signed out of Admin Portal.')
    return response


# ==========================================
# 1. OVERVIEW & ANALYTICS DASHBOARD
# ==========================================

@staff_required
def admin_dashboard_view(request):
    auto_complete_past_bookings()

    filter_type = request.GET.get('filter', 'month')
    today = timezone.localdate()

    bookings, period_label = _filter_bookings_by_period(
        Booking.objects.select_related('service_item', 'service_item__category'),
        filter_type,
        today,
    )

    paid_revenue = bookings.filter(
        status__in=[Booking.STATUS_CONFIRMED, Booking.STATUS_COMPLETED],
        payment_status=Booking.PAY_STATUS_PAID,
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0.00')

    unpaid_expected = bookings.filter(
        status__in=[Booking.STATUS_PENDING, Booking.STATUS_CONFIRMED],
        payment_status=Booking.PAY_STATUS_UNPAID,
    ).aggregate(total=Sum('total_price'))['total'] or Decimal('0.00')

    rating_avg = bookings.filter(rating__isnull=False).aggregate(avg=Avg('rating'))['avg']
    avg_rating = round(rating_avg, 1) if rating_avg else 0.0

    total_bookings = bookings.count()
    action_needed_bookings = Booking.objects.filter(
        status__in=[Booking.STATUS_PENDING, Booking.STATUS_CANCEL_REQ]
    ).select_related('service_item').order_by('booking_date', 'booking_time')[:8]

    # Today's service availability
    service_availability = []
    for svc in ServiceItem.objects.filter(is_active=True).select_related('category'):
        booked_today = Booking.objects.filter(
            service_item=svc,
            booking_date=today,
            status__in=ACTIVE_CAPACITY_STATUSES,
        ).count()
        remaining = max(0, svc.max_capacity - booked_today)
        pct = min(100, int((booked_today / svc.max_capacity) * 100)) if svc.max_capacity else 0
        service_availability.append({
            'id': svc.id,
            'title': svc.title,
            'category': svc.category.name,
            'booked': booked_today,
            'remaining': remaining,
            'max': svc.max_capacity,
            'percentage': pct,
        })

    daily_revenue = (
        bookings.filter(
            status__in=[Booking.STATUS_CONFIRMED, Booking.STATUS_COMPLETED],
            payment_status=Booking.PAY_STATUS_PAID,
        )
        .values('booking_date')
        .annotate(total=Sum('total_price'))
        .order_by('booking_date')
    )
    chart_labels = [row['booking_date'].strftime('%b %d') for row in daily_revenue if row['booking_date']]
    chart_data = [float(row['total'] or 0) for row in daily_revenue if row['booking_date']]

    category_breakdown = list(
        bookings.filter(status__in=[Booking.STATUS_CONFIRMED, Booking.STATUS_COMPLETED])
        .values('service_item__category__name')
        .annotate(count=Count('id'), total=Sum('total_price'))
        .order_by('-total')
    )

    context = {
        'active_tab': 'overview',
        'current_filter': filter_type,
        'period_label': period_label,
        'paid_revenue': paid_revenue,
        'unpaid_expected': unpaid_expected,
        'total_bookings': total_bookings,
        'avg_rating': avg_rating,
        'action_needed_bookings': action_needed_bookings,
        'service_availability': service_availability,
        'chart_labels': chart_labels,
        'chart_data': chart_data,
        'category_breakdown': category_breakdown,
        'today': today,
        **_admin_nav_counts(request),
    }
    return render(request, 'core/admin_portal/dashboard.html', context)


@staff_required
def export_bookings_csv(request):
    filter_type = request.GET.get('filter', 'all')
    status_filter = request.GET.get('status', '').strip()
    today = timezone.localdate()

    qs, _ = _filter_bookings_by_period(
        Booking.objects.select_related('service_item', 'service_item__category'),
        filter_type,
        today,
    )
    if status_filter:
        qs = qs.filter(status=status_filter)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="bookiffy_bookings_{filter_type}_{today.isoformat()}.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Booking ID', 'Customer Name', 'Email', 'Phone', 'Address',
        'Category', 'Service', 'Booking Date', 'Booking Time',
        'Return Date', 'Return Time', 'Units', 'Driver Option',
        'Extended', 'Total Price (PHP)', 'Payment Method', 'Payment Status',
        'Payment Reference', 'Status', 'Rating', 'Created At',
    ])
    for b in qs.order_by('-created_at'):
        writer.writerow([
            b.booking_id, b.user_name, b.user_email, b.user_phone, b.customer_address,
            b.service_item.category.name, b.service_item.title,
            b.booking_date, b.booking_time, b.return_date or '', b.return_time or '',
            b.booked_units, b.driver_option, 'Yes' if b.is_extended else 'No',
            b.total_price, b.payment_method, b.payment_status, b.payment_reference,
            b.status, b.rating or '', timezone.localtime(b.created_at).strftime('%Y-%m-%d %H:%M'),
        ])
    return response


# ==========================================
# 2. FULL BOOKINGS MANAGEMENT
# ==========================================

@staff_required
def admin_bookings_view(request):
    auto_complete_past_bookings()

    status_filter = request.GET.get('status', '').strip()
    cat_filter = request.GET.get('category', '').strip()
    q = request.GET.get('q', '').strip()

    qs = Booking.objects.select_related('service_item', 'service_item__category', 'customer').order_by('-created_at')
    if status_filter:
        qs = qs.filter(status=status_filter)
    if cat_filter.isdigit():
        qs = qs.filter(service_item__category_id=int(cat_filter))
    if q:
        qs = qs.filter(
            Q(booking_id__icontains=q)
            | Q(user_name__icontains=q)
            | Q(user_email__icontains=q)
            | Q(user_phone__icontains=q)
            | Q(service_item__title__icontains=q)
        )

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get('page', 1))

    context = {
        'active_tab': 'bookings',
        'page_obj': page_obj,
        'status_filter': status_filter,
        'cat_filter': cat_filter,
        'q': q,
        'status_choices': [c[0] for c in Booking.STATUS_CHOICES],
        'categories': ServiceCategory.objects.all(),
        'services': ServiceItem.objects.filter(is_active=True).select_related('category'),
        'today_iso': timezone.localdate().isoformat(),
        **_admin_nav_counts(request),
    }
    return render(request, 'core/admin_portal/bookings.html', context)


@staff_required
@require_POST
def admin_create_booking(request):
    service_id = request.POST.get('service_id')
    item = get_object_or_404(ServiceItem, pk=service_id)
    user_name = (request.POST.get('user_name') or '').strip()
    user_email = (request.POST.get('user_email') or 'walkin@bookiffy.local').strip()
    user_phone = (request.POST.get('user_phone') or '').strip()
    customer_address = (request.POST.get('customer_address') or '').strip()
    b_date = parse_date((request.POST.get('booking_date') or '').strip())
    b_time = parse_time((request.POST.get('booking_time') or '').strip())
    r_date = parse_date((request.POST.get('return_date') or '').strip()) if request.POST.get('return_date') else None
    r_time = parse_time((request.POST.get('return_time') or '').strip()) if request.POST.get('return_time') else None
    payment_method = (request.POST.get('payment_method') or Booking.PAYMENT_VENUE).strip()
    payment_status = (request.POST.get('payment_status') or Booking.PAY_STATUS_PAID).strip()

    if not user_name or not b_date or not b_time:
        messages.error(request, 'Walk-in booking requires customer name, date, and time.')
        return redirect('admin_bookings')

    try:
        units, _, total = calculate_booking_pricing(item, b_date, b_time, r_date, r_time)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('admin_bookings')

    booking = Booking.objects.create(
        user_name=user_name,
        user_email=user_email,
        user_phone=user_phone,
        customer_address=customer_address,
        service_item=item,
        booking_date=b_date,
        booking_time=b_time,
        return_date=r_date,
        return_time=r_time,
        booked_units=units,
        total_price=total,
        payment_method=payment_method,
        payment_status=payment_status,
        status=Booking.STATUS_CONFIRMED,
        admin_notes=f'Walk-in booking created by {request.admin_user.username}',
    )
    messages.success(request, f'Walk-in booking {booking.booking_id} (PIN: {booking.access_pin}) created.')
    return redirect('admin_bookings')


def _redirect_back(request, fallback='admin_bookings'):
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect(fallback)


@staff_required
@require_POST
def approve_booking(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    booking.status = Booking.STATUS_CONFIRMED
    if booking.payment_status == Booking.PAY_STATUS_REFUND_PENDING:
        booking.payment_status = Booking.PAY_STATUS_PAID
    booking.save(update_fields=['status', 'payment_status', 'updated_at'])
    send_booking_notification(
        booking,
        f'Booking {booking.booking_id} Confirmed',
        f'Hi {booking.user_name}, your booking {booking.booking_id} for {booking.service_item.title} is confirmed.',
    )
    messages.success(request, f'Booking {booking.booking_id} marked as Confirmed.')
    return _redirect_back(request)


@staff_required
@require_POST
def decline_booking(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    reason = (request.POST.get('decline_reason') or '').strip()
    if not reason:
        messages.error(request, 'Please enter a reason to decline this booking.')
        return _redirect_back(request)

    booking.status = Booking.STATUS_DECLINED
    booking.decline_reason = reason
    if booking.payment_status in (Booking.PAY_STATUS_PAID, Booking.PAY_STATUS_REFUND_PENDING):
        booking.payment_status = Booking.PAY_STATUS_REFUNDED
    booking.save(update_fields=['status', 'decline_reason', 'payment_status', 'updated_at'])
    send_booking_notification(
        booking,
        f'Booking {booking.booking_id} Declined',
        f'Hi {booking.user_name}, your booking {booking.booking_id} was declined. Reason: {reason}',
    )
    messages.success(request, f'Booking {booking.booking_id} declined.')
    return _redirect_back(request)


@staff_required
@require_POST
def approve_cancellation(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    booking.status = Booking.STATUS_CANCELLED
    if booking.payment_status in (Booking.PAY_STATUS_PAID, Booking.PAY_STATUS_REFUND_PENDING):
        booking.payment_status = Booking.PAY_STATUS_REFUNDED
    booking.save(update_fields=['status', 'payment_status', 'updated_at'])
    send_booking_notification(
        booking,
        f'Cancellation Approved ({booking.booking_id})',
        f'Hi {booking.user_name}, your cancellation for {booking.booking_id} has been approved ({booking.payment_status}).',
    )
    messages.success(request, f'Booking {booking.booking_id} cancelled ({booking.payment_status}).')
    return _redirect_back(request)


@staff_required
@require_POST
def complete_booking(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    booking.status = Booking.STATUS_COMPLETED
    booking.payment_status = Booking.PAY_STATUS_PAID
    if booking.service_item.is_rental:
        booking.asset_status = Booking.ASSET_RETURNED
    booking.save(update_fields=['status', 'payment_status', 'asset_status', 'updated_at'])
    messages.success(request, f'Booking {booking.booking_id} marked Completed & Paid.')
    return _redirect_back(request)


@staff_required
@require_POST
def extend_booking(request, booking_id):
    booking = get_object_or_404(Booking.objects.select_related('service_item'), booking_id=booking_id)
    if booking.status not in (Booking.STATUS_CONFIRMED, Booking.STATUS_PENDING):
        messages.error(request, 'Only Pending or Confirmed bookings can be extended.')
        return _redirect_back(request)

    extra_cost = booking.service_item.price
    if booking.service_item.is_vehicle_rental and booking.driver_option == 'With Driver':
        extra_cost += booking.service_item.driver_fee_per_hour

    booking.is_extended = True
    booking.extension_hours += 1
    booking.total_price = (booking.total_price + extra_cost).quantize(Decimal('0.01'))
    booking.save(update_fields=['is_extended', 'extension_hours', 'total_price', 'updated_at'])
    messages.success(
        request,
        f'Booking {booking.booking_id} extended by +1 hr (Total: ₱{booking.total_price}).',
    )
    return _redirect_back(request)


@staff_required
@require_POST
def toggle_payment_status(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    new_status = (request.POST.get('payment_status') or '').strip()
    valid = {c[0] for c in Booking.PAYMENT_STATUS_CHOICES}
    if new_status in valid:
        booking.payment_status = new_status
        booking.save(update_fields=['payment_status', 'updated_at'])
        messages.success(request, f'Payment status for {booking.booking_id} set to {new_status}.')
    return _redirect_back(request)


@staff_required
@require_POST
def edit_booking_schedule(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    parsed_date = parse_date((request.POST.get('booking_date') or '').strip())
    parsed_time = parse_time((request.POST.get('booking_time') or '').strip())
    if not parsed_date:
        messages.error(request, f'Invalid date for booking {booking_id}.')
        return _redirect_back(request)

    booking.booking_date = parsed_date
    if parsed_time:
        booking.booking_time = parsed_time
    booking.save(update_fields=['booking_date', 'booking_time', 'updated_at'])
    messages.success(request, f'Schedule for {booking_id} updated to {booking.booking_date} at {booking.booking_time}.')
    return _redirect_back(request)


@staff_required
@require_POST
def edit_booking_price(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    raw_price = (request.POST.get('total_price') or '').strip()
    try:
        new_price = Decimal(raw_price)
        if new_price < 0:
            raise ValueError
        booking.total_price = new_price.quantize(Decimal('0.01'))
        booking.save(update_fields=['total_price', 'updated_at'])
        messages.success(request, f'Total price for {booking_id} updated to ₱{booking.total_price}.')
    except (InvalidOperation, ValueError):
        messages.error(request, f'Invalid price value for {booking_id}.')
    return _redirect_back(request)


@superuser_required
@require_POST
def delete_booking_view(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    booking.delete()
    messages.success(request, f'Booking {booking_id} permanently deleted.')
    return _redirect_back(request)


# ==========================================
# 3. SERVICES & CATEGORIES CRUD
# ==========================================

@staff_required
def admin_services_view(request):
    services = ServiceItem.objects.select_related('category').all()
    categories = ServiceCategory.objects.annotate(service_count=Count('services'))
    available_images = [
        'core/images/hot_stone.jpg',
        'core/images/swedish.jpg',
        'core/images/deep_tissue.jpg',
        'core/images/foot_spa.jpg',
        'core/images/vios_2023.jpg',
        'core/images/navara_pro4X.jpg',
        'core/images/hiace.jpg',
        'core/images/nmax.jpg',
        'core/images/function_hall.jpg',
        'core/images/garden_resort.jpg',
        'core/images/conference.jpg',
        'core/images/rooftop.jpg',
        'core/images/sound_system.jpg',
        'core/images/dslr.jpg',
        'core/images/tent.jpg',
        'core/images/projector.jpg',
    ]
    return render(request, 'core/admin_portal/services.html', {
        'active_tab': 'services',
        'services': services,
        'categories': categories,
        'service_type_choices': ServiceItem.SERVICE_TYPE_CHOICES,
        'available_images': available_images,
        **_admin_nav_counts(request),
    })


@staff_required
@require_POST
def admin_save_service(request):
    svc_id = request.POST.get('service_id')
    title = (request.POST.get('title') or '').strip()
    category_id = request.POST.get('category_id')
    service_type = request.POST.get('service_type') or ServiceItem.SERVICE_TYPE_HOME
    description = (request.POST.get('description') or '').strip()
    image_url = (request.POST.get('image_url') or 'core/images/hot_stone.jpg').strip()

    try:
        price = Decimal(request.POST.get('price') or '0')
        driver_fee = Decimal(request.POST.get('driver_fee_per_hour') or '0')
        max_capacity = max(1, int(request.POST.get('max_capacity') or 1))
        duration_minutes = max(15, int(request.POST.get('duration_minutes') or 60))
        if price < 0 or driver_fee < 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        messages.error(request, 'Invalid numeric values for price, capacity, or duration.')
        return redirect('admin_services')

    if not title or not category_id:
        messages.error(request, 'Service title and category are required.')
        return redirect('admin_services')

    category = get_object_or_404(ServiceCategory, pk=category_id)
    if svc_id:
        svc = get_object_or_404(ServiceItem, pk=svc_id)
        svc.title = title
        svc.category = category
        svc.service_type = service_type
        svc.price = price.quantize(Decimal('0.01'))
        svc.driver_fee_per_hour = driver_fee.quantize(Decimal('0.01'))
        svc.description = description
        svc.image_url = image_url
        svc.max_capacity = max_capacity
        svc.duration_minutes = duration_minutes
        svc.save()
        messages.success(request, f'Updated service "{svc.title}".')
    else:
        svc = ServiceItem.objects.create(
            title=title,
            category=category,
            service_type=service_type,
            price=price.quantize(Decimal('0.01')),
            driver_fee_per_hour=driver_fee.quantize(Decimal('0.01')),
            description=description,
            image_url=image_url,
            max_capacity=max_capacity,
            duration_minutes=duration_minutes,
        )
        messages.success(request, f'Created new service "{svc.title}".')
    return redirect('admin_services')


@staff_required
@require_POST
def admin_toggle_service(request, service_id):
    svc = get_object_or_404(ServiceItem, pk=service_id)
    svc.is_active = not svc.is_active
    svc.save(update_fields=['is_active'])
    state = 'activated' if svc.is_active else 'paused'
    messages.success(request, f'Service "{svc.title}" has been {state}.')
    return redirect('admin_services')


@superuser_required
@require_POST
def admin_delete_service(request, service_id):
    svc = get_object_or_404(ServiceItem, pk=service_id)
    try:
        title = svc.title
        svc.delete()
        messages.success(request, f'Deleted service "{title}".')
    except ProtectedError:
        messages.error(
            request,
            f'Cannot delete "{svc.title}" because historical bookings reference it. Pause it instead.',
        )
    return redirect('admin_services')


@staff_required
@require_POST
def admin_save_category(request):
    name = (request.POST.get('name') or '').strip()
    description = (request.POST.get('description') or '').strip()
    if not name:
        messages.error(request, 'Category name is required.')
        return redirect('admin_services')
    ServiceCategory.objects.update_or_create(name=name, defaults={'description': description})
    messages.success(request, f'Category "{name}" saved.')
    return redirect('admin_services')


# ==========================================
# 4. SUPPORT TICKETS INBOX
# ==========================================

@staff_required
def admin_support_view(request):
    status_filter = request.GET.get('status', '').strip()
    tickets = SupportTicket.objects.select_related('booking', 'customer').all()
    if status_filter:
        tickets = tickets.filter(status=status_filter)

    return render(request, 'core/admin_portal/support.html', {
        'active_tab': 'support',
        'tickets': tickets,
        'status_filter': status_filter,
        'status_choices': [c[0] for c in SupportTicket.STATUS_CHOICES],
        **_admin_nav_counts(request),
    })


@staff_required
@require_POST
def admin_update_ticket(request, ticket_ref):
    ticket = get_object_or_404(SupportTicket, ticket_ref=ticket_ref)
    new_status = (request.POST.get('status') or ticket.status).strip()
    staff_response = (request.POST.get('staff_response') or '').strip()

    if new_status in {c[0] for c in SupportTicket.STATUS_CHOICES}:
        ticket.status = new_status
    ticket.staff_response = staff_response
    ticket.save(update_fields=['status', 'staff_response', 'updated_at'])
    messages.success(request, f'Support ticket {ticket.ticket_ref} updated ({ticket.status}).')
    return redirect('admin_support')


# ==========================================
# 5. REVIEWS MODERATION
# ==========================================

@staff_required
def admin_reviews_view(request):
    reviews = Booking.objects.filter(rating__isnull=False).select_related('service_item').order_by('-updated_at')
    return render(request, 'core/admin_portal/reviews.html', {
        'active_tab': 'reviews',
        'reviews': reviews,
        **_admin_nav_counts(request),
    })


@staff_required
@require_POST
def admin_toggle_review(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    booking.is_review_visible = not booking.is_review_visible
    booking.save(update_fields=['is_review_visible', 'updated_at'])
    state = 'visible' if booking.is_review_visible else 'hidden'
    messages.success(request, f'Review for {booking.booking_id} is now {state} on the public page.')
    return redirect('admin_reviews')


# ==========================================
# 6. RENTAL & ASSET TRACKER (FIXED QUERY)
# ==========================================

@staff_required
def rental_tracker_view(request):
    auto_complete_past_bookings()
    rentals = Booking.objects.filter(
        service_item__service_type__in=[
            ServiceItem.SERVICE_TYPE_VEHICLE,
            ServiceItem.SERVICE_TYPE_EQUIPMENT,
        ],
        status__in=[Booking.STATUS_PENDING, Booking.STATUS_CONFIRMED, Booking.STATUS_COMPLETED],
    ).select_related('service_item', 'service_item__category').order_by('-booking_date', '-booking_time')

    return render(request, 'core/admin_portal/rental_tracker.html', {
        'active_tab': 'tracker',
        'rentals': rentals,
        'asset_status_choices': [c[0] for c in Booking.ASSET_STATUS_CHOICES],
        **_admin_nav_counts(request),
    })


@staff_required
@require_POST
def rental_tracker_action(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    action = (request.POST.get('action') or '').strip()
    location = (request.POST.get('location') or '').strip()

    action_map = {
        'activate': Booking.ASSET_ACTIVE,
        'lock': Booking.ASSET_LOCKED,
        'alarm': Booking.ASSET_ALERT,
        'return': Booking.ASSET_RETURNED,
    }
    if action in action_map:
        booking.asset_status = action_map[action]
        if action == 'return' and booking.status == Booking.STATUS_CONFIRMED:
            booking.status = Booking.STATUS_COMPLETED
    if location:
        booking.last_known_location = location

    booking.save(update_fields=['asset_status', 'last_known_location', 'status', 'updated_at'])
    messages.success(request, f'Asset status for {booking.booking_id} updated to "{booking.asset_status}".')
    return redirect('rental_tracker')


# ==========================================
# 7. STAFF & CUSTOMER MANAGEMENT (SUPERUSER)
# ==========================================

@superuser_required
def admin_staff_view(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create_staff':
            username = (request.POST.get('username') or '').strip()
            email = (request.POST.get('email') or '').strip()
            password = request.POST.get('password') or ''
            make_super = request.POST.get('is_superuser') == 'on'

            if not username or len(password) < 6:
                messages.error(request, 'Username and a password of at least 6 characters are required.')
            elif User.objects.filter(username__iexact=username).exists():
                messages.error(request, 'Username already exists.')
            else:
                u = User.objects.create_user(username=username, email=email, password=password)
                u.is_staff = True
                u.is_superuser = make_super
                u.save()
                messages.success(request, f'Staff account "{username}" created.')
        elif action == 'toggle_active':
            target = get_object_or_404(User, pk=request.POST.get('user_id'))
            if target == request.admin_user:
                messages.error(request, 'You cannot deactivate your own account.')
            else:
                target.is_active = not target.is_active
                target.save(update_fields=['is_active'])
                messages.success(request, f'Account "{target.username}" updated.')
        return redirect('admin_staff')

    staff_users = User.objects.filter(is_staff=True).order_by('-is_superuser', 'username')
    customer_users = User.objects.filter(is_staff=False).annotate(booking_count=Count('bookings')).order_by('-date_joined')
    return render(request, 'core/admin_portal/staff.html', {
        'active_tab': 'staff',
        'staff_users': staff_users,
        'customer_users': customer_users,
        **_admin_nav_counts(request),
    })
