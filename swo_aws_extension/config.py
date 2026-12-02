import os
from pathlib import Path

from django.conf import settings

from swo_aws_extension.constants import CRM_SERVICE_TYPE, CRM_SUB_SERVICE

DEFAULT_PLS_CHARGE_PERCENTAGE = 5.0
DEFAULT_CRM_COB_TICKET_TITLE = "AWS - Action Required : Agreement Termination"


class Config:
    """AWS extension configuration."""

    def __init__(self):
        self.setup_azure_env()

    def get_file_contents(self, file_path: str) -> str:
        """Get the contents of a file."""
        path = self._patch_path(file_path)
        if not path.exists():
            raise FileNotFoundError(path)

        return path.read_text(encoding="utf-8")

    def setup_azure_env(self):
        """Setup azure env."""
        password = os.environ.get("AZURE_CLIENT_CERTIFICATE_PASSWORD", None)
        password_path = os.environ.get("AZURE_CLIENT_PASSWORD_PATH", None)
        if not password and password_path:
            os.environ["AZURE_CLIENT_CERTIFICATE_PASSWORD"] = self.get_file_contents(password_path)

    @property
    def ccp_client_id(self) -> str:
        """CCP client id."""
        return settings.EXTENSION_CONFIG["CCP_CLIENT_ID"]

    @property
    def aws_openid_scope(self) -> str:
        """CCP aws openid scope."""
        return settings.EXTENSION_CONFIG["AWS_OPENID_SCOPE"]

    @property
    def ccp_oauth_url(self) -> str:
        """CCP oauth url."""
        return settings.EXTENSION_CONFIG["CCP_OAUTH_URL"]

    @property
    def ccp_scope(self):
        """CCP scope."""
        return settings.EXTENSION_CONFIG["CCP_SCOPE"]

    @property
    def ccp_key_vault_secret_name(self):
        """CCP keyvault secret name."""
        return settings.EXTENSION_CONFIG["CCP_KEY_VAULT_SECRET_NAME"]

    @property
    def ccp_api_base_url(self) -> str:
        """The base URL for the CCP API."""
        return settings.EXTENSION_CONFIG["CCP_API_BASE_URL"]

    @property
    def ccp_oauth_credentials_scope(self) -> str:
        """The scope for the CCP OAuth."""
        return settings.EXTENSION_CONFIG["CCP_OAUTH_CREDENTIALS_SCOPE"]

    @property
    def apn_role_name(self) -> str:
        """The APN role name."""
        return settings.EXTENSION_CONFIG["APN_ROLE_NAME"]

    @property
    def apn_account_id(self) -> str:
        """The APN account ID."""
        return settings.EXTENSION_CONFIG["APN_ACCOUNT_ID"]

    @property
    def management_role_name(self) -> str:
        """The Management role name."""
        return settings.EXTENSION_CONFIG.get("MANAGEMENT_ROLE")

    @property
    def billing_role_name(self) -> str:
        """The Billing role name."""
        return settings.EXTENSION_CONFIG.get("BILLING_ROLE")

    @property
    def querying_timeout_days(self) -> int:
        """The timeout for channel handshake in days."""
        return int(settings.EXTENSION_CONFIG["QUERYING_TIMEOUT_DAYS"])

    @property
    def customer_roles_querying_timeout_days(self) -> int:
        """The timeout for customer roles querying in days."""
        return int(settings.EXTENSION_CONFIG["CUSTOMER_ROLES_QUERYING_TIMEOUT_DAYS"])

    @property
    def cloud_orchestrator_api_base_url(self) -> str:
        """The base URL for the Cloud Orchestrator API."""
        return settings.EXTENSION_CONFIG["CLOUD_ORCHESTRATOR_API_BASE_URL"]

    @property
    def crm_api_base_url(self) -> str:
        """The base URL for the CRM API."""
        return settings.EXTENSION_CONFIG["CRM_API_BASE_URL"]

    @property
    def crm_oauth_url(self) -> str:
        """The OAuth URL for the CRM API."""
        return settings.EXTENSION_CONFIG["CRM_OAUTH_URL"]

    @property
    def crm_client_id(self) -> str:
        """The client ID for the CRM API."""
        return settings.EXTENSION_CONFIG["CRM_CLIENT_ID"]

    @property
    def crm_client_secret(self) -> str:
        """The client secret for the CRM API."""
        return settings.EXTENSION_CONFIG["CRM_CLIENT_SECRET"]

    @property
    def crm_audience(self) -> str:
        """The audience for the CRM API."""
        return settings.EXTENSION_CONFIG["CRM_AUDIENCE"]

    @property
    def crm_cob_ticket_title(self) -> str:
        """The title of the COB termination ticket, which ServiceNow MAY use for routing."""
        return settings.EXTENSION_CONFIG.get("CRM_COB_TICKET_TITLE") or DEFAULT_CRM_COB_TICKET_TITLE

    @property
    def crm_cob_service_type(self) -> str:
        """The ServiceNow service type of the COB termination ticket."""
        return settings.EXTENSION_CONFIG.get("CRM_COB_SERVICE_TYPE") or CRM_SERVICE_TYPE

    @property
    def crm_cob_sub_service(self) -> str:
        """The ServiceNow sub service of the COB termination ticket."""
        return settings.EXTENSION_CONFIG.get("CRM_COB_SUB_SERVICE") or CRM_SUB_SERVICE

    @property
    def cco_api_base_url(self) -> str:
        """The base URL for the CCO API."""
        return settings.EXTENSION_CONFIG["CCO_API_BASE_URL"]

    @property
    def cco_oauth_url(self) -> str:
        """The OAuth URL for the CCO API."""
        return settings.EXTENSION_CONFIG["CCO_OAUTH_URL"]

    @property
    def cco_client_id(self) -> str:
        """The client ID for the CCO API."""
        return settings.EXTENSION_CONFIG["CCO_CLIENT_ID"]

    @property
    def cco_client_secret(self) -> str:
        """The client secret for the CCO API."""
        return settings.EXTENSION_CONFIG["CCO_CLIENT_SECRET"]

    @property
    def cco_audience(self) -> str:
        """The audience for the CCO API."""
        return settings.EXTENSION_CONFIG["CCO_AUDIENCE"]

    @property
    def cco_manufacturer_code(self) -> str:
        """The manufacturer code used for CCO contract creation."""
        return settings.EXTENSION_CONFIG["CCO_MANUFACTURER_CODE"]

    @property
    def svc_provisioning_api_base_url(self) -> str:
        """The base URL for the Service Provisioning API."""
        return settings.EXTENSION_CONFIG["SVC_PROVISIONING_API_BASE_URL"]

    @property
    def svc_provisioning_oauth_url(self) -> str:
        """The OAuth URL for the Service Provisioning API."""
        return settings.EXTENSION_CONFIG["SVC_PROVISIONING_OAUTH_URL"]

    @property
    def svc_provisioning_client_id(self) -> str:
        """The client ID for the Service Provisioning API."""
        return settings.EXTENSION_CONFIG["SVC_PROVISIONING_CLIENT_ID"]

    @property
    def svc_provisioning_client_secret(self) -> str:
        """The client secret for the Service Provisioning API."""
        return settings.EXTENSION_CONFIG["SVC_PROVISIONING_CLIENT_SECRET"]

    @property
    def svc_provisioning_audience(self) -> str:
        """The audience for the Service Provisioning API."""
        return settings.EXTENSION_CONFIG["SVC_PROVISIONING_AUDIENCE"]

    @property
    def aws_ses_access_key(self) -> str:
        """The AWS SES access key."""
        return settings.EXTENSION_CONFIG["AWS_SES_CREDENTIALS"].split(":")[0]

    @property
    def aws_ses_secret_key(self) -> str:
        """The AWS SES secret key."""
        return settings.EXTENSION_CONFIG["AWS_SES_CREDENTIALS"].split(":")[1]

    @property
    def aws_ses_region(self) -> str:
        """The AWS SES region."""
        return settings.EXTENSION_CONFIG["AWS_SES_REGION"]

    @property
    def email_notifications_enabled(self) -> bool:
        """Check if email notifications are enabled."""
        return bool(int(settings.EXTENSION_CONFIG.get("EMAIL_NOTIFICATIONS_ENABLED", 0)))

    @property
    def email_notifications_sender(self) -> str:
        """The email notifications sender."""
        return settings.EXTENSION_CONFIG["EMAIL_NOTIFICATIONS_SENDER"]

    @property
    def deploy_services_feature_recipients(self) -> list[str]:
        """The deploy services feature recipients."""
        recipients = settings.EXTENSION_CONFIG.get("DEPLOY_SERVICES_FEATURE_RECIPIENTS", "")
        return [email.strip() for email in recipients.split(",") if email.strip()]

    @property
    def azure_storage_connection_string(self) -> str:
        """The Azure Storage account connection string."""
        return settings.EXTENSION_CONFIG["AZURE_STORAGE_CONNECTION_STRING"]

    @property
    def azure_storage_container(self) -> str:
        """The Azure Storage Blob container name for reports."""
        return settings.EXTENSION_CONFIG["AZURE_STORAGE_CONTAINER"]

    @property
    def report_invitations_folder(self) -> str:
        """The folder name in Azure Storage Blob container for invitations reports."""
        return settings.EXTENSION_CONFIG["REPORT_INVITATIONS_FOLDER"]

    @property
    def report_billing_folder(self) -> str:
        """The folder name in Azure Storage Blob container for billing reports."""
        return settings.EXTENSION_CONFIG["REPORT_BILLING_FOLDER"]

    @property
    def azure_storage_sas_expiry_days(self) -> int:
        """The Azure Storage SAS expiry days."""
        return int(settings.EXTENSION_CONFIG["AZURE_STORAGE_SAS_EXPIRY_DAYS"])

    @property
    def confluence_base_url(self) -> str:
        """The Confluence base URL."""
        return settings.EXTENSION_CONFIG["CONFLUENCE_BASE_URL"]

    @property
    def confluence_user(self) -> str:
        """The Confluence user."""
        return settings.EXTENSION_CONFIG["CONFLUENCE_USER"]

    @property
    def confluence_token(self) -> str:
        """The Confluence API token."""
        return settings.EXTENSION_CONFIG["CONFLUENCE_TOKEN"]

    @property
    def pending_orders_information_report_page_id(self) -> str:
        """The Confluence page ID for pending orders information report."""
        return settings.EXTENSION_CONFIG["PENDING_ORDERS_INFORMATION_REPORT_PAGE_ID"]

    @property
    def mpt_portal_base_url(self) -> str:
        """The base URL for the MPT Portal."""
        return settings.MPT_PORTAL_BASE_URL

    @property
    def pls_charge_percentage(self) -> float:
        """The PLS charge percentage (defaults to 5.0)."""
        return float(
            settings.EXTENSION_CONFIG.get("PLS_CHARGE_PERCENTAGE", DEFAULT_PLS_CHARGE_PERCENTAGE),
        )

    def _patch_path(self, file_path):
        """Fixes relative paths to be from the project root."""
        path = Path(file_path)
        if not path.is_absolute():  # pragma: no cover
            project_root = Path(__file__).resolve().parent.parent
            path = (project_root / path).resolve()
        return path


_CONFIG = None


def get_config() -> Config:
    """Get configuration."""
    global _CONFIG  # ruff:ignore[global-statement]  # noqa: WPS420
    if not _CONFIG:
        _CONFIG = Config()
    return _CONFIG
