from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from django.db import (
    transaction,
    close_old_connections,
    connections,
)
from rest_framework.test import APIClient

from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
def test_atomic_without_lock_can_oversell(django_user_model):
    event = Event.objects.create(
        name="Race Concert",
        capacity=1,
    )

    users = [
        django_user_model.objects.create_user(username=f"racer_{i}") for i in range(2)
    ]

    barrier = Barrier(2, timeout=10)

    def unsafe_booking(user):
        close_old_connections()

        try:
            with transaction.atomic():
                # Both transactions read capacity
                count = Booking.objects.filter(event=event).count()

                # Force both to finish reading
                # before either inserts
                barrier.wait()

                if count >= event.capacity:
                    return 409

                Booking.objects.create(
                    event=event,
                    user=user,
                )
                return 201
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(unsafe_booking, users))

    print("Unsafe statuses:", statuses)

    # Demonstrates the vulnerability
    assert statuses == [201, 201]
    assert Booking.objects.filter(event=event).count() == 2


@pytest.mark.django_db(transaction=True)
def test_locked_api_prevents_same_race(django_user_model):
    event = Event.objects.create(
        name="Safe Concert",
        capacity=1,
    )

    users = [
        django_user_model.objects.create_user(username=f"safe_{i}") for i in range(2)
    ]

    barrier = Barrier(2, timeout=10)
    url = f"/api/events/{event.id}/book/"

    def safe_booking(user):
        close_old_connections()

        try:
            client = APIClient()
            client.force_authenticate(user=user)

            barrier.wait()

            return client.post(url).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(safe_booking, users))

    print("Safe statuses:", statuses)

    assert sorted(statuses) == [201, 409]
    assert Booking.objects.filter(event=event).count() == 1
