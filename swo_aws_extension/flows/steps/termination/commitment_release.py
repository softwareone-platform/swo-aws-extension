from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.errors import ScheduleStepError
from swo_aws_extension.flows.steps.termination.phase import TerminationPhaseStep


class WaitCommitmentRelease(TerminationPhaseStep):
    """Keeps the order processing while the fixed commitment is active.

    The scenario detection moves the order out of this phase when the commitment is released.
    """

    phase = TerminationPhaseEnum.WAIT_COMMITMENT_RELEASE
    next_phase = TerminationPhaseEnum.SCHEDULE_WITHDRAWAL
    scenarios = frozenset((TerminationScenario.FIXED_COMMITMENT,))

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        raise ScheduleStepError(
            f"{context.order_id} - Wait - Fixed commitment is active. Keeping the order in"
            f" processing until the commitment is released."
        )
