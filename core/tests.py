from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Booking, ServiceCategory, ServiceItem, SupportTicket


class BookiffySecurityAndFeatureTests(TestCase):
    def setUp(self):
        self.cat_spa = ServiceCategory.objects.create(name='Spa & Wellness')
        self.cat_veh = ServiceCategory.objects.create(name='Vehicle Rentals')
        self.cat_eq = ServiceCategory.objects.create(name='Equipment & Gear Rentals')

        self.spa = ServiceItem.objects.create(
            category=self.cat_spa,
            title='Foot Spa & Reflexology',
            service_type=ServiceItem.SERVICE_TYPE_HOME,
            price=Decimal('350.00'),
            max_capacity=2,
            duration_minutes=60,
        )
        self.car = ServiceItem.objects.create(
            category=self.cat_veh,
            title='Toyota Vios (2023)',
            service_type=ServiceItem.SERVICE_TYPE_VEHICLE,
            price=Decimal('1550.00'),
            driver_fee_per_hour=Decimal('150.00'),
            max_capacity=1,
            duration_minutes=60,
        )
        self.tent = ServiceItem.objects.create(
            category=self.cat_eq,
            title='Camping Tent',
            service_type=ServiceItem.SERVICE_TYPE_EQUIPMENT,
            price=Decimal('400.00'),
            max_capacity=2,
            duration_minutes=60,
        )

        self.alice = User.objects.create_user('alice', 'alice@test.com', 'pass1234')
        self.bob = User.objects.create_user('bob', 'bob@test.com', 'pass1234')
        self.staff = User.objects.create_user('staff1', 'staff@test.com', 'pass1234', is_staff=True)
        self.admin = User.objects.create_superuser('super1', 'super@test.com', 'pass1234')

        self.tomorrow = timezone.localdate() + timedelta(days=1)
        self.alice_booking = Booking.objects.create(
            customer=self.alice,
            user_name='Alice Santos',
            user_email='alice@test.com',
            user_phone='09171112222',
            customer_address='Secret Street 123, Kidapawan',
            service_item=self.spa,
            booking_date=self.tomorrow,
            booking_time=time(10, 0),
            total_price=Decimal('350.00'),
            payment_method=Booking.PAYMENT_GCASH,
            payment_status=Booking.PAY_STATUS_PAID,
            status=Booking.STATUS_CONFIRMED,
        )

    def test_other_user_cannot_view_cancel_or_rate_another_users_booking(self):
        self.client.force_login(self.bob)

        # 1. Bob's /my-bookings/ does NOT expose Alice's booking
        res = self.client.get(reverse('my_bookings'))
        self.assertEqual(res.status_code, 200)
        self.assertNotContains(res, self.alice_booking.booking_id)
        self.assertNotContains(res, 'Secret Street 123')

        # 2. Bob cannot open Alice's ticket
        res_ticket = self.client.get(reverse('ticket', args=[self.alice_booking.booking_id]))
        self.assertRedirects(res_ticket, reverse('lookup_booking'))

        # 3. Bob cannot cancel Alice's booking even via direct POST
        self.client.post(
            reverse('request_cancellation', args=[self.alice_booking.booking_id]),
            {'cancel_reason': 'Change of schedule'},
        )
        self.alice_booking.refresh_from_db()
        self.assertEqual(self.alice_booking.status, Booking.STATUS_CONFIRMED)

        # 4. Bob cannot rate Alice's completed booking
        self.alice_booking.status = Booking.STATUS_COMPLETED
        self.alice_booking.save()
        self.client.post(
            reverse('rate_booking', args=[self.alice_booking.booking_id]),
            {'rating': '1', 'feedback': 'Sabotage'},
        )
        self.alice_booking.refresh_from_db()
        self.assertIsNone(self.alice_booking.rating)

    def test_owner_can_cancel_and_admin_approves_as_cancelled_refunded(self):
        self.client.force_login(self.alice)
        self.client.post(
            reverse('request_cancellation', args=[self.alice_booking.booking_id]),
            {'cancel_reason': 'Emergency / Personal reason'},
        )
        self.alice_booking.refresh_from_db()
        self.assertEqual(self.alice_booking.status, Booking.STATUS_CANCEL_REQ)
        self.assertEqual(self.alice_booking.payment_status, Booking.PAY_STATUS_REFUND_PENDING)

        # Admin approves cancellation -> Cancelled + Refunded (not Declined!)
        self.client.force_login(self.staff)
        self.client.post(reverse('approve_cancellation', args=[self.alice_booking.booking_id]))
        self.alice_booking.refresh_from_db()
        self.assertEqual(self.alice_booking.status, Booking.STATUS_CANCELLED)
        self.assertEqual(self.alice_booking.payment_status, Booking.PAY_STATUS_REFUNDED)

    def test_guest_lookup_requires_booking_id_and_secret_pin_or_email(self):
        # Wrong PIN denied
        self.client.post(reverse('lookup_booking'), {
            'search_id': self.alice_booking.booking_id,
            'verify_secret': 'WRONGPIN',
        })
        res = self.client.get(reverse('ticket', args=[self.alice_booking.booking_id]))
        self.assertRedirects(res, reverse('lookup_booking'))

        # Correct Access PIN grants session access
        res_ok = self.client.post(reverse('lookup_booking'), {
            'search_id': self.alice_booking.booking_id,
            'verify_secret': self.alice_booking.access_pin,
        })
        self.assertRedirects(res_ok, reverse('ticket', args=[self.alice_booking.booking_id]))

    def test_public_signup_creates_non_staff_customer_and_blocks_admin(self):
        self.client.post(reverse('customer_signup'), {
            'full_name': 'New User',
            'username': 'newcust',
            'email': 'new@test.com',
            'password': 'password123',
            'confirm_password': 'password123',
        })
        new_user = User.objects.get(username='newcust')
        self.assertFalse(new_user.is_staff)
        self.assertFalse(new_user.is_superuser)

        res = self.client.get(reverse('admin_dashboard'))
        self.assertRedirects(res, reverse('admin_login'))

    def test_service_classification_and_rental_overlap_prevention(self):
        # Equipment rental is NOT a vehicle rental (no Self-Drive prompt)
        self.assertTrue(self.tent.is_equipment_rental)
        self.assertFalse(self.tent.is_vehicle_rental)
        self.assertTrue(self.spa.is_home_service)

        # Book the single Toyota Vios from 09:00 to 15:00
        Booking.objects.create(
            user_name='First Renter',
            user_email='first@test.com',
            user_phone='09170000001',
            service_item=self.car,
            booking_date=self.tomorrow,
            booking_time=time(9, 0),
            return_date=self.tomorrow,
            return_time=time(15, 0),
            booked_units=6,
            total_price=Decimal('9300.00'),
            status=Booking.STATUS_CONFIRMED,
        )

        # Attempting an overlapping rental (11:00 to 13:00) is blocked!
        res = self.client.post(reverse('service_detail', args=[self.car.id]), {
            'full_name': 'Second Renter',
            'phone': '09170000002',
            'driver_option': 'Self-Drive',
            'booking_date': self.tomorrow.isoformat(),
            'booking_time': '11:00',
            'return_date': self.tomorrow.isoformat(),
            'return_time': '13:00',
            'agree_rules': 'on',
        })
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'already booked')

    def test_admin_get_mutations_blocked_and_features_work(self):
        self.client.force_login(self.admin)

        # State-changing GET must be rejected (405 Method Not Allowed)
        self.assertEqual(self.client.get(reverse('approve_booking', args=[self.alice_booking.booking_id])).status_code, 405)
        self.assertEqual(self.client.get(reverse('delete_booking', args=[self.alice_booking.booking_id])).status_code, 405)

        # CSV export works
        csv_res = self.client.get(reverse('export_bookings_csv'))
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn('text/csv', csv_res['Content-Type'])
        self.assertIn(self.alice_booking.booking_id, csv_res.content.decode())

        # Support ticket persists & appears in admin support inbox
        self.client.post(reverse('customer_support'), {
            'name': 'Alice Santos',
            'contact': '09171112222',
            'booking_id': self.alice_booking.booking_id,
            'topic': 'General Inquiry',
            'message': 'Need help rescheduling.',
        })
        self.assertEqual(SupportTicket.objects.count(), 1)
        inbox = self.client.get(reverse('admin_support'))
        self.assertContains(inbox, 'Need help rescheduling.')

        # Rental tracker shows vehicle rentals (fixed query!)
        v_booking = Booking.objects.create(
            user_name='Driver One',
            user_email='d@test.com',
            user_phone='09179998888',
            service_item=self.car,
            booking_date=self.tomorrow,
            booking_time=time(9, 0),
            return_date=self.tomorrow,
            return_time=time(12, 0),
            total_price=Decimal('4650.00'),
            status=Booking.STATUS_CONFIRMED,
        )
        tracker = self.client.get(reverse('rental_tracker'))
        self.assertContains(tracker, v_booking.booking_id)
        self.assertContains(tracker, 'Toyota Vios (2023)')

    def test_simultaneous_customer_and_admin_sessions_and_account_switching(self):
        # 1. Sign in as customer Bob
        res = self.client.post(reverse('customer_login'), {
            'username': 'bob',
            'password': 'pass1234',
        })
        self.assertRedirects(res, reverse('my_bookings'))

        # 2. While Bob is signed in, sign into Admin Portal as super1 in another tab
        res_admin = self.client.post(reverse('admin_login'), {
            'username': 'super1',
            'password': 'pass1234',
        })
        self.assertRedirects(res_admin, reverse('admin_dashboard'))

        # 3. Admin Portal works as super1...
        dash = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'Logout (super1)')

        # ...AND Customer App is STILL signed in as Bob (not overwritten!)
        cust_page = self.client.get(reverse('my_bookings'))
        self.assertContains(cust_page, 'Signed in as <strong style="color: #fff;">bob</strong>')
        self.assertNotContains(cust_page, self.alice_booking.booking_id)

        # 4. Logging out of Admin Portal leaves Bob signed in on the Customer App
        self.client.get(reverse('admin_logout'))
        self.assertRedirects(self.client.get(reverse('admin_dashboard')), reverse('admin_login'))
        cust_after = self.client.get(reverse('my_bookings'))
        self.assertContains(cust_after, 'Signed in as <strong style="color: #fff;">bob</strong>')

        # 5. Customer can switch directly from Bob to Alice at /login/
        switch = self.client.post(reverse('customer_login'), {
            'username': 'alice',
            'password': 'pass1234',
        })
        self.assertRedirects(switch, reverse('my_bookings'))
        alice_page = self.client.get(reverse('my_bookings'))
        self.assertContains(alice_page, self.alice_booking.booking_id)
