import pytest

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework.test import APIClient

from hypothesis import settings, strategies as st, note, event
from hypothesis.stateful import (
    RuleBasedStateMachine,
    rule,
    invariant,
    run_state_machine_as_test,
    precondition,
)

from bookings.models import Event, Booking


class BookingMachine(RuleBasedStateMachine):

    def __init__(self):
        super().__init__()

        # Isolate each generated scenario
        self.savepoint = transaction.savepoint()

        self.event = Event.objects.create(
            name="Concert",
            capacity=3,
        )
        self.users = [
            get_user_model().objects.create_user(username=f"user_{i}") for i in range(5)
        ]

        self.clients = []
        for user in self.users:
            client = APIClient()
            client.force_authenticate(user=user)
            self.clients.append(client)

        # Independent reference model
        self.expected = set()
        self.url = f"/api/events/{self.event.id}/book/"

    @rule(user=st.integers(0, 4))
    def book(self, user):
        response = self.clients[user].post(self.url)

        if user in self.expected or len(self.expected) == 3:
            assert response.status_code == 409
        else:
            assert response.status_code == 201
            self.expected.add(user)

        note(f"User {user} BOOK -> {response.status_code}")
        event(f"BOOK {response.status_code}")

    @rule(user=st.integers(0, 4))
    def cancel(self, user):
        response = self.clients[user].delete(self.url)

        if user in self.expected:
            assert response.status_code == 204
            self.expected.remove(user)
        else:
            assert response.status_code == 404

        note(f"User {user} CANCEL -> {response.status_code}")
        event(f"CANCEL {response.status_code}")

    @rule(user=st.integers(0, 4))
    def list_bookings(self, user):
        response = self.clients[user].get("/api/bookings/")
        assert response.status_code == 200

        actual = {b["event_id"] for b in response.data}
        expected = {self.event.id} if user in self.expected else set()
        assert actual == expected

    # Only book when there is available capacity
    @precondition(lambda self: len(self.expected) < self.event.capacity)
    @rule(data=st.data())
    def book_available_seat(self, data):
        available = [i for i in range(5) if i not in self.expected]
        user = data.draw(st.sampled_from(available))

        response = self.clients[user].post(self.url)

        assert response.status_code == 201
        self.expected.add(user)

        note(f"BOOK AVAILABLE: user={user} -> 201")

    # Cancel an actual existing booking
    @precondition(lambda self: bool(self.expected))
    @rule(data=st.data())
    def cancel_existing_booking(self, data):
        user = data.draw(st.sampled_from(sorted(self.expected)))

        response = self.clients[user].delete(self.url)

        assert response.status_code == 204
        self.expected.remove(user)

        note(f"CANCEL EXISTING: user={user} -> 204")

    # When full, a new user must be rejected
    @precondition(lambda self: len(self.expected) == self.event.capacity)
    @rule(data=st.data())
    def reject_when_full(self, data):
        waiting = [i for i in range(5) if i not in self.expected]
        user = data.draw(st.sampled_from(waiting))

        response = self.clients[user].post(self.url)

        assert response.status_code == 409
        assert response.data["error"] == "Sold out"

        note(f"SOLD OUT: user={user} -> 409")

    @invariant()
    def database_integrity(self):
        bookings = Booking.objects.filter(event=self.event)

        actual = set(bookings.values_list("user_id", flat=True))
        expected = {self.users[i].id for i in self.expected}

        assert actual == expected
        assert bookings.count() == len(self.expected)
        assert bookings.count() <= self.event.capacity

    def teardown(self):
        transaction.savepoint_rollback(self.savepoint)


@pytest.mark.django_db
def test_stateful_booking():
    run_state_machine_as_test(
        BookingMachine,
        settings=settings(
            max_examples=50,
            stateful_step_count=40,
            deadline=None,
        ),
    )
