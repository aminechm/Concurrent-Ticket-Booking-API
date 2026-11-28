import asyncio

import httpx
import pytest

from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
def test_real_http_concurrency(live_server, django_user_model):
    event = Event.objects.create(
        name="HTTPX Concert",
        capacity=3,
    )

    password = "test-password-123"

    users = [
        django_user_model.objects.create_user(
            username=f"httpx_user_{i}",
            password=password,
        )
        for i in range(10)
    ]

    async def run_requests():
        async with httpx.AsyncClient(
            base_url=live_server.url,
            timeout=30,
        ) as client:

            # Synchronize all 10 request coroutines
            barrier = asyncio.Barrier(len(users))

            async def book(user):
                await barrier.wait()

                response = await client.post(
                    f"/api/events/{event.id}/book/",
                    auth=(user.username, password),
                )
                return response.status_code

            # Send concurrent HTTP requests
            statuses = await asyncio.gather(*(book(user) for user in users))

            # Each user reads their own bookings
            listings = await asyncio.gather(
                *(
                    client.get(
                        "/api/bookings/",
                        auth=(user.username, password),
                    )
                    for user in users
                )
            )

            return statuses, listings

    statuses, listings = asyncio.run(run_requests())

    print("HTTP responses:", statuses)

    assert statuses.count(201) == 3
    assert statuses.count(409) == 7

    # Compare HTTP responses with committed database state
    expected_ids = {user.id for user, status in zip(users, statuses) if status == 201}

    actual_ids = set(
        Booking.objects.filter(event=event).values_list("user_id", flat=True)
    )

    assert actual_ids == expected_ids

    # Verify user isolation through real HTTP
    for user, response in zip(users, listings):
        assert response.status_code == 200

        expected_events = [event.id] if user.id in expected_ids else []

        assert [booking["event_id"] for booking in response.json()] == expected_events
