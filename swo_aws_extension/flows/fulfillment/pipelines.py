import logging
import re
import traceback

from mpt_extension_sdk.flows.context import Context
from mpt_extension_sdk.flows.pipeline import Pipeline

from swo_aws_extension.config import Config
from swo_aws_extension.constants import PhasesEnum
from swo_aws_extension.flows.steps.check_billing_transfer_invitation import (
    CheckBillingTransferInvitation,
)
from swo_aws_extension.flows.steps.check_channel_handshake_status import CheckChannelHandshakeStatus
from swo_aws_extension.flows.steps.check_customer_roles import CheckCustomerRoles
from swo_aws_extension.flows.steps.check_onboard_status import CheckOnboardStatus
from swo_aws_extension.flows.steps.complete_order import CompleteOrder, CompleteTerminationOrder
from swo_aws_extension.flows.steps.configure_apn_program import ConfigureAPNProgram
from swo_aws_extension.flows.steps.contract_card import ContractCardStep
from swo_aws_extension.flows.steps.create_billing_transfer_invitation import (
    CreateBillingTransferInvitation,
)
from swo_aws_extension.flows.steps.create_channel_handshake import CreateChannelHandshake
from swo_aws_extension.flows.steps.create_new_aws_environment import CreateNewAWSEnvironment
from swo_aws_extension.flows.steps.create_subscription import CreateSubscription
from swo_aws_extension.flows.steps.crm_tickets.migration import CRMTicketMigration
from swo_aws_extension.flows.steps.crm_tickets.new_account import CRMTicketNewAccount
from swo_aws_extension.flows.steps.crm_tickets.onboard_services import CRMTicketOnboardServices
from swo_aws_extension.flows.steps.crm_tickets.order_fail import CRMTicketOrderFail
from swo_aws_extension.flows.steps.crm_tickets.pls import CRMTicketPLS
from swo_aws_extension.flows.steps.crm_tickets.terminate_order import CRMTicketTerminateOrder
from swo_aws_extension.flows.steps.fixed_commitment import ProcessFixedCommitment
from swo_aws_extension.flows.steps.notice_period import ProcessNoticePeriod
from swo_aws_extension.flows.steps.offboard import (
    DeleteBillingGroup,
    DeletePartnerCentralRelationship,
    OffboardCustomer,
)
from swo_aws_extension.flows.steps.onboard_services import OnboardServices
from swo_aws_extension.flows.steps.set_migration_fulfillment_parameters import (
    SetMigrationFulfillmentParameters,
)
from swo_aws_extension.flows.steps.set_ordering_parameters_visibility import (
    SetOrderingParametersVisibility,
)
from swo_aws_extension.flows.steps.setup_context import SetupContext
from swo_aws_extension.flows.steps.skip_phase import SkipPhaseStep
from swo_aws_extension.flows.steps.swo_job import SWOJobStep
from swo_aws_extension.flows.steps.validate_migration_order import ValidateMigrationOrder
from swo_aws_extension.flows.steps.validate_order import ValidateOrder
from swo_aws_extension.flows.steps.validate_termination_order import ValidateTerminationOrder
from swo_aws_extension.flows.steps.wait_terminate_responsibility_transfer import (
    WaitTerminateResponsibilityTransferStep,
)
from swo_aws_extension.swo.notifications.teams import (
    notify_one_time_error,
)

config = Config()
logger = logging.getLogger(__name__)

TRACE_ID_REGEX = re.compile(r"(\(00-[0-9a-f]{32}-[0-9a-f]{16}-01\))")


def strip_trace_id(traceback_msg: str) -> str:
    """Strip trace id."""
    return TRACE_ID_REGEX.sub("(<omitted>)", traceback_msg)


# TODO This function is used to notify about unhandled exceptions in AWS pipelines.
# Should be removed with the new SDK error handling mechanism.
def pipeline_error_handler(error: Exception, context: Context, next_step):
    """Custom error handler for AWS pipelines."""
    logger.error("%s - Unexpected error in AWS pipeline: %s", context.order_id, error)
    traceback_id = strip_trace_id(traceback.format_exc())
    notify_one_time_error(
        "Order fulfillment unhandled exception!",
        f"An unhandled exception has been raised while performing fulfillment "
        f"of the order **{context.order_id}**:\n\n"
        f"```{traceback_id}```",
    )
    raise error


purchase_new_aws_environment = Pipeline(
    SetupContext(config),
    ValidateOrder(),
    CRMTicketNewAccount(config),
    CreateNewAWSEnvironment(config),
    CreateBillingTransferInvitation(config),
    CheckBillingTransferInvitation(config),
    ConfigureAPNProgram(config),
    CreateChannelHandshake(config),
    CheckChannelHandshakeStatus(config),
    CheckCustomerRoles(config),
    CRMTicketOrderFail(config),
    OnboardServices(config),
    CheckOnboardStatus(config),
    CreateSubscription(config),
    ContractCardStep(),
    SWOJobStep(),
    CRMTicketPLS(config),
    CRMTicketOnboardServices(config),
    CompleteOrder(config),
)

purchase_existing_aws_environment = Pipeline(
    SetupContext(config),
    ValidateOrder(),
    CreateBillingTransferInvitation(config),
    CheckBillingTransferInvitation(config),
    ConfigureAPNProgram(config),
    CreateChannelHandshake(config),
    CheckChannelHandshakeStatus(config),
    CheckCustomerRoles(config),
    CRMTicketOrderFail(config),
    OnboardServices(config),
    CheckOnboardStatus(config),
    CreateSubscription(config),
    ContractCardStep(),
    SWOJobStep(),
    CRMTicketPLS(config),
    CRMTicketOnboardServices(config),
    CompleteOrder(config),
)

# Migration orders come from customers already under SWO-managed master payers, so the
# pipeline skips customer roles, services deployment, contract card and ERP job steps.
# Those skipped steps normally advance the order phase, so the handshake check and the
# subscription step are told to jump straight to the next phase this pipeline handles.
# On a channel handshake timeout the querying job sets the checkCustomerRoles phase, and the
# skip phase step moves the order on to createSubscription.
# The billing transfer invitation is accepted manually by the MCoE team: while it is pending
# the order waits in querying with the migration template, and a declined, canceled or
# expired invitation fails the order. The existing CCO cannot be set by the Migration Orders
# extension when it creates the order, so it is copied from the AWS Account Migration Airtable
# row into the ccoContractNumber parameter here; no contract card or ERP job runs.
# Once the channel handshake is accepted, the migration CRM ticket is created before the
# master payer subscription is created and the order completes with the migration template.
purchase_migration = Pipeline(
    SetupContext(config),
    ValidateOrder(),
    ValidateMigrationOrder(),
    SetOrderingParametersVisibility(),
    SetMigrationFulfillmentParameters(),
    CreateBillingTransferInvitation(config),
    CheckBillingTransferInvitation(config),
    ConfigureAPNProgram(config),
    CreateChannelHandshake(config),
    CheckChannelHandshakeStatus(config, next_phase=PhasesEnum.CREATE_SUBSCRIPTION),
    SkipPhaseStep(PhasesEnum.CHECK_CUSTOMER_ROLES, next_phase=PhasesEnum.CREATE_SUBSCRIPTION),
    CRMTicketMigration(config),
    CreateSubscription(config, next_phase=PhasesEnum.COMPLETED),
    CompleteOrder(config),
)

# Termination orders store no phase. Each step decides from the order state and from AWS
# whether to act, so each run can start again at the first step.
# The order waits while a fixed commitment handshake is active, then withdraws the billing
# transfer at the end date of the notice period, tells COB and waits for that date. Then it
# offboards the customer from Cloud Orchestrator, deletes the Partner Central relationship
# and the billing group, terminates the other subscriptions of the agreement, and completes.
# A transfer that is not accepted skips the withdrawal, the ticket and the wait.
terminate = Pipeline(
    SetupContext(config),
    ValidateTerminationOrder(),
    ProcessFixedCommitment(config),
    ProcessNoticePeriod(config),
    CRMTicketTerminateOrder(config),
    WaitTerminateResponsibilityTransferStep(config),
    OffboardCustomer(config),
    DeletePartnerCentralRelationship(config),
    DeleteBillingGroup(config),
    CompleteTerminationOrder(config),
)
