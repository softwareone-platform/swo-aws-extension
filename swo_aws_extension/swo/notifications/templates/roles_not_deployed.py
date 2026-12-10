"""Email Template for customer roles not deployed notification."""

from swo_aws_extension.swo.notifications.templates.models import EmailNotificationTemplate

ROLES_NOT_DEPLOYED_TEMPLATE = EmailNotificationTemplate(
    subject="Action required: AWS service roles not deployed",
    body=(
        "Dear {technical_contact_name},<br><br>"
        "You are on SWO Enterprise Support without roles deployed. Please fix this as a "
        "mandatory requirement for SWO Enterprise Support.<br><br>"
        "AWS account: {master_payer_id}<br><br>"
        "If you need help, please contact your SoftwareOne representative.<br><br>"
        "Best Regards,<br>"
        "SoftwareOne"
    ),
)
