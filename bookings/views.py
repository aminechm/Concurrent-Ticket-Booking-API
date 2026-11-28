from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Event, Booking


@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def book_event(request, event_id):
    try:
        with transaction.atomic():
            event = get_object_or_404(
                Event.objects.select_for_update(),
                id=event_id,
            )

            if request.method == "DELETE":
                deleted, _ = Booking.objects.filter(
                    event=event,
                    user=request.user,
                ).delete()

                return Response(status=204 if deleted else 404)

            # Invariant 1: no duplicate bookings
            if Booking.objects.filter(
                event=event,
                user=request.user,
            ).exists():
                return Response(
                    {"error": "Already booked"},
                    status=409,
                )

            # Invariant 2: never exceed capacity
            if event.bookings.count() >= event.capacity:
                return Response(
                    {"error": "Sold out"},
                    status=409,
                )

            booking = Booking.objects.create(
                event=event,
                user=request.user,
            )

    except IntegrityError:
        return Response(
            {"error": "Booking conflict"},
            status=409,
        )

    return Response({"id": booking.id}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_bookings(request):
    bookings = Booking.objects.filter(user=request.user).order_by("id")

    return Response([{"id": b.id, "event_id": b.event_id} for b in bookings])
