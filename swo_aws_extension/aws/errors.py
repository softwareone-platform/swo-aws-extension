import json
import logging
from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

from botocore import exceptions as boto_exceptions
from requests import HTTPError, JSONDecodeError, RequestException

FuncParams = ParamSpec("FuncParams")
RetType = TypeVar("RetType")

logger = logging.getLogger(__name__)

# Keys of a boto3 ClientError response already covered by ``str(error)`` or only carrying
# transport metadata. Any other key (for example ``reason`` or ``fieldList`` in Partner
# Central validation errors) is appended to the error message as it explains the failure.
CLIENT_ERROR_RESPONSE_STANDARD_KEYS = frozenset(("Error", "ResponseMetadata"))


class AWSError(Exception):
    """AWS basic error."""


class AWSHttpError(AWSError):
    """AWS http error."""

    def __init__(self, status_code: int, response_content: str):
        self.status_code = status_code
        self.response_content = response_content
        super().__init__(f"{self.status_code} - {self.response_content}")


class AWSOpenIdError(AWSHttpError):
    """AWS openId error."""

    def __init__(self, status_code: int, payload: dict) -> None:
        super().__init__(status_code, json.dumps(payload))
        self.payload: dict = payload
        self.code: str = payload["error"]
        self.message: str = payload["error_description"]
        self.details: list = payload.get("additionalDetails", [])

    def __str__(self) -> str:
        message = f"{self.code} - {self.message}"
        if self.details:
            error_details = ", ".join(self.details)
            message = f"{message}: {error_details}"
        return message


# Organizations error reason: the end date breaks the notice period of the partner agreement.
INVALID_END_DATE_REASON = "INVALID_END_DATE"
END_DATE_NOT_END_OF_MONTH_REASON = "END_DATE_NOT_END_OF_MONTH"
END_DATE_TOO_EARLY_REASON = "END_DATE_TOO_EARLY"
END_DATE_TOO_LATE_REASON = "END_DATE_TOO_LATE"
INVALID_INPUT_ERROR_CODE = "InvalidInputException"
# InvalidInputException reasons with their own handling; any other reason is generic.
END_DATE_INVALID_INPUT_REASONS = frozenset((
    INVALID_END_DATE_REASON,
    END_DATE_NOT_END_OF_MONTH_REASON,
    END_DATE_TOO_EARLY_REASON,
    END_DATE_TOO_LATE_REASON,
))
ALREADY_IN_STATUS_ERROR_CODE = "ResponsibilityTransferAlreadyInStatusException"
INVALID_TRANSITION_ERROR_CODE = "InvalidResponsibilityTransferTransitionException"
CONSTRAINT_VIOLATION_ERROR_CODE = "ConstraintViolationException"
# Organizations error reason: the transfer is no longer active and does not allow the update.
TRANSFER_UPDATE_NOT_ALLOWED_REASON = "TRANSFER_RESPONSIBILITY_UPDATE_NOT_ALLOWED"


class TerminateResponsibilityTransferError(AWSError):
    """Raised when AWS Organizations rejects the termination of a responsibility transfer."""

    def __init__(self, code: str, reason: str, message: str) -> None:
        self.code = code
        self.reason = reason
        self.message = message
        reason_text = reason or "no reason"
        super().__init__(f"{code} ({reason_text}): {message}")

    def has_reason(self, reason: str) -> bool:
        """Whether the AWS error response has the reason."""
        return self.reason == reason

    def is_generic_invalid_input(self) -> bool:
        """Whether the error is an InvalidInputException without an end date reason."""
        return (
            self.code == INVALID_INPUT_ERROR_CODE
            and self.reason not in END_DATE_INVALID_INPUT_REASONS
        )

    def is_already_in_status(self) -> bool:
        """Whether the transfer is already in the requested status."""
        return self.code == ALREADY_IN_STATUS_ERROR_CODE

    def is_invalid_transition(self) -> bool:
        """Whether the current status of the transfer does not allow the termination."""
        return self.code == INVALID_TRANSITION_ERROR_CODE

    def is_transfer_update_not_allowed(self) -> bool:
        """Whether the transfer is no longer active and does not allow the update."""
        return (
            self.code == CONSTRAINT_VIOLATION_ERROR_CODE
            and self.reason == TRANSFER_UPDATE_NOT_ALLOWED_REASON
        )


class IneligibleForBillingTransferError(AWSError):
    """Raised when AWS rejects the billing transfer because the organization is ineligible."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def wrap_http_error(func: Callable[FuncParams, RetType]) -> Callable[FuncParams, RetType]:  # ruff:ignore[non-pep695-generic-function]
    """Wraps http error to internal."""

    @wraps(func)
    def _wrapper(*args: FuncParams.args, **kwargs: FuncParams.kwargs) -> RetType:
        try:
            return func(*args, **kwargs)
        except HTTPError as error:
            logger.exception("HTTP error in %s.", func.__name__)
            try:
                raise AWSOpenIdError(error.response.status_code, error.response.json()) from error
            except JSONDecodeError:
                raise AWSHttpError(
                    error.response.status_code, error.response.content.decode()
                ) from error
        except RequestException as error:
            logger.exception("Unexpected HTTP error in %s.", func.__name__)
            raise AWSHttpError(
                error.response.status_code, error.response.content.decode()
            ) from error

    return _wrapper


def format_client_error(error: boto_exceptions.ClientError) -> str:
    """Build the AWSError message of a boto3 ClientError with the service error details."""
    response = error.response or {}
    message = f"AWS Client error. {error}"
    request_id = response.get("ResponseMetadata", {}).get("RequestId")
    if request_id:
        message = f"{message} Request ID: {request_id}."
    details = {
        key: response[key]
        for key in response
        if key not in CLIENT_ERROR_RESPONSE_STANDARD_KEYS
        and response[key] != response.get("Error", {}).get("Message")
    }
    if details:
        message = f"{message} Details: {json.dumps(details, default=str)}"
    return message


def wrap_boto3_error(func: Callable[FuncParams, RetType]) -> Callable[FuncParams, RetType]:  # ruff:ignore[non-pep695-generic-function]
    """Wraps boto3 error to internal extension errors."""

    @wraps(func)
    def _wrapper(*args: FuncParams.args, **kwargs: FuncParams.kwargs) -> RetType:
        try:
            return func(*args, **kwargs)
        except AWSError:
            raise
        except boto_exceptions.ClientError as error:
            raise AWSError(format_client_error(error)) from error
        except boto_exceptions.BotoCoreError as error:
            logger.exception("Boto3 SDK error in %s.", func.__name__)
            raise AWSError(f"Boto3 SDK error: {error}") from error
        except Exception as error:
            logger.exception("Unexpected error in %s.", func.__name__)
            raise AWSError(f"Unexpected error: {error}") from error

    return _wrapper
