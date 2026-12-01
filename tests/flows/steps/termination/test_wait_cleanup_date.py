import datetime as dt

import pytest
from freezegun import freeze_time

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError, ScheduleStepError
from swo_aws_extension.flows.steps.termination.wait_cleanup_date import (
    WaitTerminationCleanupDate,
)
from swo_aws_extension.parameters import get_termination_phase

END_DATE = dt.datetime.fromisoformat("2027-03-31T23:59:59.999000+00:00")


@pytest.fixture
def wait_context(terminate_context_factory):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.WAIT_CLEANUP_DATE)
    context.termination_scenario = TerminationScenario.NOTICE_PERIOD_SIGNED
    context.termination_effective_date = END_DATE
    return context


@freeze_time("2027-03-30T23:59:59+00:00")
def test_process_waits_before_cleanup_day(config, wait_context, mpt_client):
    step = WaitTerminationCleanupDate(config)

    with pytest.raises(ScheduleStepError):
        step.process(mpt_client, wait_context)


@freeze_time("2027-03-31T00:00:00+00:00")
def test_process_continues_on_cleanup_day(config, wait_context, mpt_client):
    step = WaitTerminationCleanupDate(config)

    result = step.process(mpt_client, wait_context)

    assert result is None


def test_pre_step_moves_on_without_end_date(config, wait_context):
    wait_context.termination_effective_date = None
    step = WaitTerminationCleanupDate(config)

    with pytest.raises(AlreadyProcessedStepError):
        step.pre_step(wait_context)

    assert get_termination_phase(wait_context.order) == (
        TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS
    )
