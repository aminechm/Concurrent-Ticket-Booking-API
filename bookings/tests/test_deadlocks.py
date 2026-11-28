from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import (
    DatabaseError,
    transaction,
    close_old_connections,
    connections,
)

from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
def test_deadlock_and_retry(django_user_model):
    a = Event.objects.create(name="Event A", capacity=2)
    b = Event.objects.create(name="Event B", capacity=2)

    alice = django_user_model.objects.create_user(username="alice")
    bob = django_user_model.objects.create_user(username="bob")

    barrier = Barrier(2, timeout=10)

    def book_both(user, event_ids):
        close_old_connections()
        failures = []

        try:
            for attempt in range(3):
                try:
                    with transaction.atomic():
                        for index, event_id in enumerate(event_ids):
                            event = Event.objects.select_for_update().get(pk=event_id)

                            assert event.bookings.count() < event.capacity

                            Booking.objects.create(event=event, user=user)

                            # Only synchronize first attempts
                            if attempt == 0 and index == 0:
                                barrier.wait()

                    return failures

                except DatabaseError as exc:
                    code = getattr(exc.__cause__, "sqlstate", None)

                    if code not in ("40P01", "40001"):
                        raise

                    failures.append(code)

            pytest.fail("Retry limit exceeded")

        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        alice_future = pool.submit(book_both, alice, [a.id, b.id])
        bob_future = pool.submit(book_both, bob, [b.id, a.id])

        results = [alice_future.result(), bob_future.result()]

    print("Transaction failures:", results)

    # PostgreSQL detected exactly one deadlock
    assert sum(code == "40P01" for failures in results for code in failures) == 1

    # Both users eventually booked both events
    assert Booking.objects.count() == 4
    assert a.bookings.count() == 2
    assert b.bookings.count() == 2
