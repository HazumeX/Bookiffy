from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Booking, ServiceCategory, ServiceItem, SupportTicket


class Command(BaseCommand):
    help = 'Seed Bookiffy with all original categories, services, images, demo accounts, and sample data.'

    def handle(self, *args, **options):
        # 1. Categories
        categories_data = [
            ('Spa & Wellness', 'Relaxing home and studio spa treatments.', 1),
            ('Vehicle Rentals', 'Well-maintained cars, vans, pickups, and scooters.', 2),
            ('Event & Venue Spaces', 'Halls, resorts, rooftops, and conference spaces.', 3),
            ('Equipment & Gear Rentals', 'Event audio, photography, camping, and presentation gear.', 4),
        ]
        cat_map = {}
        for name, desc, order in categories_data:
            cat, _ = ServiceCategory.objects.update_or_create(
                name=name,
                defaults={'description': desc, 'display_order': order},
            )
            cat_map[name] = cat

        # 2. All 16 Original Services with explicit service_type and realistic capacities
        services_data = [
            # Spa & Wellness
            ('Spa & Wellness', 'Hot Stone Massage', ServiceItem.SERVICE_TYPE_HOME, Decimal('550.00'), Decimal('0.00'),
             'Relaxing thermal basalt stone therapy for muscle relief.', 'core/images/hot_stone.jpg', 6, 60),
            ('Spa & Wellness', 'Swedish Full Body Massage', ServiceItem.SERVICE_TYPE_HOME, Decimal('450.00'), Decimal('0.00'),
             'Gentle full-body massage using essential oils.', 'core/images/swedish.jpg', 6, 60),
            ('Spa & Wellness', 'Deep Tissue Massage', ServiceItem.SERVICE_TYPE_HOME, Decimal('600.00'), Decimal('0.00'),
             'Targets deep muscle layers to alleviate severe tension.', 'core/images/deep_tissue.jpg', 6, 60),
            ('Spa & Wellness', 'Foot Spa & Reflexology', ServiceItem.SERVICE_TYPE_HOME, Decimal('350.00'), Decimal('0.00'),
             'Soothing foot soak and pressure-point reflex massage.', 'core/images/foot_spa.jpg', 8, 60),

            # Vehicle Rentals
            ('Vehicle Rentals', 'Toyota Vios (2023)', ServiceItem.SERVICE_TYPE_VEHICLE, Decimal('1550.00'), Decimal('150.00'),
             'Sedan 5-seater, Automatic Transmission.', 'core/images/vios_2023.jpg', 2, 60),
            ('Vehicle Rentals', 'Nissan Navara Pro-4X', ServiceItem.SERVICE_TYPE_VEHICLE, Decimal('2800.00'), Decimal('200.00'),
             '4x4 Pickup Truck, Heavy Duty.', 'core/images/navara_pro4X.jpg', 2, 60),
            ('Vehicle Rentals', 'Toyota HiAce Commuter Van', ServiceItem.SERVICE_TYPE_VEHICLE, Decimal('3500.00'), Decimal('250.00'),
             '14-seater Van, Airconditioned.', 'core/images/hiace.jpg', 2, 60),
            ('Vehicle Rentals', 'Yamaha NMAX 155', ServiceItem.SERVICE_TYPE_VEHICLE, Decimal('750.00'), Decimal('0.00'),
             'Automatic Scooter for quick city tours.', 'core/images/nmax.jpg', 3, 60),

            # Event & Venue Spaces
            ('Event & Venue Spaces', 'Function Hall A (Airconditioned)', ServiceItem.SERVICE_TYPE_VENUE, Decimal('5000.00'), Decimal('0.00'),
             'Accommodates up to 100 pax. Ideal for birthdays and seminars.', 'core/images/function_hall.jpg', 1, 240),
            ('Event & Venue Spaces', 'Garden Resort Function Area', ServiceItem.SERVICE_TYPE_VENUE, Decimal('7500.00'), Decimal('0.00'),
             'Open-air venue suitable for weddings and reunions.', 'core/images/garden_resort.jpg', 1, 360),
            ('Event & Venue Spaces', 'Private Conference Room', ServiceItem.SERVICE_TYPE_VENUE, Decimal('1200.00'), Decimal('0.00'),
             'Includes Smart TV, High-speed Wi-Fi, and Whiteboard (10 pax).', 'core/images/conference.jpg', 2, 120),
            ('Event & Venue Spaces', 'Rooftop Lounge & Party Deck', ServiceItem.SERVICE_TYPE_VENUE, Decimal('4500.00'), Decimal('0.00'),
             'Overlooking city view space equipped with ambient lighting for evening gatherings (40 pax max).', 'core/images/rooftop.jpg', 1, 240),

            # Equipment & Gear Rentals
            ('Equipment & Gear Rentals', 'Professional Sound System & Karaoke', ServiceItem.SERVICE_TYPE_EQUIPMENT, Decimal('2500.00'), Decimal('0.00'),
             'High-power speakers, wireless microphones, and songbook.', 'core/images/sound_system.jpg', 3, 60),
            ('Equipment & Gear Rentals', 'DSLR Camera & Lens Kit', ServiceItem.SERVICE_TYPE_EQUIPMENT, Decimal('1000.00'), Decimal('0.00'),
             'Includes tripod, extra battery, and 64GB SD card.', 'core/images/dslr.jpg', 4, 60),
            ('Equipment & Gear Rentals', 'Camping Tent (4-Person Capacity)', ServiceItem.SERVICE_TYPE_EQUIPMENT, Decimal('400.00'), Decimal('0.00'),
             'Waterproof outdoor tent with sleeping pads.', 'core/images/tent.jpg', 5, 60),
            ('Equipment & Gear Rentals', 'LCD Projector & Portable Screen', ServiceItem.SERVICE_TYPE_EQUIPMENT, Decimal('1500.00'), Decimal('0.00'),
             '3500-lumen projector with HDMI cables and 70x70 inches tripod projector screen.', 'core/images/projector.jpg', 4, 60),
        ]

        service_map = {}
        for cat_name, title, stype, price, dfee, desc, img, cap, dur in services_data:
            svc, _ = ServiceItem.objects.update_or_create(
                title=title,
                defaults={
                    'category': cat_map[cat_name],
                    'service_type': stype,
                    'price': price,
                    'driver_fee_per_hour': dfee,
                    'description': desc,
                    'image_url': img,
                    'max_capacity': cap,
                    'duration_minutes': dur,
                    'is_active': True,
                },
            )
            service_map[title] = svc

        # 3. Demo Accounts (Superuser, Staff, and two normal Customers)
        if not User.objects.filter(username='admin').exists():
            User.objects.create_superuser('admin', 'admin@bookiffy.local', 'Admin@1234')
        if not User.objects.filter(username='staff').exists():
            staff_user = User.objects.create_user('staff', 'staff@bookiffy.local', 'Staff@1234')
            staff_user.is_staff = True
            staff_user.save()
        alice, created = User.objects.get_or_create(
            username='alice',
            defaults={'email': 'alice@example.com', 'first_name': 'Alice', 'last_name': 'Santos'},
        )
        if created:
            alice.set_password('Customer@1234')
            alice.save()
        bob, created = User.objects.get_or_create(
            username='bob',
            defaults={'email': 'bob@example.com', 'first_name': 'Bob', 'last_name': 'Reyes'},
        )
        if created:
            bob.set_password('Customer@1234')
            bob.save()

        # 4. Realistic Sample Bookings & Reviews (only if empty)
        if Booking.objects.count() == 0:
            today = timezone.localdate()
            samples = [
                {
                    'booking_id': 'BK-100101',
                    'access_pin': 'ALC101',
                    'customer': alice,
                    'user_name': 'Alice Santos',
                    'user_email': 'alice@example.com',
                    'user_phone': '09171234501',
                    'customer_address': 'Purok 4, Poblacion, Kidapawan City',
                    'service_item': service_map['Hot Stone Massage'],
                    'booking_date': today - timedelta(days=3),
                    'booking_time': time(14, 0),
                    'booked_units': 1,
                    'total_price': Decimal('550.00'),
                    'payment_method': Booking.PAYMENT_GCASH,
                    'payment_status': Booking.PAY_STATUS_PAID,
                    'payment_reference': 'GC-9823411',
                    'status': Booking.STATUS_COMPLETED,
                    'rating': 5,
                    'feedback': 'Super relaxing massage! Therapist arrived right on time.',
                },
                {
                    'booking_id': 'BK-100102',
                    'access_pin': 'BOB202',
                    'customer': bob,
                    'user_name': 'Bob Reyes',
                    'user_email': 'bob@example.com',
                    'user_phone': '09182223344',
                    'service_item': service_map['Function Hall A (Airconditioned)'],
                    'booking_date': today - timedelta(days=1),
                    'booking_time': time(10, 0),
                    'booked_units': 1,
                    'total_price': Decimal('5000.00'),
                    'payment_method': Booking.PAYMENT_MAYA,
                    'payment_status': Booking.PAY_STATUS_PAID,
                    'payment_reference': 'MY-4411200',
                    'status': Booking.STATUS_COMPLETED,
                    'rating': 5,
                    'feedback': 'Spacious hall, cold aircon, and smooth check-in with QR ticket.',
                },
                {
                    'booking_id': 'BK-100103',
                    'access_pin': 'ALC303',
                    'customer': alice,
                    'user_name': 'Alice Santos',
                    'user_email': 'alice@example.com',
                    'user_phone': '09171234501',
                    'service_item': service_map['Toyota Vios (2023)'],
                    'booking_date': today + timedelta(days=1),
                    'booking_time': time(9, 0),
                    'return_date': today + timedelta(days=1),
                    'return_time': time(15, 0),
                    'booked_units': 6,
                    'driver_option': 'Self-Drive',
                    'total_price': Decimal('9300.00'),
                    'payment_method': Booking.PAYMENT_GCASH,
                    'payment_status': Booking.PAY_STATUS_PAID,
                    'payment_reference': 'GC-7745129',
                    'status': Booking.STATUS_CONFIRMED,
                    'asset_status': Booking.ASSET_ACTIVE,
                    'last_known_location': 'Kidapawan National Highway (GPS Active)',
                },
                {
                    'booking_id': 'BK-100104',
                    'access_pin': 'BOB404',
                    'customer': bob,
                    'user_name': 'Bob Reyes',
                    'user_email': 'bob@example.com',
                    'user_phone': '09182223344',
                    'service_item': service_map['Nissan Navara Pro-4X'],
                    'booking_date': today + timedelta(days=2),
                    'booking_time': time(8, 0),
                    'return_date': today + timedelta(days=2),
                    'return_time': time(12, 0),
                    'booked_units': 4,
                    'driver_option': 'With Driver',
                    'special_request': 'Pick up near Kidapawan City Plaza.',
                    'total_price': Decimal('12000.00'),
                    'payment_method': Booking.PAYMENT_VENUE,
                    'payment_status': Booking.PAY_STATUS_UNPAID,
                    'status': Booking.STATUS_PENDING,
                    'asset_status': Booking.ASSET_SCHEDULED,
                },
                {
                    'booking_id': 'BK-100105',
                    'access_pin': 'ALC505',
                    'customer': alice,
                    'user_name': 'Alice Santos',
                    'user_email': 'alice@example.com',
                    'user_phone': '09171234501',
                    'service_item': service_map['DSLR Camera & Lens Kit'],
                    'booking_date': today + timedelta(days=3),
                    'booking_time': time(13, 0),
                    'return_date': today + timedelta(days=3),
                    'return_time': time(17, 0),
                    'booked_units': 4,
                    'total_price': Decimal('4000.00'),
                    'payment_method': Booking.PAYMENT_GCASH,
                    'payment_status': Booking.PAY_STATUS_REFUND_PENDING,
                    'payment_reference': 'GC-6650192',
                    'status': Booking.STATUS_CANCEL_REQ,
                    'cancellation_reason': 'Change of schedule',
                },
            ]
            for data in samples:
                Booking.objects.create(**data)

        if SupportTicket.objects.count() == 0:
            SupportTicket.objects.create(
                ticket_ref='SUP-10001',
                customer=alice,
                booking=Booking.objects.filter(booking_id='BK-100103').first(),
                booking_id_input='BK-100103',
                sender_name='Alice Santos',
                sender_contact='09171234501',
                topic='Reschedule / Date & Time',
                message='Hi team, can I pick up the Toyota Vios 30 minutes earlier at 8:30 AM?',
                status=SupportTicket.STATUS_OPEN,
            )

        self.stdout.write(self.style.SUCCESS(
            f'Seeded {ServiceCategory.objects.count()} categories, '
            f'{ServiceItem.objects.count()} services, '
            f'{Booking.objects.count()} bookings, and '
            f'{SupportTicket.objects.count()} support tickets.'
        ))
