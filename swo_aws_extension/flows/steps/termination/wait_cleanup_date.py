import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.constants import TerminationPhaseEnum
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.errors import AlreadyProcessedStepError, ScheduleStepError
from swo_aws_extension.flows.steps.termination.phase import TerminationPhaseStep
from swo_aws_extension.parameters import set_termination_phase
from swo_aws_extension.utils import date_parser

logger = logging.getLogger(__name__)


class WaitTerminationCleanupDate(TerminationPhaseStep):
    """Keeps the order processing until the cleanup day of the end date starts."""

    phase = TerminationPhaseEnum.WAIT_CLEANUP_DATE
    next_phase = TerminationPhaseEnum.REMOVE_CUSTOMER_SCRIPTS

    @override
    def pre_step(self, context: TerminateContext) -> None:
        super().pre_step(context)
        if not context.termination_effective_date:
            context.order = set_termination_phase(context.order, self.next_phase)
            raise AlreadyProcessedStepError(
                f"{context.order_id} - Next - No end date to wait for. Moving to phase"
                f" '{self.next_phase}'"
            )

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        cleanup_start = date_parser.start_of_day(context.termination_effective_date)
        if dt.datetime.now(dt.UTC) < cleanup_start:
            raise ScheduleStepError(
                f"{context.order_id} - Wait - Cleanup starts on {cleanup_start}. Keeping the"
                f" order in processing until that date."
            )
        logger.info("%s - Cleanup day %s reached", context.order_id, cleanup_start)
