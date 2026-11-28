def add_booking_links(result, generator, request, public):
    paths = result["paths"]

    event_ops = paths["/api/events/{event_id}/book/"]
    list_op = paths["/api/bookings/"]["get"]

    post = event_ops["post"]
    delete = event_ops["delete"]

    post["responses"]["201"]["links"] = {
        "ReadBookings": {
            "operationId": list_op["operationId"],
        },
        "CancelBooking": {
            "operationId": delete["operationId"],
            "parameters": {
                "event_id": "$request.path.event_id",
            },
        },
    }

    delete["responses"]["204"]["links"] = {
        "BookAgain": {
            "operationId": post["operationId"],
            "parameters": {
                "event_id": "$request.path.event_id",
            },
        },
    }

    return result
