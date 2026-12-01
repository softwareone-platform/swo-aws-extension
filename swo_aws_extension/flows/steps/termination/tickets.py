import datetime as dt
from abc import ABC, abstractmethod
from typing import Any, override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.crm_tickets.base import BaseCRMTicketStep
from swo_aws_extension.flows.steps.crm_tickets.templates.termination import (
    COMMITMENT_REMOVAL_TEMPLATE,
    TERMINATION_SCENARIO_TEXTS,
    TERMINATION_TEMPLATE,
)
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError
from swo_aws_extension.flows.steps.termination.phase import (
    ALL_TERMINATION_SCENARIOS,
    advance_termination_phase,
    check_termination_phase,
)
from swo_aws_extension.parameters import (
    get_crm_removal_request_ticket_id,
    get_crm_terminate_order_ticket_id,
    get_formatted_technical_contact,
    get_mpa_account_id,
    get_relationship_id,
    set_crm_removal_request_ticket_id,
    set_crm_terminate_order_ticket_id,
    set_termination_phase,
)
from swo_aws_extension.utils import date_parser

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
NOT_SCHEDULED = "Not scheduled"


class TerminationTicketStep(BaseCRMTicketStep, ABC):
    """CRM ticket step that runs once in one termination phase for the scenarios of the step.

    The ticket goes to the CRM service settings of the existing tickets. The receiving queue
    of the termination tickets is still open (Q10).
    """

    phase: TerminationPhaseEnum
    next_phase: TerminationPhaseEnum
    scenarios: frozenset[TerminationScenario] = ALL_TERMINATION_SCENARIOS

    @override
    def pre_step(self, context: TerminateContext) -> None:
        check_termination_phase(context, self.phase, self.next_phase, self.scenarios)
        if self._get_ticket_id(context.order):
            context.order = set_termination_phase(context.order, self.next_phase)
            raise AlreadyProcessedStepError(
                f"{context.order_id} - Next - {self.ticket_name} ticket is already created,"
                f" moving to phase '{self.next_phase}'"
            )

    @override
    def post_step(self, client: MPTClient, context: TerminateContext) -> None:
        advance_termination_phase(client, context, self.next_phase)

    @abstractmethod
    def _get_ticket_id(self, order: dict) -> str | None:
        raise NotImplementedError


class CRMTicketRemovalRequest(TerminationTicketStep):
    """Creates the ticket that asks MCoE to remove the 1 year commitment."""

    ticket_name = "Commitment Removal Request"
    template = COMMITMENT_REMOVAL_TEMPLATE
    phase = TerminationPhaseEnum.REQUEST_COMMITMENT_REMOVAL
    next_phase = TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE
    scenarios = frozenset((TerminationScenario.FIXED_COMMITMENT,))

    @override
    def _build_summary(self, context: TerminateContext) -> str:
        return self.template.summary.format(
            relationship_id=get_relationship_id(context.order),
            **_get_order_details(context),
        )

    @override
    def _get_ticket_id(self, order: dict) -> str | None:
        return get_crm_removal_request_ticket_id(order)

    @override
    def _set_ticket_id(self, order: dict, ticket_id: str) -> dict:
        return set_crm_removal_request_ticket_id(order, ticket_id)


class CRMTicketTermination(TerminationTicketStep):
    """Creates the termination ticket with the scenario, the withdrawal and the end dates."""

    ticket_name = "Termination"
    template = TERMINATION_TEMPLATE
    phase = TerminationPhaseEnum.CREATE_TERMINATION_TICKET
    next_phase = TerminationPhaseEnum.WAIT_CLEANUP_DATE

    @override
    def _build_summary(self, context: TerminateContext) -> str:
        end_date = context.termination_effective_date
        return self.template.summary.format(
            scenario_text=TERMINATION_SCENARIO_TEXTS[context.termination_scenario],
            withdrawal_date=_get_withdrawal_date(context.termination_scenario),
            end_date=end_date.strftime(DATE_FORMAT) if end_date else NOT_SCHEDULED,
            cleanup_date=(
                date_parser.start_of_day(end_date).strftime(DATE_FORMAT)
                if end_date
                else NOT_SCHEDULED
            ),
            **_get_order_details(context),
        )

    @override
    def _get_ticket_id(self, order: dict) -> str | None:
        return get_crm_terminate_order_ticket_id(order)

    @override
    def _set_ticket_id(self, order: dict, ticket_id: str) -> dict:
        return set_crm_terminate_order_ticket_id(order, ticket_id)


def _get_withdrawal_date(scenario: TerminationScenario | None) -> str:
    if scenario == TerminationScenario.CUSTOMER_WITHDRAWAL:
        return "Scheduled by the customer in AWS"
    if scenario == TerminationScenario.NO_ACTIVE_TRANSFER:
        return NOT_SCHEDULED
    return dt.datetime.now(dt.UTC).strftime(DATE_FORMAT)


def _get_order_details(context: TerminateContext) -> dict[str, Any]:
    contact = get_formatted_technical_contact(context.order)
    return {
        "customer_name": context.buyer.get("name"),
        "buyer_id": context.buyer.get("id"),
        "buyer_external_id": context.buyer.get("externalIds", {}).get("erpCustomer", ""),
        "seller_country": context.seller.get("address", {}).get("country", ""),
        "pm_account_id": context.pm_account_id,
        "order_id": context.order_id,
        "master_payer_id": get_mpa_account_id(context.order),
        "technical_contact_name": contact["name"],
        "technical_contact_email": contact["email"],
        "technical_contact_phone": contact["phone"],
    }
