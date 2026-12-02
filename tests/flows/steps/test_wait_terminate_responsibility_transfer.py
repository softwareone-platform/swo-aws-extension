import pytest
from freezegun import freeze_time

from swo_aws_extension.constants import TerminationPhasesEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import (
    ScheduleStepError,
    SkipStepError,
    UnexpectedStopError,
)
from swo_aws_extension.flows.steps.wait_terminate_responsibility_transfer import (
    WaitTerminateResponsibilityTransferStep,
)

END_DATE = "2025-06-30T23:59:59.999000+00:00"


def _build_context(
    order_factory,
    fulfillment_parameters_factory,
    relationship_end_date=END_DATE,
    termination_phase=TerminationPhasesEnum.WAIT_RELATIONSHIP_END,
):
    order = order_factory(
        fulfillment_parameters=fulfillment_parameters_factory(
            termination_phase=termination_phase, relationship_end_date=relationship_end_date
        )
    )
    return InitialAWSContext.from_order_data(order)


def test_pre_step_skips_other_phase(order_factory, fulfillment_parameters_factory, config):
    context = _build_context(
        order_factory,
        fulfillment_parameters_factory,
        termination_phase=TerminationPhasesEnum.OFFBOARD_CUSTOMER,
    )

    with pytest.raises(SkipStepError):
        WaitTerminateResponsibilityTransferStep(config).pre_step(context)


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
