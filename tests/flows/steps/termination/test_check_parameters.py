import pytest

from swo_aws_extension.constants import FulfillmentParametersEnum
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.flows.steps.termination.check_parameters import (
    CheckTerminationParameters,
)


@pytest.fixture
def mock_notify(mocker):
    return mocker.patch(
        "swo_aws_extension.flows.steps.base.notify_one_time_error",
        autospec=True,
    )


@pytest.mark.parametrize(
    "missing_parameter",
    [
        FulfillmentParametersEnum.TERMINATION_SCENARIO,
        FulfillmentParametersEnum.TERMINATION_PHASE,
        FulfillmentParametersEnum.CRM_REMOVAL_REQUEST_TICKET_ID,
        FulfillmentParametersEnum.OFFBOARD_EXECUTION_ARN,
    ],
)
def test_process_stops_for_missing_parameter(
    order_without_fulfillment_parameter, mpt_client, missing_parameter
):
    order = order_without_fulfillment_parameter(missing_parameter.value)
    context = TerminateContext.from_order_data(order)
    step = CheckTerminationParameters()

    with pytest.raises(UnexpectedStopError) as error:
        step.process(mpt_client, context)

    assert error.value.message == (
        f"ORD-0792-5000-2253-4210 - The order has no fulfillment parameters"
        f" {missing_parameter.value}. Recover the order as docs/migrations.md describes:"
        f" fail the order and create a new termination order, or add the missing"
        f" parameters to the order by hand."
    )


def test_process_passes_with_all_parameters(order_factory, mpt_client):
    context = TerminateContext.from_order_data(order_factory(order_type="Termination"))
    step = CheckTerminationParameters()

    result = step.process(mpt_client, context)

    assert result is None


def test_step_notifies_and_stops_pipeline(
    mocker, order_without_fulfillment_parameter, mpt_client, mock_notify
):
    order = order_without_fulfillment_parameter(FulfillmentParametersEnum.TERMINATION_PHASE.value)
    context = TerminateContext.from_order_data(order)
    next_step = mocker.stub()
    step = CheckTerminationParameters()

    step(mpt_client, context, next_step)  # act

    assert (mock_notify.call_args.args[0], next_step.call_count) == (
        "Termination parameters missing",
        0,
    )


def test_post_step_logs(order_factory, mpt_client, caplog):
    context = TerminateContext.from_order_data(order_factory(order_type="Termination"))
    step = CheckTerminationParameters()

    step.post_step(mpt_client, context)  # act

    assert caplog.messages == [
        "ORD-0792-5000-2253-4210 - Next - Termination parameters are present"
    ]
