import datetime as dt

import pytest

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import TerminationScenarioEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.flows.termination_utils import (
    build_cleanup_error,
    check_withdrawal_pending,
    get_responsibility_transfer,
    is_cleanup_without_withdrawal,
    skip_to_cleanup,
    store_relationship_end_date,
    store_scheduled_end_date,
)
from swo_aws_extension.parameters import get_relationship_end_date

END_DATE = dt.datetime.fromisoformat("2025-06-30T23:59:59.999000+00:00")


@pytest.fixture
def context(order_factory, mocker):
    initial_context = InitialAWSContext.from_order_data(order_factory())
    initial_context.aws_client = mocker.Mock()
    return initial_context


def test_get_responsibility_transfer(context):
    context.aws_client.get_responsibility_transfer_details.return_value = {
        "ResponsibilityTransfer": {"Id": "rt-1"}
    }

    result = get_responsibility_transfer(context, "rt-1")

    assert result == {"Id": "rt-1"}


def test_get_responsibility_transfer_error(context):
    context.aws_client.get_responsibility_transfer_details.side_effect = AWSError("boom")

    with pytest.raises(UnexpectedStopError):
        get_responsibility_transfer(context, "rt-1")


def test_store_relationship_end_date(context):
    store_relationship_end_date(context, END_DATE, TerminationScenarioEnum.NO_COMMITMENT)  # act

    assert (get_relationship_end_date(context.order), context.termination_scenario) == (
        END_DATE.isoformat(),
        TerminationScenarioEnum.NO_COMMITMENT,
    )


@pytest.mark.parametrize(
    ("transfer", "expected"),
    [
        ({"Id": "rt-1", "EndTimestamp": END_DATE}, (True, END_DATE.isoformat())),
        ({"Id": "rt-1"}, (False, "")),
    ],
)
def test_store_scheduled_end_date(context, transfer, expected):
    result = store_scheduled_end_date(context, transfer)

    assert (result, get_relationship_end_date(context.order)) == expected


def test_skip_to_cleanup(context):
    skip_to_cleanup(context, "Transfer is declined")  # act

    assert context.withdrawal_skipped is True


@pytest.fixture
def build_context(order_factory, fulfillment_parameters_factory):
    def factory(relationship_end_date="", offboard_execution_arn="", *, withdrawal_skipped=False):
        order = order_factory(
            fulfillment_parameters=fulfillment_parameters_factory(
                relationship_end_date=relationship_end_date,
                offboard_execution_arn=offboard_execution_arn,
            )
        )
        initial_context = InitialAWSContext.from_order_data(order)
        initial_context.withdrawal_skipped = withdrawal_skipped
        return initial_context

    return factory


@pytest.mark.parametrize(
    ("parameter_values", "expected"),
    [
        ({}, False),
        ({"withdrawal_skipped": True}, True),
        ({"offboard_execution_arn": "arn:1"}, True),
    ],
)
def test_is_cleanup_without_withdrawal(build_context, parameter_values, expected):
    context = build_context(**parameter_values)

    result = is_cleanup_without_withdrawal(context)

    assert result is expected


@pytest.mark.parametrize(
    ("parameter_values", "match"),
    [
        ({"relationship_end_date": END_DATE.isoformat()}, "end date already known"),
        ({"withdrawal_skipped": True}, "withdrawal is skipped"),
        ({"offboard_execution_arn": "arn:1"}, "withdrawal is skipped"),
    ],
)
def test_check_withdrawal_pending_skips(build_context, parameter_values, match):
    context = build_context(**parameter_values)

    with pytest.raises(SkipStepError, match=match):
        check_withdrawal_pending(context)


def test_check_withdrawal_pending_proceeds(build_context):
    context = build_context()

    result = check_withdrawal_pending(context)

    assert result is None


def test_build_cleanup_error(context):
    context.agreement = {"id": "AGR-1"}

    result = build_cleanup_error(context, "Delete group", "arn:group", "boom")

    assert (result.title, result.message) == (
        "Termination cleanup: Delete group",
        (
            f"{context.order_id} - Step 'Delete group' failed for agreement AGR-1 and resource"
            " arn:group: boom"
        ),
    )
