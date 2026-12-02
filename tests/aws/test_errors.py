from http import HTTPStatus

import pytest
from botocore import exceptions as botocore_exceptions
from requests import HTTPError, JSONDecodeError, RequestException

from swo_aws_extension.aws.errors import (
    AWSError,
    AWSHttpError,
    AWSOpenIdError,
    TerminateResponsibilityTransferError,
    wrap_boto3_error,
    wrap_http_error,
)


def test_aws_error():
    result = AWSError("Test error")

    assert str(result) == "Test error"


def test_aws_http_error():
    result = AWSHttpError(HTTPStatus.INTERNAL_SERVER_ERROR, "Internal Server Error")

    assert str(result) == "500 - Internal Server Error"


def test_aws_openid_error():
    payload = {
        "error": "invalid_client",
        "error_description": "XXXYYYZZZ: The provided client secret keys for app [...]",
        "error_codes": [7000222],
        "timestamp": "2025-04-10 13:54:58Z",
        "trace_id": "69f6231f-ceea-474a-8c9e-fb5355124900",
        "correlation_id": "8968464e-aee5-4469-923e-d1960b29f51d",
        "error_uri": "https://login.microsoftonline.com/error?code=7000222",
    }

    result = AWSOpenIdError(HTTPStatus.UNAUTHORIZED, payload)

    assert (
        str(result) == "invalid_client - XXXYYYZZZ: The provided client secret keys for app [...]"
    )


def test_aws_openid_error_additional_details():
    payload = {
        "error": "invalid_client",
        "error_description": "XXXYYYZZZ: The provided client secret keys for app [...]",
        "error_codes": [7000222],
        "timestamp": "2025-04-10 13:54:58Z",
        "trace_id": "69f6231f-ceea-474a-8c9e-fb5355124900",
        "correlation_id": "8968464e-aee5-4469-923e-d1960b29f51d",
        "error_uri": "https://login.microsoftonline.com/error?code=7000222",
        "additionalDetails": ["Detail1", "Detail2"],
    }

    result = AWSOpenIdError(HTTPStatus.UNAUTHORIZED, payload)

    assert str(result) == (
        "invalid_client - XXXYYYZZZ: The provided client secret keys for app [...]: "
        "Detail1, Detail2"
    )


def test_wrap_http_error_http_error(mocker):
    func = mocker.Mock()
    func.__name__ = "test_wrap_http_error_http_error"
    func.side_effect = HTTPError(
        response=mocker.Mock(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            json=mocker.Mock(side_effect=JSONDecodeError("msg", "doc", 0)),
            content=b"Internal Server Error",
        )
    )
    wrapped_func = wrap_http_error(func)

    with pytest.raises(AWSHttpError) as error:
        wrapped_func()

    assert str(error.value) == "500 - Internal Server Error"


def test_wrap_http_error_request_exception(mocker):
    func = mocker.Mock()
    func.__name__ = "test_wrap_http_error_request_exception"
    func.side_effect = RequestException(
        response=mocker.Mock(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR, content=b"Internal Server Error"
        )
    )
    wrapped_func = wrap_http_error(func)

    with pytest.raises(AWSError) as error:
        wrapped_func()

    assert str(error.value) == "500 - Internal Server Error"


def test_wrap_boto3_error_client_error(mocker):
    func = mocker.Mock()
    func.__name__ = "test_wrap_boto3_error_client_error"
    func.side_effect = botocore_exceptions.ClientError(
        {"Error": {"Code": "TestError", "Message": "Test error"}}, "TestOperation"
    )
    wrapped_func = wrap_boto3_error(func)

    with pytest.raises(AWSError) as error:
        wrapped_func()

    assert (
        str(error.value) == "AWS Client error. An error occurred (TestError) when calling the T"
        "estOperation operation: Test error"
    )


def test_wrap_boto3_error_client_error_with_service_details(mocker):
    func = mocker.Mock()
    func.__name__ = "test_wrap_boto3_error_client_error_with_service_details"
    func.side_effect = botocore_exceptions.ClientError(
        {
            "Error": {"Code": "ValidationException", "Message": "1 validation error detected."},
            "ResponseMetadata": {"RequestId": "b21d5267", "HTTPStatusCode": 400},
            "message": "1 validation error detected.",
            "reason": "BUSINESS_VALIDATION_FAILED",
            "fieldList": [{"name": "associationType", "code": "ACTION_NOT_PERMITTED"}],
        },
        "CreateRelationship",
    )
    wrapped_func = wrap_boto3_error(func)

    with pytest.raises(AWSError) as error:
        wrapped_func()

    assert str(error.value) == (
        "AWS Client error. An error occurred (ValidationException) when calling the "
        "CreateRelationship operation: 1 validation error detected. Request ID: b21d5267. "
        'Details: {"reason": "BUSINESS_VALIDATION_FAILED", "fieldList": '
        '[{"name": "associationType", "code": "ACTION_NOT_PERMITTED"}]}'
    )


def test_wrap_boto3_error_boto_core_error(mocker):
    func = mocker.Mock()
    func.__name__ = "test_wrap_boto3_error_boto_core_error"
    func.side_effect = botocore_exceptions.BotoCoreError()
    wrapped_func = wrap_boto3_error(func)

    with pytest.raises(AWSError) as error:
        wrapped_func()

    assert str(error.value) == "Boto3 SDK error: An unspecified error occurred"


def test_wrap_boto3_error_unexpected_error(mocker):
    func = mocker.Mock()
    func.__name__ = "test_wrap_boto3_error_unexpected_error"
    func.side_effect = Exception("Unexpected error")
    wrapped_func = wrap_boto3_error(func)

    with pytest.raises(AWSError) as error:
        wrapped_func()

    assert "Unexpected error: Unexpected error" in str(error.value)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("INVALID_END_DATE", True),
        ("END_DATE_TOO_EARLY", False),
    ],
)
def test_terminate_error_has_reason(reason, expected):
    error = TerminateResponsibilityTransferError("InvalidInputException", reason, "message")

    result = error.has_reason("INVALID_END_DATE")

    assert result is expected


@pytest.mark.parametrize(
    ("code", "reason", "expected"),
    [
        ("InvalidInputException", "", True),
        ("InvalidInputException", "OTHER_REASON", True),
        ("InvalidInputException", "INVALID_END_DATE", False),
        ("InvalidInputException", "END_DATE_NOT_END_OF_MONTH", False),
        ("InvalidInputException", "END_DATE_TOO_EARLY", False),
        ("InvalidInputException", "END_DATE_TOO_LATE", False),
        ("AccessDeniedException", "", False),
    ],
)
def test_terminate_error_is_generic_invalid_input(code, reason, expected):
    error = TerminateResponsibilityTransferError(code, reason, "message")

    result = error.is_generic_invalid_input()

    assert result is expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("ResponsibilityTransferAlreadyInStatusException", True),
        ("InvalidResponsibilityTransferTransitionException", False),
    ],
)
def test_terminate_error_is_already_in_status(code, expected):
    error = TerminateResponsibilityTransferError(code, "", "message")

    result = error.is_already_in_status()

    assert result is expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("InvalidResponsibilityTransferTransitionException", True),
        ("ConstraintViolationException", False),
    ],
)
def test_terminate_error_is_invalid_transition(code, expected):
    error = TerminateResponsibilityTransferError(code, "", "message")

    result = error.is_invalid_transition()

    assert result is expected


@pytest.mark.parametrize(
    ("code", "reason", "expected"),
    [
        ("ConstraintViolationException", "TRANSFER_RESPONSIBILITY_UPDATE_NOT_ALLOWED", True),
        ("ConstraintViolationException", "OTHER_REASON", False),
        ("InvalidResponsibilityTransferTransitionException", "", False),
    ],
)
def test_terminate_error_is_transfer_update_not_allowed(code, reason, expected):
    error = TerminateResponsibilityTransferError(code, reason, "message")

    result = error.is_transfer_update_not_allowed()

    assert result is expected


def test_terminate_error_message():
    result = TerminateResponsibilityTransferError(
        "InvalidInputException", "INVALID_END_DATE", "Bad"
    )

    assert str(result) == "InvalidInputException (INVALID_END_DATE): Bad"
