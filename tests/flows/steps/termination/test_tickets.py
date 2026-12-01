import datetime as dt

import pytest
from freezegun import freeze_time

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.steps.crm_tickets.templates.termination import (
    TERMINATION_SCENARIO_TEXTS,
)
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError
from swo_aws_extension.flows.steps.termination.tickets import (
    CRMTicketRemovalRequest,
    CRMTicketTermination,
)
from swo_aws_extension.parameters import (
    get_crm_removal_request_ticket_id,
    get_crm_terminate_order_ticket_id,
    get_termination_phase,
)

END_DATE = dt.datetime.fromisoformat("2027-03-31T23:59:59.999000+00:00")


@pytest.fixture
def mock_ticket_manager(mocker):
    ticket_manager = mocker.patch(
        "swo_aws_extension.flows.steps.crm_tickets.base.TicketManager", autospec=True
    )
    ticket_manager.return_value.create_new_ticket.return_value = "CS-0001"
    return ticket_manager.return_value


def _summary(mock_ticket_manager):
    return mock_ticket_manager.create_new_ticket.call_args.args[1]


def test_removal_request_creates_ticket_once(
    config, terminate_context_factory, mock_ticket_manager, mpt_client
):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL
    )
    context.termination_scenario = TerminationScenario.FIXED_COMMITMENT
    step = CRMTicketRemovalRequest(config)
    step.pre_step(context)

    step.process(mpt_client, context)  # act

    assert get_crm_removal_request_ticket_id(context.order) == "CS-0001"
    assert "rel-123456" in _summary(mock_ticket_manager)


def test_removal_request_skips_existing_ticket(config, terminate_context_factory):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL,
        crm_removal_request_ticket_id="CS-0001",
    )
    context.termination_scenario = TerminationScenario.FIXED_COMMITMENT
    step = CRMTicketRemovalRequest(config)

    with pytest.raises(AlreadyProcessedStepError):
        step.pre_step(context)

    assert get_termination_phase(context.order) == TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE


def test_removal_request_passes_other_scenarios(config, terminate_context_factory):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL
    )
    context.termination_scenario = TerminationScenario.NO_COMMITMENT
    step = CRMTicketRemovalRequest(config)

    with pytest.raises(AlreadyProcessedStepError):
        step.pre_step(context)

    assert get_termination_phase(context.order) == TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE


@pytest.mark.parametrize(
    ("scenario", "end_date", "expected_lines"),
    [
        (
            TerminationScenario.NOTICE_PERIOD_SIGNED,
            END_DATE,
            (
                "<b>Withdrawal date:</b> 2026-12-01 10:00:00",
                "<b>Billing transfer end date:</b> 2027-03-31 23:59:59",
                "<b>Cleanup date:</b> 2027-03-31 00:00:00",
            ),
        ),
        (
            TerminationScenario.CUSTOMER_WITHDRAWAL,
            END_DATE,
            (
                "<b>Withdrawal date:</b> Scheduled by the customer in AWS",
                "<b>Billing transfer end date:</b> 2027-03-31 23:59:59",
            ),
        ),
        (
            TerminationScenario.NO_ACTIVE_TRANSFER,
            None,
            (
                "<b>Withdrawal date:</b> Not scheduled",
                "<b>Billing transfer end date:</b> Not scheduled",
                "<b>Cleanup date:</b> Not scheduled",
            ),
        ),
    ],
)
@freeze_time("2026-12-01T10:00:00+00:00")
def test_termination_ticket_has_scenario_and_dates(
    config,
    terminate_context_factory,
    mock_ticket_manager,
    mpt_client,
    scenario,
    end_date,
    expected_lines,
):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.CREATE_TERMINATION_TICKET
    )
    context.termination_scenario = scenario
    context.termination_effective_date = end_date
    step = CRMTicketTermination(config)

    step.process(mpt_client, context)  # act

    summary = _summary(mock_ticket_manager)
    assert all(line in summary for line in (TERMINATION_SCENARIO_TEXTS[scenario], *expected_lines))
    assert get_crm_terminate_order_ticket_id(context.order) == "CS-0001"


def test_termination_ticket_skips_existing_ticket(config, terminate_context_factory):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.CREATE_TERMINATION_TICKET,
        crm_terminate_order_ticket_id="CS-1",
    )
    context.termination_scenario = TerminationScenario.CUSTOMER_WITHDRAWAL
    step = CRMTicketTermination(config)

    with pytest.raises(AlreadyProcessedStepError):
        step.pre_step(context)

    assert get_termination_phase(context.order) == TerminationPhaseEnum.WAIT_CLEANUP_DATE


def test_termination_ticket_post_step_moves_to_wait(
    config, terminate_context_factory, mock_update_order, mpt_client
):
    context = terminate_context_factory(
        termination_phase=TerminationPhaseEnum.CREATE_TERMINATION_TICKET
    )
    step = CRMTicketTermination(config)

    step.post_step(mpt_client, context)  # act

    assert get_termination_phase(context.order) == TerminationPhaseEnum.WAIT_CLEANUP_DATE
