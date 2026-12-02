import logging

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order
from mpt_extension_sdk.mpt_http.wrap_http_error import MPTError

from swo_aws_extension.aws.models import ChannelHandshakeServicePeriod
from swo_aws_extension.config import Config
from swo_aws_extension.constants import FulfillmentParametersEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.crm_tickets.templates.terminate_order import (
    COMMITMENT_REMOVAL_TEMPLATE,
)
from swo_aws_extension.flows.steps.crm_tickets.ticket_manager import TicketManager
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.parameters import (
    get_crm_commitment_ticket_id,
    get_mpa_account_id,
    get_relationship_id,
    has_fulfillment_parameter,
    set_crm_commitment_ticket_id,
)

logger = logging.getLogger(__name__)

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def request_commitment_removal(
    client: MPTClient,
    config: Config,
    context: InitialAWSContext,
    service_period: ChannelHandshakeServicePeriod,
) -> None:
    """Create the MCoE commitment removal ticket once and store its ID on the order."""
    ticket_id = get_crm_commitment_ticket_id(context.order)
    if ticket_id:
        logger.info(
            "%s - Commitment removal ticket %s already created", context.order_id, ticket_id
        )
        return
    # Without the parameter the ID cannot be stored, and every run creates a new ticket.
    if not has_fulfillment_parameter(
        context.order, FulfillmentParametersEnum.CRM_COMMITMENT_TICKET_ID
    ):
        raise UnexpectedStopError(
            "Commitment removal ticket parameter missing",
            f"{context.order_id} - The order has no crmCommitmentTicketId parameter. Run the"
            f" termination parameters migration before the order creates the ticket.",
        )
    summary = COMMITMENT_REMOVAL_TEMPLATE.summary.format(
        commitment_end_date=service_period.end_date.strftime(DATE_FORMAT),
        customer_name=context.buyer.get("name"),
        buyer_external_id=context.buyer.get("externalIds", {}).get("erpCustomer", ""),
        agreement_id=context.agreement.get("id"),
        order_id=context.order_id,
        master_payer_id=get_mpa_account_id(context.order),
        pm_account_id=context.pm_account_id,
        relationship_id=get_relationship_id(context.order),
        handshake_id=service_period.handshake_id,
    )
    ticket_id = TicketManager(
        config=config,
        ticket_name="Commitment Removal",
        template=COMMITMENT_REMOVAL_TEMPLATE,
    ).create_new_ticket(context, summary)
    if not ticket_id:
        raise UnexpectedStopError(
            "Commitment removal ticket not created",
            f"{context.order_id} - ServiceNow returned no ID for the commitment removal ticket.",
        )
    context.order = set_crm_commitment_ticket_id(context.order, ticket_id)
    try:
        context.order = update_order(
            client, context.order_id, parameters=context.order["parameters"]
        )
    except MPTError as error:
        logger.exception(
            "%s - Failed to store commitment removal ticket %s", context.order_id, ticket_id
        )
        raise UnexpectedStopError(
            "Commitment removal ticket not stored",
            f"{context.order_id} - Commitment removal ticket {ticket_id} was created but not"
            f" stored in crmCommitmentTicketId: {error}. Store it before the next run, which"
            f" otherwise creates a second ticket.",
        ) from error
    logger.info("%s - Commitment removal ticket %s created", context.order_id, ticket_id)
