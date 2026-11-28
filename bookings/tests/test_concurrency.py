from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import close_old_connections, connections
from rest_framework.test import APIClient

from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
def test_concurrent_bookings(django_user_model):
    event = Event.objects.create(
        name="Popular Concert",
        capacity=10,
    )

    users = [
        django_user_model.objects.create_user(username=f"user_{i}") for i in range(100)
    ]

    url = f"/api/events/{event.id}/book/"

    def make_booking(user):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(user=user)
            return client.post(url).status_code
        finally:
            connections.close_all()

    # 100 requests, maximum 20 running concurrently
    with ThreadPoolExecutor(max_workers=20) as executor:
        statuses = list(executor.map(make_booking, users))

    assert statuses.count(201) == 10
    assert statuses.count(409) == 90

    assert Booking.objects.filter(event=event).count() == 10
