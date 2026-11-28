from hypothesis import given, settings, strategies as st
from hypothesis.extra.django import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from bookings.models import Event, Booking


class TestBookingProperties(TestCase):

    @settings(max_examples=50, deadline=None)
    @given(
        actions=st.lists(
            st.tuples(
                st.integers(min_value=0, max_value=4),
                st.sampled_from(["book", "list"]),
            ),
            min_size=1,
            max_size=40,
        )
    )
    def test_random_user_journeys(self, actions):
        event = Event.objects.create(
            name="Concert",
            capacity=3,
        )

        users = [
            get_user_model().objects.create_user(username=f"user_{i}") for i in range(5)
        ]

        clients = []
        for user in users:
            client = APIClient()
            client.force_authenticate(user=user)
            clients.append(client)

        # Our independent expected model
        booked_users = set()

        for user_index, action in actions:
            client = clients[user_index]

            if action == "book":
                response = client.post(f"/api/events/{event.id}/book/")

                can_book = (
                    user_index not in booked_users
                    and len(booked_users) < event.capacity
                )

                if can_book:
                    assert response.status_code == 201
                    booked_users.add(user_index)
                else:
                    assert response.status_code == 409

            elif action == "list":
                response = client.get("/api/bookings/")
                assert response.status_code == 200

                expected = [event.id] if user_index in booked_users else []

                assert [b["event_id"] for b in response.data] == expected

            # Invariants after EVERY operation
            actual_user_ids = set(
                Booking.objects.filter(event=event).values_list("user_id", flat=True)
            )

            expected_user_ids = {users[i].id for i in booked_users}

            assert actual_user_ids == expected_user_ids
            assert Booking.objects.filter(event=event).count() == len(booked_users)
            assert len(booked_users) <= event.capacity
