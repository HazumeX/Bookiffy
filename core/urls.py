from django.urls import path
from . import admin_views, views

urlpatterns = [
    # Public & Customer Routes
    path('', views.landing_page, name='landing'),
    path('home/', views.home_view, name='home'),
    path('services/', views.home_view, name='services'),
    path('about/', views.about_view, name='about'),
    path('support/', views.customer_support_view, name='customer_support'),
    path('service/<int:item_id>/', views.service_detail_view, name='service_detail'),
    path('checkout/', views.checkout_view, name='checkout'),
    path('booking/confirm/', views.booking_confirm_view, name='booking_confirm'),
    path('ticket/<str:booking_id>/', views.ticket_view, name='ticket'),
    path('my-bookings/', views.my_bookings_view, name='my_bookings'),
    path('lookup/', views.lookup_booking_view, name='lookup_booking'),
    path('booking/<str:booking_id>/cancel/', views.request_cancellation_view, name='request_cancellation'),
    path('booking/<str:booking_id>/rate/', views.rate_booking, name='rate_booking'),

    # Customer Auth (Non-Staff Only!)
    path('signup/', views.customer_signup_view, name='customer_signup'),
    path('login/', views.customer_login_view, name='customer_login'),
    path('logout/', views.logout_view, name='logout'),

    # Admin Portal Auth & Navigation
    path('admin-login/', admin_views.admin_login_view, name='admin_login'),
    path('admin-logout/', admin_views.admin_logout_view, name='admin_logout'),
    path('admin-dashboard/', admin_views.admin_dashboard_view, name='admin_dashboard'),
    path('admin-portal/', admin_views.admin_dashboard_view, name='admin_portal'),
    path('admin-portal/export/', admin_views.export_bookings_csv, name='export_bookings_csv'),

    # Admin Bookings Management
    path('admin-portal/bookings/', admin_views.admin_bookings_view, name='admin_bookings'),
    path('admin-portal/bookings/create/', admin_views.admin_create_booking, name='admin_create_booking'),
    path('booking/<str:booking_id>/approve/', admin_views.approve_booking, name='approve_booking'),
    path('booking/<str:booking_id>/decline/', admin_views.decline_booking, name='decline_booking'),
    path('booking/<str:booking_id>/approve-cancel/', admin_views.approve_cancellation, name='approve_cancellation'),
    path('booking/<str:booking_id>/complete/', admin_views.complete_booking, name='complete_booking'),
    path('booking/<str:booking_id>/extend/', admin_views.extend_booking, name='extend_booking'),
    path('booking/<str:booking_id>/payment/', admin_views.toggle_payment_status, name='toggle_payment_status'),
    path('booking/<str:booking_id>/reschedule/', admin_views.edit_booking_schedule, name='edit_booking_schedule'),
    path('booking/<str:booking_id>/edit-price/', admin_views.edit_booking_price, name='edit_booking_price'),
    path('booking/<str:booking_id>/delete/', admin_views.delete_booking_view, name='delete_booking'),

    # Admin Services & Categories CRUD
    path('admin-portal/services/', admin_views.admin_services_view, name='admin_services'),
    path('admin-portal/services/save/', admin_views.admin_save_service, name='admin_save_service'),
    path('admin-portal/services/<int:service_id>/toggle/', admin_views.admin_toggle_service, name='admin_toggle_service'),
    path('admin-portal/services/<int:service_id>/delete/', admin_views.admin_delete_service, name='admin_delete_service'),
    path('admin-portal/categories/save/', admin_views.admin_save_category, name='admin_save_category'),

    # Admin Support, Reviews, Tracker, and Staff
    path('admin-portal/support/', admin_views.admin_support_view, name='admin_support'),
    path('admin-portal/support/<str:ticket_ref>/update/', admin_views.admin_update_ticket, name='admin_update_ticket'),
    path('admin-portal/reviews/', admin_views.admin_reviews_view, name='admin_reviews'),
    path('admin-portal/reviews/<str:booking_id>/toggle/', admin_views.admin_toggle_review, name='admin_toggle_review'),
    path('rental-tracker/', admin_views.rental_tracker_view, name='rental_tracker'),
    path('admin-portal/tracker/<str:booking_id>/action/', admin_views.rental_tracker_action, name='rental_tracker_action'),
    path('admin-portal/staff/', admin_views.admin_staff_view, name='admin_staff'),
]
