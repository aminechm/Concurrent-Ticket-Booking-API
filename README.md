# Concurrent Ticket Booking API

A small Django side project to explore **property-based testing in Python**. I use randomized, stateful, and concurrent multi-user requests to find bugs that ordinary example-based tests can miss.

## Stack

Django REST Framework · PostgreSQL · pytest · Hypothesis · HTTPX · Schemathesis

## Run locally

Requires Python 3.13 and Docker.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d
python manage.py migrate
pytest -q
```

## What I'm testing

- **Integrity:** unique bookings and no overselling.
- **Property-based journeys:** random book → cancel → rebook sequences across users.
- **Concurrency:** independent DB connections, row locks, race conditions, isolation levels, and deadlocks.
- **API contracts:** real HTTP requests and OpenAPI-driven Schemathesis tests.

GitHub Actions runs the test suite against a real PostgreSQL service on pushes and pull requests.
