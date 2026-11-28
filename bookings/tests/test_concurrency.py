from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import close_old_connections, connections
from rest_framework.test import APIClient

from bookings.models import Event, Booking
from threading import Barrier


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


@pytest.mark.django_db(transaction=True)
def test_concurrent_cancel_and_rebook(django_user_model):
    event = Event.objects.create(
        name="Last Seat",
        capacity=1,
    )

    users = [
        django_user_model.objects.create_user(username=name)
        for name in ["alice", "bob", "carol"]
    ]
    alice, bob, carol = users
    url = f"/api/events/{event.id}/book/"

    # Alice owns the only seat
    client = APIClient()
    client.force_authenticate(user=alice)
    assert client.post(url).status_code == 201

    barrier = Barrier(3)

    def send_request(user, method):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(user=user)

            # Synchronize the start of all 3 requests
            barrier.wait(timeout=10)

            return getattr(client, method)(url).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(send_request, alice, "delete"),
            pool.submit(send_request, bob, "post"),
            pool.submit(send_request, carol, "post"),
        ]
        statuses = [f.result() for f in futures]

    print("Concurrent results:", statuses)

    # Alice must successfully cancel
    assert statuses[0] == 204

    # Either or both competitors may see "Sold out"
    assert all(s in (201, 409) for s in statuses[1:])
    assert statuses[1:].count(201) <= 1

    bookings = Booking.objects.filter(event=event)

    # Database must agree with successful POST responses
    assert bookings.count() == statuses[1:].count(201)
    assert not bookings.filter(user=alice).exists()

    # Retry if both attempts happened before cancellation
    if not bookings.exists():
        retry = APIClient()
        retry.force_authenticate(user=bob)
        assert retry.post(url).status_code == 201

    assert Booking.objects.filter(event=event).count() == 1

    # Every user sees only their own booking
    booked_user_id = Booking.objects.get(event=event).user_id

    for user in users:
        reader = APIClient()
        reader.force_authenticate(user=user)

        response = reader.get("/api/bookings/")
        assert response.status_code == 200

        expected = [event.id] if user.id == booked_user_id else []
        assert [b["event_id"] for b in response.data] == expected
