import pytest
import schemathesis

from hypothesis import settings, note

from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
def test_stateful_api_workflow(live_server, django_user_model):
    user = django_user_model.objects.create_user(
        username="alice",
        password="test-pass",
    )
    event = Event.objects.create(
        name="Concert",
        capacity=1,
    )

    schema = schemathesis.openapi.from_url(f"{live_server.url}/api/schema/?format=json")

    class Workflow(schema.as_state_machine()):

        def setup(self):
            # Reset each generated scenario
            Booking.objects.filter(event=event).delete()
            self.booked = False

        def before_call(self, case):
            if "event_id" in (case.path_parameters or {}):
                case.path_parameters["event_id"] = event.id

        def get_call_kwargs(self, case):
            kwargs = super().get_call_kwargs(case)
            kwargs["auth"] = ("alice", "test-pass")
            return kwargs

        def after_call(self, response, case):
            method = case.method.upper()

            if case.path == "/api/events/{event_id}/book/":
                if method == "POST":
                    expected = 409 if self.booked else 201
                    assert response.status_code == expected

                    if response.status_code == 201:
                        self.booked = True

                elif method == "DELETE":
                    expected = 204 if self.booked else 404
                    assert response.status_code == expected

                    if response.status_code == 204:
                        self.booked = False

            elif case.path == "/api/bookings/" and method == "GET":
                assert response.status_code == 200

                expected = [event.id] if self.booked else []
                actual = [b["event_id"] for b in response.json()]
                assert actual == expected

            # Database integrity after every request
            bookings = Booking.objects.filter(event=event)

            assert bookings.count() == int(self.booked)
            assert bookings.count() <= event.capacity

            note(f"{method} {case.path}: {response.status_code}")

    Workflow.run(
        settings=settings(
            Workflow.TestCase.settings,
            max_examples=20,
            stateful_step_count=10,
        )
    )
