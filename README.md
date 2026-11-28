pytest -v -s bookings/tests/test_stateful.py \
 --hypothesis-verbosity=verbose \
 --hypothesis-show-

pytest -v -s \
 bookings/tests/test_concurrency.py::test_concurrent_cancel_and_rebook
