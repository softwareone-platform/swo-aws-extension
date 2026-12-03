import datetime as dt
import logging
from dataclasses import replace
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.constants import TerminationScenarioEnum
from swo_aws_extension.flows.order import PurchaseContext
from swo_aws_extension.flows.steps.crm_tickets.base import BaseCRMTicketStep
from swo_aws_extension.flows.steps.crm_tickets.templates.terminate_order import (
    ORDER_TERMINATION_TEMPLATE,
    SCENARIO_NOT_AVAILABLE_TEXT,
    TERMINATION_SCENARIO_TEXTS,
    WITHDRAWAL_BY_ORDER_TEXT,
    WITHDRAWAL_NOT_BY_ORDER_TEXT,
)
from swo_aws_extension.flows.steps.crm_tickets.ticket_manager import TicketManager
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.parameters import (
    get_channel_handshake_approval_status,
    get_crm_terminate_order_ticket_id,
    get_formatted_relationship_end_date,
    get_formatted_supplementary_services,
    get_formatted_technical_contact,
    get_mpa_account_id,
    get_support_type,
    set_crm_terminate_order_ticket_id,
)

logger = logging.getLogger(__name__)

NOT_AVAILABLE = "Not available"
WITHDRAWAL_BY_ORDER_SCENARIOS = frozenset((
    TerminationScenarioEnum.NOTICE_PERIOD,
    TerminationScenarioEnum.NO_COMMITMENT,
))


def get_withdrawal_text(scenario: str | None) -> str:
    """Return the withdrawal text of the COB ticket for the scenario."""
    if scenario in WITHDRAWAL_BY_ORDER_SCENARIOS:
        # The withdraw step and this step run in the same run, so now is the withdrawal date.
        withdrawal_date = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M:%S")
        return WITHDRAWAL_BY_ORDER_TEXT.format(withdrawal_date=withdrawal_date)
    if scenario == TerminationScenarioEnum.END_DATE_ALREADY_SCHEDULED:
        return WITHDRAWAL_NOT_BY_ORDER_TEXT
    return NOT_AVAILABLE


class CRMTicketTerminateOrder(BaseCRMTicketStep):
    """Creates the COB termination ticket, unless `crmTerminateOrderTicketId` holds one."""

    ticket_name = "Terminate Order"
    template = ORDER_TERMINATION_TEMPLATE

    @override
    def pre_step(self, context: PurchaseContext) -> None:
        """Skip the step when the ticket exists or the order has no relationship end date."""
        ticket_id = get_crm_terminate_order_ticket_id(context.order)
        if ticket_id:
            raise SkipStepError(
                f"{context.order_id} - Next - CRM Terminate Order Ticket {ticket_id} is already"
                f" created, skipping step"
            )
        # Without an end date the transfer is not accepted and the order goes to the cleanup.
        if not get_formatted_relationship_end_date(context.order):
            raise SkipStepError(
                f"{context.order_id} - Next - The order has no relationship end date, skipping"
                f" the COB termination ticket"
            )

    @override
    def process(self, client: MPTClient, context: PurchaseContext) -> None:
        """Create the COB ticket and store its ID on the order at once."""
        super().process(client, context)
        ticket_id = get_crm_terminate_order_ticket_id(context.order)
        try:
            # The base hook saves the order, so a later failure cannot lose the ticket ID.
            BaseCRMTicketStep.post_step(self, client, context)
        except MPTError as error:
            logger.exception(
                "%s - Failed to store COB termination ticket %s", context.order_id, ticket_id
            )
            raise UnexpectedStopError(
                "COB termination ticket not stored",
                f"{context.order_id} - COB termination ticket {ticket_id} was created but not"
                f" stored in crmTerminateOrderTicketId: {error}. Store it before the next run,"
                f" which otherwise creates a second ticket.",
            ) from error

    @override
    def post_step(self, client: MPTClient, context: PurchaseContext) -> None:
        """Save nothing: the process already stored the ticket ID."""

    @override
    def _build_ticket_manager(self) -> TicketManager:
        return TicketManager(
            config=self._config,
            ticket_name=self.ticket_name,
            template=replace(self.template, title=self._config.crm_cob_ticket_title),
            service_type=self._config.crm_cob_service_type,
            sub_service=self._config.crm_cob_sub_service,
        )

    @override
    def _build_summary(self, context: PurchaseContext) -> str:
        contact = get_formatted_technical_contact(context.order)
        scenario_text = TERMINATION_SCENARIO_TEXTS.get(
            context.termination_scenario, SCENARIO_NOT_AVAILABLE_TEXT
        )
        return self.template.summary.format(
            scenario_text=scenario_text,
            withdrawal_text=get_withdrawal_text(context.termination_scenario),
            end_date=get_formatted_relationship_end_date(context.order) or NOT_AVAILABLE,
            customer_name=context.buyer.get("name"),
            buyer_id=context.buyer.get("id"),
            buyer_external_id=context.buyer.get("externalIds", {}).get("erpCustomer", ""),
            seller_country=context.seller.get("address", {}).get("country", ""),
            pm_account_id=context.pm_account_id,
            agreement_id=(context.agreement or {}).get("id"),
            order_id=context.order_id,
            master_payer_id=get_mpa_account_id(context.order),
            technical_contact_name=contact["name"],
            technical_contact_email=contact["email"],
            technical_contact_phone=contact["phone"],
            support_type=get_support_type(context.order),
            supplementary_services=get_formatted_supplementary_services(context.order),
            handshake_approved=get_channel_handshake_approval_status(context.order).capitalize(),
        )

    @override
    def _handle_missing_ticket_id(self, context: PurchaseContext) -> None:
        raise UnexpectedStopError(
            "COB termination ticket not created",
            f"{context.order_id} - ServiceNow returned no ID for the COB termination ticket.",
        )

    @override
    def _set_ticket_id(self, order: dict, ticket_id: str) -> dict:
        return set_crm_terminate_order_ticket_id(order, ticket_id)
