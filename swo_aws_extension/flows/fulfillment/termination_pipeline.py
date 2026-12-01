from mpt_extension_sdk.flows.pipeline import Pipeline

from swo_aws_extension.config import Config
from swo_aws_extension.flows.steps.setup_context import SetupContext
from swo_aws_extension.flows.steps.termination.check_parameters import (
    CheckTerminationParameters,
)
from swo_aws_extension.flows.steps.termination.cleanup import (
    RemoveBillingGroup,
    RemoveCustomerScripts,
    RemovePartnerCentralCustomer,
)
from swo_aws_extension.flows.steps.termination.commitment_release import WaitCommitmentRelease
from swo_aws_extension.flows.steps.termination.complete import CompleteScenarioTermination
from swo_aws_extension.flows.steps.termination.detect_scenario import DetectTerminationScenario
from swo_aws_extension.flows.steps.termination.linked_subscriptions import (
    TerminateLinkedAccountSubscriptions,
)
from swo_aws_extension.flows.steps.termination.schedule_withdrawal import (
    ScheduleTransferWithdrawal,
)
from swo_aws_extension.flows.steps.termination.tickets import (
    CRMTicketRemovalRequest,
    CRMTicketTermination,
)
from swo_aws_extension.flows.steps.termination.wait_cleanup_date import (
    WaitTerminationCleanupDate,
)
from swo_aws_extension.flows.steps.validate_termination_order import ValidateTerminationOrder

config = Config()

# One shared pipeline for every termination scenario. The detection step stores the
# scenario and the termination phase. Each later step runs in one phase and skips the
# scenarios that it does not apply to.
terminate_by_scenario = Pipeline(
    SetupContext(config),
    ValidateTerminationOrder(),
    CheckTerminationParameters(),
    DetectTerminationScenario(config),
    CRMTicketRemovalRequest(config),
    WaitCommitmentRelease(config),
    ScheduleTransferWithdrawal(config),
    CRMTicketTermination(config),
    WaitTerminationCleanupDate(config),
    RemoveCustomerScripts(config),
    RemovePartnerCentralCustomer(config),
    RemoveBillingGroup(config),
    TerminateLinkedAccountSubscriptions(config),
    CompleteScenarioTermination(config),
)
