"""CRM Ticket Template for Customer Roles Removed."""

from swo_aws_extension.flows.steps.crm_tickets.templates.models import CRMTicketTemplate

ROLES_REMOVED_PLES_PARAGRAPH = (
    "This customer is on SWO Enterprise Support (PLES), where the roles are mandatory. "
    "We have emailed the customer's technical contact asking them to fix it.<br><br>"
)

ROLES_REMOVED_TEMPLATE = CRMTicketTemplate(
    title="AWS - Action Required: Customer roles removed",
    additional_info="AWS - Customer removed the SWO service roles",
    summary=(
        "Dear MCoE Team,<br><br>"
        "Our daily check found that this customer has removed the SWO service roles from their "
        "AWS account.<br><br>"
        "Please check whether there is a problem and whether Essentials 4.0 is still "
        "deployed.<br><br>"
        "{ples_paragraph}"
        "<b>Customer Details:</b><br>"
        "<ul>"
        "<li><b>Customer:</b> {customer_name}</li>"
        "<li><b>Agreement:</b> {agreement_id}</li>"
        "<li><b>Customer number (SCU):</b> {buyer_external_id}</li>"
        "<li><b>Country:</b> {seller_country}</li>"
        "<li><b>Customer AWS account (Master Payer ID):</b> {master_payer_id}</li>"
        "<li><b>Support type:</b> {support_type}</li>"
        "</ul>"
        "<b>Technical Contact:</b><br>"
        "<ul>"
        "<li><b>Name:</b> {technical_contact_name}</li>"
        "<li><b>Email:</b> {technical_contact_email}</li>"
        "<li><b>Phone:</b> {technical_contact_phone}</li>"
        "</ul>"
        "Best Regards,<br>"
        "Marketplace Platform Team"
    ),
)
