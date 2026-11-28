from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import (
    DatabaseError,
    connection,
    connections,
    transaction,
    close_old_connections,
)

from bookings.models import Event, Booking


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "level,expected_commits",
    [
        ("READ COMMITTED", 2),
        ("SERIALIZABLE", 1),
    ],
)
def test_transaction_isolation(django_user_model, level, expected_commits):
    event = Event.objects.create(
        name="Isolation Test",
        capacity=1,
    )

    users = [
        django_user_model.objects.create_user(username=f"user_{i}") for i in range(2)
    ]

    barrier = Barrier(2, timeout=10)

    def book(user):
        close_old_connections()

        try:
            try:
                with transaction.atomic():
                    # Must be set before the first query
                    with connection.cursor() as cursor:
                        cursor.execute(f"SET TRANSACTION ISOLATION LEVEL {level}")

                    count = Booking.objects.filter(event=event).count()

                    # Both transactions read before inserting
                    barrier.wait()

                    if count < event.capacity:
                        Booking.objects.create(
                            event=event,
                            user=user,
                        )

                return "committed"

            except DatabaseError as exc:
                cause = exc.__cause__
                if getattr(cause, "sqlstate", None) == "40001":
                    return "serialization_failure"
                raise
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, users))

    print(f"\n{level}: {results}")

    assert results.count("committed") == expected_commits

    assert Booking.objects.filter(event=event).count() == expected_commits
