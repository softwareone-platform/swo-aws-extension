import datetime as dt

import pytest

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import TerminationPhasesEnum, TerminationScenarioEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.flows.termination_utils import (
    get_responsibility_transfer,
    skip_to_cleanup,
    store_relationship_end_date,
    store_scheduled_end_date,
)
from swo_aws_extension.parameters import get_relationship_end_date, get_termination_phase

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

    assert (
        get_relationship_end_date(context.order),
        get_termination_phase(context.order),
        context.termination_scenario,
    ) == (
        END_DATE.isoformat(),
        TerminationPhasesEnum.CREATE_TERMINATION_TICKET,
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

    assert get_termination_phase(context.order) == TerminationPhasesEnum.OFFBOARD_CUSTOMER
