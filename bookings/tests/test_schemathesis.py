import pytest
import schemathesis

from hypothesis import given, settings, strategies as st, note
from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
def test_schemathesis_booking_contract(live_server, django_user_model):
    alice = django_user_model.objects.create_user(
        username="alice",
        password="test-pass",
    )
    bob = django_user_model.objects.create_user(
        username="bob",
        password="test-pass",
    )

    event = Event.objects.create(
        name="Concert",
        capacity=1,
    )

    schema = schemathesis.openapi.from_url(f"{live_server.url}/api/schema/?format=json")

    operation = schema["/api/events/{event_id}/book/"]["POST"]

    @settings(max_examples=20, deadline=None)
    @given(
        case=operation.as_strategy(path_parameters={"event_id": event.id}),
        state=st.sampled_from(
            [
                "empty",
                "already_booked",
                "sold_out",
            ]
        ),
    )
    def exercise(case, state):
        # Reset state before each generated example
        Booking.objects.filter(event=event).delete()

        if state == "already_booked":
            Booking.objects.create(event=event, user=alice)

        elif state == "sold_out":
            Booking.objects.create(event=event, user=bob)

        response = case.call(auth=("alice", "test-pass"))

        expected_status = 201 if state == "empty" else 409

        assert response.status_code == expected_status

        # Validate against the OpenAPI contract
        case.validate_response(response)

        # Database integrity
        assert Booking.objects.filter(event=event).count() == 1

        note(f"{state}: HTTP {response.status_code}")

    exercise()
