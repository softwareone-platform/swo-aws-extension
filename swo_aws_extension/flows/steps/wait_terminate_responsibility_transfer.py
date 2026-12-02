import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.constants import TerminationPhasesEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import ScheduleStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination_phase import TerminationPhaseStep
from swo_aws_extension.parameters import get_relationship_end_date
from swo_aws_extension.utils import date_parser

logger = logging.getLogger(__name__)


class WaitTerminateResponsibilityTransferStep(TerminationPhaseStep):
    """Keeps the termination order processing until the relationship end date is reached."""

    phase = TerminationPhasesEnum.WAIT_RELATIONSHIP_END
    next_phase = TerminationPhasesEnum.OFFBOARD_CUSTOMER

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Continue the termination once the relationship end date of the order is reached."""
        saved_end_date = get_relationship_end_date(context.order)
        if not saved_end_date:
            logger.error("%s - Relationship end date is missing", context.order_id)
            raise UnexpectedStopError(
                "Relationship end date missing",
                f"{context.order_id} - The termination order waits for the relationship end"
                f" date, but relationshipEndDate is empty.",
            )
        end_date = date_parser.to_utc(dt.datetime.fromisoformat(saved_end_date))
        if end_date > dt.datetime.now(dt.UTC):
            raise ScheduleStepError(
                f"{context.order_id} - Wait - Responsibility transfer ends on {end_date}. "
                f"Keeping the order in processing until that date."
            )
        logger.info(
            "%s - Responsibility transfer end date %s reached. Continuing with the "
            "termination order.",
            context.order_id,
            end_date,
        )
