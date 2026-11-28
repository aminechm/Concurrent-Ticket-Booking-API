import asyncio

import httpx
import pytest

from hypothesis import given, settings, strategies as st, note
from bookings.models import Event, Booking

operation = st.tuples(
    st.integers(0, 1),  # Event
    st.integers(0, 4),  # User
    st.sampled_from(["post", "delete"]),
)

wave = st.lists(
    operation,
    min_size=2,
    max_size=8,
    unique_by=lambda x: (x[0], x[1]),
)

journeys = st.lists(
    wave,
    min_size=1,
    max_size=4,
)


@pytest.mark.django_db(transaction=True)
def test_final_stress(live_server, django_user_model):
    password = "test-password-123"

    users = [
        django_user_model.objects.create_user(
            username=f"stress_{i}",
            password=password,
        )
        for i in range(5)
    ]

    @settings(max_examples=10, deadline=None)
    @given(waves=journeys)
    def exercise(waves):
        events = [
            Event.objects.create(name="Concert A", capacity=2),
            Event.objects.create(name="Concert B", capacity=3),
        ]

        # Independent reference model
        expected = set()

        try:

            async def send_wave(actions):
                async with httpx.AsyncClient(
                    base_url=live_server.url,
                    timeout=30,
                ) as client:
                    barrier = asyncio.Barrier(len(actions))

                    async def send(event_i, user_i, method):
                        await barrier.wait()

                        return await client.request(
                            method.upper(),
                            f"/api/events/{events[event_i].id}/book/",
                            auth=(users[user_i].username, password),
                        )

                    responses = await asyncio.gather(
                        *(send(*action) for action in actions)
                    )

                    listings = await asyncio.gather(
                        *(
                            client.get(
                                "/api/bookings/",
                                auth=(user.username, password),
                            )
                            for user in users
                        )
                    )

                    return responses, listings

            for actions in waves:
                before = expected.copy()

                responses, listings = asyncio.run(send_wave(actions))

                # Check outcomes without assuming thread order
                for (event_i, user_i, method), response in zip(actions, responses):
                    key = (event_i, user_i)
                    status = response.status_code

                    if method == "post":
                        if key in before:
                            assert status == 409
                        else:
                            assert status in (201, 409)

                        if status == 201:
                            expected.add(key)

                    else:
                        assert status == (204 if key in before else 404)

                        if status == 204:
                            expected.remove(key)

                # Verify each event's committed state
                for event_i, event in enumerate(events):
                    actual = set(
                        Booking.objects.filter(event=event).values_list(
                            "user_id", flat=True
                        )
                    )

                    predicted = {
                        users[user_i].id for e, user_i in expected if e == event_i
                    }

                    assert actual == predicted
                    assert len(actual) <= event.capacity

                # Verify user isolation through real HTTP
                for user_i, response in enumerate(listings):
                    assert response.status_code == 200

                    actual_events = {item["event_id"] for item in response.json()}

                    expected_events = {events[e].id for e, u in expected if u == user_i}

                    assert actual_events == expected_events

                note(
                    f"Actions: {actions}\n"
                    f"Statuses: {[r.status_code for r in responses]}\n"
                    f"Bookings: {sorted(expected)}"
                )

        finally:
            # Isolate each Hypothesis example
            Event.objects.filter(id__in=[event.id for event in events]).delete()

    exercise()
