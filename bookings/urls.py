from django.urls import path
from . import views

urlpatterns = [
    path("events/<int:event_id>/book/", views.book_event),
    path("bookings/", views.my_bookings),
]
