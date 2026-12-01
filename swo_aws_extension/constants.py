from decimal import Decimal
from enum import IntEnum, StrEnum

MPT_DATE_TIME_FORMAT = "%Y-%m-%dT%H:%M:00Z"

ACCESS_TOKEN_NOT_FOUND_IN_RESPONSE = "Access token not found in the response"  # ruff:ignore[hardcoded-password-string]
CCP_SECRET_NOT_FOUND_IN_KEY_VAULT = "CCP secret not found in key vault"  # ruff:ignore[hardcoded-password-string]
FAILED_TO_GET_SECRET = "Failed to get secret"  # ruff:ignore[hardcoded-password-string]
FAILED_TO_SAVE_SECRET_TO_KEY_VAULT = "Failed to save secret to key vault"  # ruff:ignore[hardcoded-password-string]

CRM_EXTERNAL_EMAIL = "marketplace@softwareone.com"
CRM_EXTERNAL_USERNAME = "mpt@marketplace.com"
CRM_SERVICE_TYPE = "MarketPlaceServiceActivation"
CRM_GLOBAL_EXT_USER_ID = "globalacademicExtUserId"
CRM_REQUESTER = "Supplier.Portal"
CRM_SUB_SERVICE = "Pre-sales support"

BASIC_PRICING_PLAN_ARN = "arn:aws:billingconductor::aws:pricingplan/BasicPricingPlan"

CRM_TICKET_RESOLVED_STATE = "Resolved"
MONTHS_PER_YEAR = 12

CHANNEL_HANDSHAKE_MINIMUM_NOTICE_DAYS = 90

# Support plan requested in the Partner Central relationship of partner-led support (PLS)
# migration orders. The SoftwareOne PLS partnership with AWS is built with the Technical
# Account Manager located in Brazil (Partner Central expects the AWS region code of the TAM
# location, not the country name).
PLS_SUPPORT_PLAN_COVERAGE = "ENTIRE_ORGANIZATION"
PLS_SUPPORT_PLAN_TAM_LOCATION = "sa-east-1"

AWS_MARKETPLACE = "AWS Marketplace"


class AgreementStatusEnum(StrEnum):
    """Agreement status enum."""

    ACTIVE = "Active"
    UPDATING = "Updating"
    PROVISIONING = "Provisioning"
    TERMINATED = "Terminated"


class SubscriptionStatus(StrEnum):
    """MPT subscription status."""

    ACTIVE = "Active"
    CONFIGURING = "Configuring"
    EXPIRED = "Expired"
    TERMINATED = "Terminated"
    UPDATING = "Updating"
    TERMINATING = "Terminating"


CLOSED_SUBSCRIPTION_STATUSES = frozenset((
    SubscriptionStatus.EXPIRED,
    SubscriptionStatus.TERMINATED,
    SubscriptionStatus.TERMINATING,
))


class ResponsibilityTransferStatus(StrEnum):
    """Responsibility transfer statuses."""

    REQUESTED = "REQUESTED"
    DECLINED = "DECLINED"
    CANCELED = "CANCELED"
    EXPIRED = "EXPIRED"
    ACCEPTED = "ACCEPTED"
    WITHDRAWN = "WITHDRAWN"


INVALID_RESPONSIBILITY_TRANSFER_STATUS = (
    ResponsibilityTransferStatus.DECLINED,
    ResponsibilityTransferStatus.CANCELED,
    ResponsibilityTransferStatus.EXPIRED,
)


class AccountTypesEnum(StrEnum):
    """Order Account types enum."""

    NEW_AWS_ENVIRONMENT = "NewAccount"
    EXISTING_AWS_ENVIRONMENT = "ExistingAccount"


class PhasesEnum(StrEnum):
    """Order phases enum."""

    CREATE_NEW_AWS_ENVIRONMENT = "createAccount"
    CREATE_BILLING_TRANSFER_INVITATION = "createBillingTransferInvitation"
    CHECK_BILLING_TRANSFER_INVITATION = "checkBillingTransferInvitation"
    CONFIGURE_APN_PROGRAM = "configureApnProgram"
    CREATE_CHANNEL_HANDSHAKE = "createChannelHandshake"
    CHECK_CHANNEL_HANDSHAKE_STATUS = "checkChannelHandshakeStatus"
    CHECK_CUSTOMER_ROLES = "checkCustomerRoles"
    ONBOARD_SERVICES = "onboardServices"
    CHECK_ONBOARD_STATUS = "checkOnboardStatus"
    PROJECT_CREATION = "projectCreation"
    CREATE_SUBSCRIPTION = "createSubscription"
    COMPLETED = "completed"


class ParamPhasesEnum(StrEnum):
    """Parameter phases enum."""

    ORDERING = "ordering"
    FULFILLMENT = "fulfillment"


class OrderParametersEnum(StrEnum):
    """Ordering parameters external Ids."""

    SUPPORT_TYPE = "supportType"
    ACCOUNT_TYPE = "accountType"
    MASTER_PAYER_ACCOUNT_ID = "masterPayerID"
    CONTACT = "contact"
    ORDER_ACCOUNT_NAME = "orderAccountName"
    ORDER_ACCOUNT_EMAIL = "orderAccountEmail"
    SUPPLEMENTARY_SERVICES = "supplementaryServices"
    NEW_ACCOUNT_INSTRUCTIONS = "newAccountInstructions"
    TECHNICAL_CONTACT_INFO = "technicalContactInfo"
    CONNECT_AWS_BILLING_ACCOUNT = "connectAWSBillingAccount"
    IS_MIGRATION = "is_migration"


class FulfillmentParametersEnum(StrEnum):
    """Change parameters external Ids."""

    PHASE = "phase"
    RESPONSIBILITY_TRANSFER_ID = "responsibilityTransferId"
    CRM_ONBOARD_TICKET_ID = "crmOnboardTicketId"
    CRM_NEW_ACCOUNT_TICKET_ID = "crmNewAccountTicketId"
    CRM_CUSTOMER_ROLE_TICKET_ID = "crmCustomerRoleTicketId"
    CUSTOMER_ROLES_DEPLOYED = "customerRolesDeployed"
    BILLING_GROUP_ARN = "billingGroupArn"
    RELATIONSHIP_ID = "relationshipId"
    CHANNEL_HANDSHAKE_ID = "channelHandshakeId"
    CHANNEL_HANDSHAKE_APPROVED = "channelHandshakeApproved"
    CRM_PLS_TICKET_ID = "crmPLSTicketId"
    CRM_ORDER_FAILED_TICKET_ID = "crmOrderFailedTicketId"
    CRM_TERMINATE_ORDER_TICKET_ID = "crmTerminateOrderTicketId"
    PLS_DISCOUNT = "AWS BT PLS Discount"
    SUPPORT_DISCOUNT = "supportDiscount"
    SERVICE_DISCOUNT = "serviceDiscount"
    EXECUTION_ARN = "executionArn"
    FEATURE_VERSION_DEPLOYMENT_ERROR_NOTIFIED = "featureVersionDeploymentErrorNotified"
    CCO_CONTRACT_NUMBER = "ccoContractNumber"
    ERP_PROJECT_NO = "erpProjectNo"
    TERMINATION_DATE = "terminationDate"
    SPLIT_BILLING_POLICY = "splitBillingPolicy"
    RELATIONSHIP_END_DATE = "relationshipEndDate"
    SERVICE_DISCOUNT_TYPE = "serviceDiscountType"
    CRM_MIGRATION_TICKET_ID = "crmMigrationTicketId"
    PLS_CHARGE_PERCENTAGE = "plsChargePercentage"
    TERMINATION_SCENARIO = "terminationScenario"
    TERMINATION_PHASE = "terminationPhase"
    CRM_REMOVAL_REQUEST_TICKET_ID = "crmRemovalRequestTicketId"
    OFFBOARD_EXECUTION_ARN = "offboardExecutionArn"


class OrderProcessingTemplateEnum(StrEnum):
    """Order processing template enum."""

    NEW_ACCOUNT = "AWS Billing Transfer Order Confirmation and next steps - New AWS account"
    EXISTING_ACCOUNT = (
        "AWS Billing Transfer Order Confirmation and next steps - Existing AWS account"
    )
    TERMINATE = "AWS Billing Transfer Termination order received"
    MIGRATION = "AWS Migration - Order received"


class OrderQueryingTemplateEnum(StrEnum):
    """Order querying template enum."""

    TRANSFER_AWAITING_INVITATIONS = "AWS Billing transfer invitation pending"
    INVALID_ACCOUNT_ID = "Order querying template - invalid Account ID"
    NEW_ACCOUNT_CREATION = "AWS Billing Transfer New AWS account creation"
    WAITING_FOR_CUSTOMER_ROLES = "AWS Billing Transfer Waiting for roles deployment template"
    HANDSHAKE_AWAITING_ACCEPTANCE = "AWS Billing Transfer APN Channel Handshake pending acceptance"
    MIGRATION_TRANSFER_AWAITING_INVITATIONS = "AWS Migration - Billing transfer invitation pending"


class OrderCompletedTemplate(StrEnum):
    """Order completion templates."""

    PURCHASE = "AWS Billing Transfer - Order Completed"
    TERMINATION = "AWS Billing Transfer Termination order approved"
    TERMINATION_WITHOUT_HANDSHAKE = "AWS Billing Transfer Termination order approved - wt handshake"
    MIGRATION = "AWS Migration - Order completed"


class MptOrderStatus(StrEnum):
    """MPT order statuses."""

    DRAFT = "Draft"
    QUOTED = "Quoted"
    PROCESSING = "Processing"
    QUERYING = "Querying"
    COMPLETED = "Completed"
    FAILED = "Failed"
    DELETED = "Deleted"


class CustomerRolesDeployed(StrEnum):
    """Customer roles deployed status."""

    YES = "yes"  # noqa: WPS110
    NO_DEPLOYED = "no"


class SupportTypesEnum(StrEnum):
    """Support types enum."""

    PARTNER_LED_SUPPORT = "PartnerLedSupport"
    AWS_RESOLD_SUPPORT = "ResoldSupport"


class ChannelHandshakeStatusEnum(StrEnum):
    """Channel Handshake Status Enum."""

    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    CANCELED = "CANCELED"
    EXPIRED = "EXPIRED"


class TerminationScenario(StrEnum):
    """Termination scenarios of a master payer subscription."""

    FIXED_COMMITMENT = "fixedCommitment"
    NO_COMMITMENT = "noCommitment"
    NOTICE_PERIOD_SIGNED = "noticePeriodSigned"
    NOTICE_PERIOD_NOT_SIGNED = "noticePeriodNotSigned"
    CUSTOMER_WITHDRAWAL = "customerWithdrawal"
    NO_ACTIVE_TRANSFER = "noActiveTransfer"


class TerminationPhaseEnum(StrEnum):
    """Phases of the scenario-based termination pipeline, in order."""

    REQUEST_COMMITMENT_REMOVAL = "requestCommitmentRemoval"
    WAIT_COMMITMENT_RELEASE = "waitCommitmentRelease"
    SCHEDULE_WITHDRAWAL = "scheduleWithdrawal"
    CREATE_TERMINATION_TICKET = "createTerminationTicket"
    WAIT_CLEANUP_DATE = "waitCleanupDate"
    REMOVE_CUSTOMER_SCRIPTS = "removeCustomerScripts"
    REMOVE_PARTNER_CENTRAL_CUSTOMER = "removePartnerCentralCustomer"
    REMOVE_BILLING_GROUP = "removeBillingGroup"
    TERMINATE_LINKED_SUBSCRIPTIONS = "terminateLinkedSubscriptions"
    COMPLETE_ORDER = "completeOrder"


class ChannelHandshakeDeployed(StrEnum):
    """Channel Handshake deployed status."""

    YES = "yes"  # noqa: WPS110
    NO_DEPLOYED = "no"


class MigrationOrderEnum(StrEnum):
    """Values of the vendor-only migration ordering parameter."""

    YES = "yes"  # noqa: WPS110
    NO_MIGRATION = "no"


class ServicePeriodTypeEnum(StrEnum):
    """Channel handshake service period type enum."""

    FIXED_COMMITMENT_PERIOD = "FIXED_COMMITMENT_PERIOD"
    MINIMUM_NOTICE_PERIOD = "MINIMUM_NOTICE_PERIOD"


CUSTOMER_ROLES_NOT_DEPLOYED_MESSAGE = (
    "It seems there is an error with the configured SWO access. SWO roles have not "
    "been created yet. The SWO support team will contact you. Please move the order to "
    "'processing' status once the roles are created."
)


class ExpirationPeriodEnum(IntEnum):
    """Expiration period enum."""

    CURRENT_MONTH = 1
    NEXT_MONTH = 2


AWS_ITEMS_SKUS = ("AWS Usage",)
COMMAND_INVALID_BILLING_DATE = (
    "Invalid billing date. The billing date must be in the past. "
    "You can't generate the billing of the current month until the 5th."
)
COMMAND_INVALID_BILLING_DATE_FUTURE = "Invalid billing date. Future months are not allowed."

BILLING_JOURNAL_SUCCESS_TITLE = "AWS Billing Journal Synchronization Success"
BILLING_JOURNAL_ERROR_TITLE = "AWS Billing Journal Synchronization Error"
TERMINATED_AGREEMENT_BILLING_WINDOW_MONTHS = 6
BILLING_INVOICE_ATTACHMENT_WARNING_TITLE = "AWS Billing Invoice Attachment Warning"
BILLING_VALIDATION_WARNING_TITLE = "Billing Validation Summary"
COST_EXPLORER_DATE_FORMAT = "%Y-%m-%d"

EXCEL_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

DEC_ZERO = Decimal(0)


class AWSRecordTypeEnum(StrEnum):
    """Enum for AWS record types."""

    USAGE = "Usage"
    SOLUTION_PROVIDER_PROGRAM_DISCOUNT = "Solution Provider Program Discount"
    SUPPORT = "Support"
    REFUND = "Refund"
    SAVING_PLAN_RECURRING_FEE = "SavingsPlanRecurringFee"
    RECURRING = "Recurring"
    CREDIT = "Credit"
    BUNDLE_DISCOUNT = "Bundled Discount"
    OTHER = "Other"
    FLAT_RATE_SUBSCRIPTION = "FlatRateSubscription"
    TAX = "Tax"
    SAVING_PLAN_COVERED_USAGE = "SavingsPlanCoveredUsage"
    SAVING_PLAN_NEGATION = "SavingsPlanNegation"
    MARKETPLACE = "MARKETPLACE"


class DeploymentStatusEnum(StrEnum):
    """Enum for deployment status."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class TeamsNotificationType(StrEnum):
    """Enum for Teams notification types."""

    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
    EXCEPTION = "exception"


CLOUD_ORCHESTRATOR_ONBOARDING_TYPE = "FullCMS"
DEFAULT_SCU = "DM-SCU-000000"


ROLES_DEPLOYED_CRM_TICKET_COMMENT = "Customer roles have been deployed. Please resolve this ticket."


class SplitBillingPolicyEnum(StrEnum):
    """Enum for split billing policies."""

    MASTER_PAYER = "MASTER_PAYER"
    LINKED_ACCOUNT_PERCENTAGE = "LINKED_ACCOUNT_PERCENTAGE"


class ServiceDiscountTypeEnum(StrEnum):
    """Enum for service discount calculation types."""

    SPP_DISCOUNT = "SPP_DISCOUNT"
    USAGE_AMOUNT = "USAGE_AMOUNT"


class ItemSkuEnum(StrEnum):
    """Enum for item skus."""

    USAGE_SKU = "AWS Usage"
