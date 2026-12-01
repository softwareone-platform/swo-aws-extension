"""CRM Ticket Template for Order Termination."""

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
