import pytest

from django.db import IntegrityError, transaction
from bookings.models import Event, Booking


@pytest.mark.django_db
def test_multiple_users_and_no_duplicate_booking(django_user_model):
    alice = django_user_model.objects.create_user(username="alice")
    bob = django_user_model.objects.create_user(username="bob")

    event = Event.objects.create(name="Concert", capacity=10)

    Booking.objects.create(event=event, user=alice)
    Booking.objects.create(event=event, user=bob)

    assert event.bookings.count() == 2

    # Alice attempts a second booking
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Booking.objects.create(event=event, user=alice)

    assert event.bookings.count() == 2


@pytest.mark.django_db
def test_event_capacity_cannot_be_zero():
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Event.objects.create(name="Invalid", capacity=0)
