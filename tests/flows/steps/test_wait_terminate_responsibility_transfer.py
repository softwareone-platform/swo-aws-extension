import pytest
from freezegun import freeze_time

from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import ScheduleStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.wait_terminate_responsibility_transfer import (
    WaitTerminateResponsibilityTransferStep,
)

END_DATE = "2025-06-30T23:59:59.999000+00:00"


def _build_context(
    order_factory,
    fulfillment_parameters_factory,
    relationship_end_date=END_DATE,
    offboard_execution_arn="",
):
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            relationship_end_date=relationship_end_date,
            offboard_execution_arn=offboard_execution_arn,
        )
    )
    return InitialAWSContext.from_order_data(order)


def test_pre_step_proceeds(order_factory, fulfillment_parameters_factory, config):
    context = _build_context(order_factory, fulfillment_parameters_factory)

    result = WaitTerminateResponsibilityTransferStep(config).pre_step(context)

    assert result is None


@freeze_time("2025-06-15 00:00:00")
def test_process_waits_before_end_date(
    order_factory, fulfillment_parameters_factory, config, mpt_client
):
    context = _build_context(order_factory, fulfillment_parameters_factory)

    with pytest.raises(ScheduleStepError):
        WaitTerminateResponsibilityTransferStep(config).process(mpt_client, context)


@freeze_time("2025-07-01 00:00:00")
def test_process_continues_after_end_date(
    order_factory, fulfillment_parameters_factory, config, mpt_client
):
    context = _build_context(order_factory, fulfillment_parameters_factory)

    result = WaitTerminateResponsibilityTransferStep(config).process(mpt_client, context)

    assert result is None


def test_process_without_end_date_stops(
    order_factory, fulfillment_parameters_factory, config, mpt_client
):
    context = _build_context(
        order_factory, fulfillment_parameters_factory, relationship_end_date=""
    )

    with pytest.raises(UnexpectedStopError):
        WaitTerminateResponsibilityTransferStep(config).process(mpt_client, context)


def test_process_cleanup_without_end_date_continues(
    order_factory, fulfillment_parameters_factory, config, mpt_client
):
    context = _build_context(
        order_factory, fulfillment_parameters_factory, relationship_end_date=""
    )
    context.withdrawal_skipped = True

    result = WaitTerminateResponsibilityTransferStep(config).process(mpt_client, context)

    assert result is None


def test_process_offboard_started_without_end_date_continues(
    order_factory, fulfillment_parameters_factory, config, mpt_client
):
    context = _build_context(
        order_factory,
        fulfillment_parameters_factory,
        relationship_end_date="",
        offboard_execution_arn="arn:aws:states:execution:1",
    )

    result = WaitTerminateResponsibilityTransferStep(config).process(mpt_client, context)

    assert result is None


def test_post_step_saves_nothing(
    mocker, order_factory, fulfillment_parameters_factory, config, mpt_client
):
    mock_update_order = mocker.patch(
        "swo_aws_extension.flows.steps.base.update_order", autospec=True
    )
    context = _build_context(order_factory, fulfillment_parameters_factory)

    WaitTerminateResponsibilityTransferStep(config).post_step(mpt_client, context)  # act

    assert mock_update_order.called is False
