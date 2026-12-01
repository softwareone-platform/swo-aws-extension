import pytest

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError, SkipStepError
from swo_aws_extension.flows.steps.termination.phase import (
    advance_termination_phase,
    check_termination_phase,
)
from swo_aws_extension.parameters import get_termination_phase

SIGNED_ONLY = frozenset((TerminationScenario.NOTICE_PERIOD_SIGNED,))


def test_check_skips_other_phase(terminate_context_factory):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.WAIT_CLEANUP_DATE)

    with pytest.raises(SkipStepError):
        check_termination_phase(
            context,
            TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
            TerminationPhaseEnum.CREATE_TERMINATION_TICKET,
            SIGNED_ONLY,
        )


def test_check_moves_other_scenario_to_next_phase(terminate_context_factory):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.SCHEDULE_WITHDRAWAL)
    context.termination_scenario = TerminationScenario.CUSTOMER_WITHDRAWAL

    with pytest.raises(AlreadyProcessedStepError):
        check_termination_phase(
            context,
            TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
            TerminationPhaseEnum.CREATE_TERMINATION_TICKET,
            SIGNED_ONLY,
        )

    assert get_termination_phase(context.order) == TerminationPhaseEnum.CREATE_TERMINATION_TICKET


def test_check_passes_matching_phase_and_scenario(terminate_context_factory):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.SCHEDULE_WITHDRAWAL)
    context.termination_scenario = TerminationScenario.NOTICE_PERIOD_SIGNED

    result = check_termination_phase(
        context,
        TerminationPhaseEnum.SCHEDULE_WITHDRAWAL,
        TerminationPhaseEnum.CREATE_TERMINATION_TICKET,
        SIGNED_ONLY,
    )

    assert result is None


def test_advance_saves_next_phase(terminate_context_factory, mock_update_order, mpt_client):
    context = terminate_context_factory(termination_phase=TerminationPhaseEnum.SCHEDULE_WITHDRAWAL)

    advance_termination_phase(mpt_client, context, TerminationPhaseEnum.WAIT_CLEANUP_DATE)  # act

    assert get_termination_phase(context.order) == TerminationPhaseEnum.WAIT_CLEANUP_DATE
    mock_update_order.assert_called_once()
