"""CRM Ticket Template for Order Termination."""

from types import MappingProxyType

from swo_aws_extension.constants import TerminationScenarioEnum
from swo_aws_extension.flows.steps.crm_tickets.templates.models import CRMTicketTemplate

TRANSFER_END_SCHEDULED_TEMPLATE = CRMTicketTemplate(
    title="AWS - Action Required : Agreement Termination",
    additional_info="AWS - Customer has scheduled the end of the AWS billing transfer",
    summary=(
        "Dear MCoE Team,<br><br>"
        "The customer has scheduled the end of the AWS responsibility transfer.<br><br>"
        "Termination date: <b>{end_date}</b><br><br>"
        "<b>Details:</b><br>"
        "<ul>"
        "<li><b>Agreement:</b> {agreement_id}</li>"
        "<li><b>MasterPayerId:</b> {master_payer_id}</li>"
        "<li><b>PMA:</b> {pma_account_id}</li>"
        "</ul>"
        "The agreement will be terminated after that date and AWS offboarding must be"
        " handled manually."
        "<br>Thank you for your attention and taking all necessary steps!<br><br>"
        "Best Regards,<br>"
        "Marketplace Platform Team"
    ),
)

TERMINATION_SCENARIO_TEXTS = MappingProxyType({
    TerminationScenarioEnum.NOTICE_PERIOD: (
        "The customer has an active minimum notice period. The billing transfer ends on the"
        " last day of the month in which the notice period ends."
    ),
    TerminationScenarioEnum.NO_COMMITMENT: (
        "The customer has no active commitment. The billing transfer ends on the last day of"
        " the month."
    ),
    TerminationScenarioEnum.END_DATE_ALREADY_SCHEDULED: (
        "The billing transfer already had an end date. The Marketplace Platform kept it."
    ),
})
SCENARIO_NOT_AVAILABLE_TEXT = "The Marketplace Platform scheduled the end date in an earlier run."
WITHDRAWAL_BY_ORDER_TEXT = "Requested by this order on {withdrawal_date}"
WITHDRAWAL_NOT_BY_ORDER_TEXT = (
    "Not requested by this order. The billing transfer already had an end date."
)

ORDER_TERMINATION_TEMPLATE = CRMTicketTemplate(
    title="AWS - Action Required : Agreement Termination",
    additional_info="AWS - Customer wants to terminate their current active AWS agreement",
    summary=(
        "Dear COB Team,<br><br>"
        "A notification has been generated on the Marketplace Platform for termination of an AWS"
        " account. The withdrawal of the AWS billing transfer is scheduled.<br><br>"
        "{scenario_text}<br><br>"
        "<b>Termination Details:</b><br>"
        "<ul>"
        "<li><b>Withdrawal:</b> {withdrawal_text}</li>"
        "<li><b>Billing transfer end date:</b> {end_date}</li>"
        "</ul>"
        "<b>Order Details:</b><br>"
        "<ul>"
        "<li><b>Customer:</b> {customer_name}</li>"
        "<li><b>Buyer:</b> {buyer_id}</li>"
        "<li><b>SCU:</b> {buyer_external_id}</li>"
        "<li><b>Seller Country:</b> {seller_country}</li>"
        "<li><b>PMA:</b> {pm_account_id}</li>"
        "<li><b>Agreement:</b> {agreement_id}</li>"
        "<li><b>Order:</b> {order_id}</li>"
        "<li><b>MasterPayerId:</b> {master_payer_id}</li>"
        "<li><b>Handshake Approved:</b> {handshake_approved}</li>"
        "</ul>"
        "<b>Technical Point of Contact:</b><br>"
        "<ul>"
        "<li><b>Name:</b> {technical_contact_name}</li>"
        "<li><b>Email:</b> {technical_contact_email}</li>"
        "<li><b>Phone:</b> {technical_contact_phone}</li>"
        "</ul>"
        "<b>Support Information:</b><br>"
        "<ul>"
        "<li><b>Support Type:</b> {support_type}</li>"
        "</ul>"
        "<b>Additional Services:</b><br>"
        "<ul>"
        "<li><b>SWO Additional Services:</b> {supplementary_services}</li>"
        "</ul>"
        "After the billing transfer end date the Marketplace Platform removes the customer"
        " scripts, the Partner Central relationship and the billing group."
        "<br>Thank you for your attention and taking all necessary steps!<br><br>"
        "Best Regards,<br>"
        "Marketplace Platform Team"
    ),
)

COMMITMENT_REMOVAL_TEMPLATE = CRMTicketTemplate(
    title="AWS - Action Required : Remove 1 year commitment",
    additional_info="AWS - Customer with a 1 year commitment wants to terminate their agreement",
    summary=(
        "Dear MCoE Team,<br><br>"
        "The customer requested the termination of their AWS agreement on the Marketplace"
        " Platform. The customer has an active 1 year commitment in AWS Partner Central.<br><br>"
        "Please send the customer the withdraw relationship handshake. The Marketplace"
        " Platform checks the handshakes on every run. It schedules the withdrawal of the"
        " billing transfer once the 1 year commitment is no longer active.<br><br>"
        "Commitment end date: <b>{commitment_end_date}</b><br><br>"
        "<b>Details:</b><br>"
        "<ul>"
        "<li><b>Customer:</b> {customer_name}</li>"
        "<li><b>SCU:</b> {buyer_external_id}</li>"
        "<li><b>Agreement:</b> {agreement_id}</li>"
        "<li><b>Order:</b> {order_id}</li>"
        "<li><b>MasterPayerId:</b> {master_payer_id}</li>"
        "<li><b>PMA:</b> {pm_account_id}</li>"
        "<li><b>Partner Central relationship:</b> {relationship_id}</li>"
        "<li><b>Channel handshake:</b> {handshake_id}</li>"
        "</ul>"
        "Thank you for your attention and taking all necessary steps!<br><br>"
        "Best Regards,<br>"
        "Marketplace Platform Team"
    ),
)
