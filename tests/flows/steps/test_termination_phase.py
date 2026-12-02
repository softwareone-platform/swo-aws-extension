import pytest

from swo_aws_extension.constants import TerminationPhasesEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import SkipStepError
from swo_aws_extension.flows.steps.termination_phase import (
    build_cleanup_error,
    check_termination_phase,
    move_to_termination_phase,
    save_termination_phase,
)
from swo_aws_extension.parameters import get_termination_phase


@pytest.fixture
def context(order_factory, fulfillment_parameters_factory):
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            termination_phase=TerminationPhasesEnum.OFFBOARD_CUSTOMER
        )
    )
    return InitialAWSContext.from_order_data(order)


def test_check_termination_phase_matches(context):
    result = check_termination_phase(context, TerminationPhasesEnum.OFFBOARD_CUSTOMER)

    assert result is None


def test_check_termination_phase_skips(context):
    with pytest.raises(SkipStepError):
        check_termination_phase(context, TerminationPhasesEnum.DELETE_BILLING_GROUP)


def test_move_to_termination_phase(context):
    move_to_termination_phase(context, TerminationPhasesEnum.DELETE_BILLING_GROUP)  # act

    assert get_termination_phase(context.order) == TerminationPhasesEnum.DELETE_BILLING_GROUP


def test_save_termination_phase(mocker, context, mpt_client):
    mock_update_order = mocker.patch(
        "swo_aws_extension.flows.steps.termination_phase.update_order",
        autospec=True,
        side_effect=lambda _client, _order_id, **kwargs: {"parameters": kwargs["parameters"]},
    )

    save_termination_phase(mpt_client, context, TerminationPhasesEnum.DELETE_BILLING_GROUP)  # act

    assert (get_termination_phase(context.order), mock_update_order.call_count) == (
        TerminationPhasesEnum.DELETE_BILLING_GROUP,
        1,
    )


def test_build_cleanup_error(context):
    result = build_cleanup_error(context, "Delete billing group", "arn:bg", ValueError("boom"))

    assert (result.title, result.message) == (
        "Termination cleanup: Delete billing group",
        (
            "ORD-0792-5000-2253-4210 - Step 'Delete billing group' failed for agreement"
            " AGR-2119-4550-8674-5962 and resource arn:bg: boom"
        ),
    )
