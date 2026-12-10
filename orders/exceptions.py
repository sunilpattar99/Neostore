from rest_framework import status
from rest_framework.exceptions import APIException


class InvalidOrderState(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This action is not allowed in the order's current state."
    default_code = 'invalid_order_state'


class CheckoutExpired(APIException):
    status_code = status.HTTP_410_GONE
    default_detail = 'This checkout has expired. Please start checkout again.'
    default_code = 'checkout_expired'