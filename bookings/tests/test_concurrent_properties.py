from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from rest_framework.test import APIClient

from hypothesis import given, settings, example, note
from hypothesis import strategies as st
from hypothesis.extra.django import TransactionTestCase

from bookings.models import Event, Booking

# One user performs one operation per batch
operation = st.tuples(
    st.integers(min_value=0, max_value=4),
    st.sampled_from(["post", "delete"]),
)

batch = st.lists(
    operation,
    min_size=2,
    max_size=5,
    unique_by=lambda item: item[0],
)

journeys = st.lists(
    batch,
    min_size=1,
    max_size=4,
)


class TestConcurrentProperties(TransactionTestCase):

    @settings(max_examples=15, deadline=None)
    @example(
        waves=[
            [(0, "post"), (1, "post"), (2, "post")],
            [(1, "delete"), (3, "post"), (4, "post")],
            [(3, "post"), (4, "post")],
        ]
    )
    @given(waves=journeys)
    def test_random_concurrent_journeys(self, waves):
        event = Event.objects.create(
            name="Concert",
            capacity=3,
        )

        users = [
            get_user_model().objects.create_user(username=f"user_{i}") for i in range(5)
        ]

        url = f"/api/events/{event.id}/book/"
        expected = set()

        for wave in waves:
            before = expected.copy()
            barrier = Barrier(len(wave))

            def request(user_index, method):
                close_old_connections()
                try:
                    client = APIClient()
                    client.force_authenticate(user=users[user_index])

                    barrier.wait(timeout=10)

                    response = (
                        client.post(url) if method == "post" else client.delete(url)
                    )
                    return response.status_code
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=len(wave)) as pool:
                futures = [pool.submit(request, user, method) for user, method in wave]
                statuses = [future.result() for future in futures]

            for (user, method), status in zip(wave, statuses):
                if method == "post":
                    if user in before:
                        assert status == 409
                    else:
                        assert status in (201, 409)

                    if status == 201:
                        expected.add(user)

                else:
                    assert status == (204 if user in before else 404)

                    if status == 204:
                        expected.remove(user)

            # Verify committed database state
            actual = set(
                Booking.objects.filter(event=event).values_list("user_id", flat=True)
            )

            expected_ids = {users[i].id for i in expected}

            assert actual == expected_ids
            assert len(actual) <= event.capacity

            # Verify isolation through GET API
            for i, user in enumerate(users):
                client = APIClient()
                client.force_authenticate(user=user)

                response = client.get("/api/bookings/")
                assert response.status_code == 200

                assert len(response.data) == (1 if i in expected else 0)

            note(f"Wave: {wave}")
            note(f"HTTP statuses: {statuses}")
            note(f"Booked users: {sorted(expected)}")
