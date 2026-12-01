import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient

from swo_aws_extension.aws.errors import AWSError, InvalidDateInTerminateResponsibilityError
from swo_aws_extension.constants import TerminationPhaseEnum, TerminationScenario
from swo_aws_extension.flows.order import TerminateContext
from swo_aws_extension.flows.steps.errors import FailStepError, UnexpectedStopError
from swo_aws_extension.flows.steps.termination.phase import TerminationPhaseStep
from swo_aws_extension.flows.termination_scenario import (
    get_termination_end_date,
    is_schedulable_end_date,
)
from swo_aws_extension.parameters import get_responsibility_transfer_id, set_relationship_end_date
from swo_aws_extension.utils import date_parser

logger = logging.getLogger(__name__)


class ScheduleTransferWithdrawal(TerminationPhaseStep):
    """Schedules the withdrawal of the responsibility transfer on the stored end date.

    The step does not schedule a second withdrawal when AWS already holds an end date. It
    stores the end date from AWS instead. A stored end date that is too close or past gets
    the end date of the scenario rule from now, because AWS rejects it.
    """

    phase = TerminationPhaseEnum.SCHEDULE_WITHDRAWAL
    next_phase = TerminationPhaseEnum.CREATE_TERMINATION_TICKET
    scenarios = frozenset((
        TerminationScenario.NO_COMMITMENT,
        TerminationScenario.NOTICE_PERIOD_SIGNED,
        TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
    ))

    @override
    def process(self, client: MPTClient, context: TerminateContext) -> None:
        transfer_id = get_responsibility_transfer_id(context.order)
        scheduled_end = self._get_scheduled_end(context, transfer_id)
        if scheduled_end:
            logger.info(
                "%s - Responsibility transfer %s already ends on %s",
                context.order_id,
                transfer_id,
                scheduled_end,
            )
            context.termination_effective_date = date_parser.to_utc(scheduled_end)
            context.order = set_relationship_end_date(
                context.order, context.termination_effective_date.isoformat()
            )
            return
        now = dt.datetime.now(dt.UTC)
        stored_end = context.termination_effective_date
        if stored_end is None or not is_schedulable_end_date(stored_end, now):
            self._refresh_end_date(context, now)
        self._terminate(context, transfer_id)
        logger.info(
            "%s - Responsibility transfer %s withdrawal scheduled on %s",
            context.order_id,
            transfer_id,
            context.termination_effective_date,
        )

    def _get_scheduled_end(self, context: TerminateContext, transfer_id: str) -> dt.datetime | None:
        try:
            transfer = context.aws_client.get_responsibility_transfer_details(transfer_id)
        except AWSError as error:
            raise _unexpected_stop(context, error) from error
        return transfer.get("ResponsibilityTransfer", {}).get("EndTimestamp")

    def _refresh_end_date(self, context: TerminateContext, now: dt.datetime) -> None:
        stale_end = context.termination_effective_date
        context.termination_effective_date = get_termination_end_date(
            context.termination_scenario, {}, now
        )
        context.order = set_relationship_end_date(
            context.order, context.termination_effective_date.isoformat()
        )
        logger.info(
            "%s - Stored end date %s is no longer valid. New end date for scenario '%s' is %s",
            context.order_id,
            stale_end,
            context.termination_scenario,
            context.termination_effective_date,
        )

    def _terminate(self, context: TerminateContext, transfer_id: str) -> None:
        try:
            context.aws_client.terminate_responsibility_transfer(
                transfer_id, end_timestamp=context.termination_effective_date
            )
        except InvalidDateInTerminateResponsibilityError as error:
            raise FailStepError(
                "INVALID_END_DATE",
                f"Order failed due to invalid date in terminate responsibility agreement"
                f" with reason: {error.message}",
            ) from error
        except AWSError as error:
            raise _unexpected_stop(context, error) from error


def _unexpected_stop(context: TerminateContext, error: AWSError) -> UnexpectedStopError:
    return UnexpectedStopError(
        title="Terminate responsibility transfer",
        message=(
            f"{context.order_id} - unhandled exception while terminating"
            f" responsibility transfer: {error!s}"
        ),
    )
