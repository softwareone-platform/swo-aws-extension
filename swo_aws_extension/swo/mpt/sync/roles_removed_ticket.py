from swo_aws_extension.constants import SupportTypesEnum
from swo_aws_extension.flows.steps.crm_tickets.templates.roles_removed import (
    ROLES_REMOVED_PLES_PARAGRAPH,
    ROLES_REMOVED_TEMPLATE,
)
from swo_aws_extension.logger import get_logger
from swo_aws_extension.parameters import (
    get_formatted_technical_contact,
    get_support_type,
)
from swo_aws_extension.swo.crm_service.client import ServiceRequest, get_service_client
from swo_aws_extension.swo.mpt.sync.base import AgreementType
from swo_aws_extension.swo.notifications.templates.roles_not_deployed import (
    ROLES_NOT_DEPLOYED_TEMPLATE,
)

logger = get_logger(__name__)


def build_ticket_request(agreement: AgreementType) -> ServiceRequest:
    """Build the MCoE ticket that notifies the customer roles are not deployed."""
    buyer = agreement.get("buyer") or {}
    seller = agreement.get("seller") or {}
    support_type = get_support_type(agreement)
    contact = get_formatted_technical_contact(agreement)
    summary = ROLES_REMOVED_TEMPLATE.summary.format(
        ples_paragraph=(
            ROLES_REMOVED_PLES_PARAGRAPH
            if support_type == SupportTypesEnum.PARTNER_LED_SUPPORT
            else ""
        ),
        customer_name=buyer.get("name", ""),
        agreement_id=agreement["id"],
        buyer_external_id=buyer.get("externalIds", {}).get("erpCustomer", ""),
        seller_country=(seller.get("address") or {}).get("country", ""),
        master_payer_id=agreement.get("externalIds", {}).get("vendor", ""),
        support_type=support_type,
        technical_contact_name=contact["name"],
        technical_contact_email=contact["email"],
        technical_contact_phone=contact["phone"],
    )
    return ServiceRequest(
        additional_info=ROLES_REMOVED_TEMPLATE.additional_info,
        summary=summary,
        title=ROLES_REMOVED_TEMPLATE.title,
    )


def create_ticket(agreement: AgreementType) -> str:
    """
    Create the customer roles ticket for the MCoE team and return its id.

    Raises:
        CRMError: When the ticket cannot be created.
    """
    response = get_service_client().create_service_request(
        agreement["id"], build_ticket_request(agreement)
    )
    ticket_id = str(response.get("id"))
    logger.info("Customer roles ticket created: %s", ticket_id)
    return ticket_id


def build_email_body(agreement: AgreementType) -> str:
    """Build the email that asks the technical contact to deploy the customer roles."""
    return ROLES_NOT_DEPLOYED_TEMPLATE.body.format(
        technical_contact_name=get_formatted_technical_contact(agreement)["name"],
        master_payer_id=agreement.get("externalIds", {}).get("vendor", ""),
    )
