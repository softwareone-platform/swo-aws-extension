import datetime as dt
import logging
from typing import override

from mpt_extension_sdk.mpt_http.base import MPTClient
from mpt_extension_sdk.mpt_http.mpt import update_order

from swo_aws_extension.aws.errors import (
    END_DATE_TOO_EARLY_REASON,
    INVALID_END_DATE_REASON,
    AWSError,
    TerminateResponsibilityTransferError,
)
from swo_aws_extension.constants import (
    INVALID_RESPONSIBILITY_TRANSFER_STATUS,
    TerminationPhasesEnum,
    TerminationScenarioEnum,
)
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.base import BasePhaseStep
from swo_aws_extension.flows.steps.errors import (
    AlreadyProcessedStepError,
    ScheduleStepError,
    UnexpectedStopError,
)
from swo_aws_extension.flows.steps.termination_phase import (
    check_termination_phase,
    move_to_termination_phase,
)
from swo_aws_extension.flows.termination_detection import (
    calculate_relationship_end_date,
    get_loaded_active_handshakes,
)
from swo_aws_extension.flows.termination_utils import (
    get_responsibility_transfer,
    skip_to_cleanup,
    store_relationship_end_date,
    store_scheduled_end_date,
)
from swo_aws_extension.parameters import (
    get_relationship_end_date,
    get_responsibility_transfer_id,
)
from swo_aws_extension.swo.notifications.teams import notify_one_time_error

logger = logging.getLogger(__name__)

TERMINATE_TRANSFER_TITLE = "Terminate responsibility transfer"


def _get_silent_retry_log_level(
    error: TerminateResponsibilityTransferError, end_date: dt.datetime
) -> int | None:
    """Return the log level of a withdrawal error that retries without Teams, or None."""
    if error.has_reason(INVALID_END_DATE_REASON) or error.is_generic_invalid_input():
        return logging.ERROR
    # AWS rejects an end date of today as too early. From the next day the end date is the
    # end of the next month.
    is_end_date_today = end_date.date() == dt.datetime.now(dt.UTC).date()
    if error.has_reason(END_DATE_TOO_EARLY_REASON) and is_end_date_today:
        return logging.INFO
    return None


class ProcessNoticePeriod(BasePhaseStep):
    """Sets up the termination date from the notice period and withdraws the transfer."""

    def __init__(self, config) -> None:
        self._config = config

    @override
    def pre_step(self, context: InitialAWSContext) -> None:
        """Skip the step outside its phase or when the relationship end date is stored."""
        check_termination_phase(context, TerminationPhasesEnum.PROCESS_NOTICE_PERIOD)
        saved_end_date = get_relationship_end_date(context.order)
        if saved_end_date:
            move_to_termination_phase(context, TerminationPhasesEnum.CREATE_TERMINATION_TICKET)
            raise AlreadyProcessedStepError(
                f"{context.order_id} - Next - Responsibility transfer end date already "
                f"known: {saved_end_date}."
            )

    @override
    def process(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Withdraw the responsibility transfer at the end date of the notice period."""
        transfer_id = get_responsibility_transfer_id(context.order)
        if not transfer_id:
            skip_to_cleanup(context, "Responsibility transfer ID is missing in the order")
            return
        now = dt.datetime.now(dt.UTC)
        handshakes = get_loaded_active_handshakes(context)
        end_date, scenario = calculate_relationship_end_date(context.order_id, handshakes, now)
        logger.info(
            "%s - Terminating responsibility transfer %s with end date %s (%s)",
            context.order_id,
            transfer_id,
            end_date,
            scenario,
        )
        self._terminate_transfer(context, transfer_id, end_date, scenario)

    @override
    def post_step(self, client: MPTClient, context: InitialAWSContext) -> None:
        """Persist the fulfillment parameters after the step processing."""
        context.order = update_order(
            client, context.order_id, parameters=context.order["parameters"]
        )
        logger.info(
            "%s - Completed - notice period step completed",
            context.order_id,
        )

    def _terminate_transfer(
        self,
        context: InitialAWSContext,
        transfer_id: str,
        end_date: dt.datetime,
        scenario: TerminationScenarioEnum,
    ) -> None:
        try:
            context.aws_client.terminate_responsibility_transfer(
                transfer_id, end_timestamp=end_date
            )
        except TerminateResponsibilityTransferError as error:
            self._handle_terminate_error(context, transfer_id, end_date, error)
            return
        except AWSError as error:
            logger.exception(
                "%s - Failed to terminate responsibility transfer %s",
                context.order_id,
                transfer_id,
            )
            raise UnexpectedStopError(
                TERMINATE_TRANSFER_TITLE,
                f"{context.order_id} - Failed to terminate responsibility transfer"
                f" {transfer_id}: {error}",
            ) from error
        store_relationship_end_date(context, end_date, scenario)

    def _handle_terminate_error(
        self,
        context: InitialAWSContext,
        transfer_id: str,
        end_date: dt.datetime,
        error: TerminateResponsibilityTransferError,
    ) -> None:
        message = (
            f"{context.order_id} - AWS rejected the termination of responsibility transfer"
            f" {transfer_id} with end date {end_date}: {error}"
        )
        if error.is_already_in_status() or error.is_invalid_transition():
            self._apply_transfer_state(context, transfer_id, message)
            return
        if error.is_transfer_update_not_allowed():
            logger.info("%s. The transfer does not allow the update.", message)
            self._apply_transfer_state(context, transfer_id, message)
            return
        # The order stores no end date before AWS accepts it, so the next run detects the
        # active handshake and calculates the end date again.
        log_level = _get_silent_retry_log_level(error, end_date)
        if log_level is None:
            logger.error("%s. Retrying on the next run.", message, exc_info=error)
            raise UnexpectedStopError(TERMINATE_TRANSFER_TITLE, message) from error
        # An ERROR log carries the stack trace of the AWS error.
        exc_info = error if log_level >= logging.ERROR else None
        logger.log(log_level, "%s. Retrying on the next run.", message, exc_info=exc_info)
        raise ScheduleStepError(message) from error

    def _apply_transfer_state(
        self, context: InitialAWSContext, transfer_id: str, message: str
    ) -> None:
        transfer = get_responsibility_transfer(context, transfer_id)
        status = transfer.get("Status")
        if transfer.get("EndTimestamp"):
            logger.info("%s. The transfer already has an end date.", message)
            store_scheduled_end_date(context, transfer)
            return
        if status in INVALID_RESPONSIBILITY_TRANSFER_STATUS:
            notify_one_time_error(f"{TERMINATE_TRANSFER_TITLE}: transfer not accepted", message)
            skip_to_cleanup(context, f"Responsibility transfer {transfer_id} status is {status}")
            return
        logger.error("%s. Transfer status is %s. Retrying on the next run.", message, status)
        raise UnexpectedStopError(TERMINATE_TRANSFER_TITLE, message)
