"""CRM Ticket Templates for the scenario-based termination."""

from types import MappingProxyType

from swo_aws_extension.constants import TerminationScenario
from swo_aws_extension.flows.steps.crm_tickets.templates.models import CRMTicketTemplate

TERMINATION_SCENARIO_TEXTS = MappingProxyType({
    TerminationScenario.FIXED_COMMITMENT: (
        "The customer has a 1 year commitment. The billing transfer ends after MCoE"
        " releases the commitment."
    ),
    TerminationScenario.NO_COMMITMENT: (
        "The customer has no commitment. The Marketplace Platform scheduled the withdrawal"
        " of the billing transfer at the end of the month."
    ),
    TerminationScenario.NOTICE_PERIOD_SIGNED: (
        "The customer signed the 90 days minimum notice period. The Marketplace Platform"
        " scheduled the withdrawal of the billing transfer at the end of the month in which"
        " the notice period ends."
    ),
    TerminationScenario.NOTICE_PERIOD_NOT_SIGNED: (
        "The customer did not sign the 90 days minimum notice period. The Marketplace"
        " Platform scheduled the withdrawal of the billing transfer at the end of the month."
    ),
    TerminationScenario.CUSTOMER_WITHDRAWAL: (
        "The customer scheduled the withdrawal of the billing transfer in the AWS console."
        " The Marketplace Platform did not change it."
    ),
    TerminationScenario.NO_ACTIVE_TRANSFER: (
        "The billing transfer is not active. The Marketplace Platform did not schedule a"
        " withdrawal."
    ),
})

TERMINATION_TEMPLATE = CRMTicketTemplate(
    title="AWS - Action Required : Agreement Termination",
    additional_info="AWS - Customer wants to terminate their current active AWS agreement",
    summary=(
        "Dear MCoE Team,<br><br>"
        "A notification has been generated on the Marketplace Platform for termination of an AWS"
        " account.<br><br>"
        "{scenario_text}<br><br>"
        "<b>Termination Details:</b><br>"
        "<ul>"
        "<li><b>Withdrawal date:</b> {withdrawal_date}</li>"
        "<li><b>Billing transfer end date:</b> {end_date}</li>"
        "<li><b>Cleanup date:</b> {cleanup_date}</li>"
        "</ul>"
        "<b>Order Details:</b><br>"
        "<ul>"
        "<li><b>Customer:</b> {customer_name}</li>"
        "<li><b>Buyer:</b> {buyer_id}</li>"
        "<li><b>SCU:</b> {buyer_external_id}</li>"
        "<li><b>Seller Country:</b> {seller_country}</li>"
        "<li><b>PMA:</b> {pm_account_id}</li>"
        "<li><b>Order:</b> {order_id}</li>"
        "<li><b>MasterPayerId:</b> {master_payer_id}</li>"
        "</ul>"
        "<b>Technical Point of Contact:</b><br>"
        "<ul>"
        "<li><b>Name:</b> {technical_contact_name}</li>"
        "<li><b>Email:</b> {technical_contact_email}</li>"
        "<li><b>Phone:</b> {technical_contact_phone}</li>"
        "</ul>"
        "On the cleanup date the Marketplace Platform removes the customer scripts, the"
        " Partner Central relationship and the billing group."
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
        " Platform. The customer has an accepted 1 year commitment in AWS Partner Central.<br><br>"
        "Please remove the 1 year commitment of this customer in AWS Partner Central. The"
        " Marketplace Platform checks the commitment and schedules the withdrawal of the"
        " billing transfer after the removal.<br><br>"
        "<b>Order Details:</b><br>"
        "<ul>"
        "<li><b>Customer:</b> {customer_name}</li>"
        "<li><b>Buyer:</b> {buyer_id}</li>"
        "<li><b>SCU:</b> {buyer_external_id}</li>"
        "<li><b>PMA:</b> {pm_account_id}</li>"
        "<li><b>Order:</b> {order_id}</li>"
        "<li><b>MasterPayerId:</b> {master_payer_id}</li>"
        "<li><b>Partner Central relationship:</b> {relationship_id}</li>"
        "</ul>"
        "<br>Thank you for your attention and taking all necessary steps!<br><br>"
        "Best Regards,<br>"
        "Marketplace Platform Team"
    ),
)
