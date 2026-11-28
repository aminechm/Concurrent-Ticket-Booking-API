import pytest

from rest_framework.test import APIClient
from bookings.models import Event, Booking


@pytest.mark.django_db
def test_multiple_users_booking(django_user_model):
    alice = django_user_model.objects.create_user(username="alice")
    bob = django_user_model.objects.create_user(username="bob")

    event = Event.objects.create(
        name="Concert",
        capacity=10,
    )

    alice_client = APIClient()
    bob_client = APIClient()

    alice_client.force_authenticate(user=alice)
    bob_client.force_authenticate(user=bob)

    url = f"/api/events/{event.id}/book/"

    # Alice books
    response = alice_client.post(url)
    assert response.status_code == 201
    alice_booking_id = response.data["id"]

    # Bob books
    response = bob_client.post(url)
    assert response.status_code == 201
    bob_booking_id = response.data["id"]

    # Alice cannot book twice
    response = alice_client.post(url)
    assert response.status_code == 409

    # Alice only sees her booking
    response = alice_client.get("/api/bookings/")
    assert response.status_code == 200
    assert [b["id"] for b in response.data] == [alice_booking_id]

    # Bob only sees his booking
    response = bob_client.get("/api/bookings/")
    assert response.status_code == 200
    assert [b["id"] for b in response.data] == [bob_booking_id]

    assert Booking.objects.count() == 2


@pytest.mark.django_db
def test_event_never_exceeds_capacity(django_user_model):
    event = Event.objects.create(
        name="Limited Concert",
        capacity=10,
    )

    statuses = []

    for i in range(100):
        user = django_user_model.objects.create_user(username=f"user_{i}")

        client = APIClient()
        client.force_authenticate(user=user)

        response = client.post(f"/api/events/{event.id}/book/")
        statuses.append(response.status_code)

    assert statuses.count(201) == 10
    assert statuses.count(409) == 90
    assert Booking.objects.filter(event=event).count() == 10


@pytest.mark.django_db
def test_cancel_and_rebook(django_user_model):
    event = Event.objects.create(
        name="Concert",
        capacity=1,
    )

    alice = django_user_model.objects.create_user(username="alice")
    bob = django_user_model.objects.create_user(username="bob")

    alice_client = APIClient()
    alice_client.force_authenticate(user=alice)

    bob_client = APIClient()
    bob_client.force_authenticate(user=bob)

    url = f"/api/events/{event.id}/book/"

    # Alice takes the only seat
    assert alice_client.post(url).status_code == 201

    # Bob cannot book or cancel Alice's booking
    assert bob_client.post(url).status_code == 409
    assert bob_client.delete(url).status_code == 404

    # Alice cancels
    assert alice_client.delete(url).status_code == 204

    # Bob books the newly available seat
    assert bob_client.post(url).status_code == 201

    assert list(
        Booking.objects.filter(event=event).values_list("user_id", flat=True)
    ) == [bob.id]


@pytest.mark.django_db
def test_bookings_require_authentication():
    client = APIClient()

    response = client.get("/api/bookings/")

    assert response.status_code in (401, 403)

    client.credentials(HTTP_AUTHORIZATION="Basic invalid")

    response = client.get("/api/bookings/")

    assert response.status_code in (401, 403)
