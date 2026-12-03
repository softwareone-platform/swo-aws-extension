import datetime as dt
import logging

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import TerminationScenarioEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import SkipStepError, UnexpectedStopError
from swo_aws_extension.parameters import (
    get_offboard_execution_arn,
    get_relationship_end_date,
    set_relationship_end_date,
)
from swo_aws_extension.utils import date_parser

logger = logging.getLogger(__name__)


def get_responsibility_transfer(context: InitialAWSContext, transfer_id: str) -> dict:
    """Return the responsibility transfer of the transfer_id from AWS Organizations."""
    try:
        transfer_details = context.aws_client.get_responsibility_transfer_details(transfer_id)
    except AWSError as error:
        logger.exception(
            "%s - Failed to read responsibility transfer %s", context.order_id, transfer_id
        )
        raise UnexpectedStopError(
            "Read responsibility transfer",
            f"{context.order_id} - Failed to read responsibility transfer {transfer_id}: {error}",
        ) from error
    return transfer_details.get("ResponsibilityTransfer", {})


def store_relationship_end_date(
    context: InitialAWSContext, end_date: dt.datetime, scenario: TerminationScenarioEnum
) -> None:
    """Store the end_date as the relationship end date and keep the scenario in the context."""
    utc_end_date = date_parser.to_utc(end_date)
    context.termination_scenario = scenario
    context.order = set_relationship_end_date(context.order, utc_end_date.isoformat())


def store_scheduled_end_date(context: InitialAWSContext, transfer: dict) -> bool:
    """Store the end date of the transfer and return whether the transfer has one."""
    scheduled_end = transfer.get("EndTimestamp")
    if not scheduled_end:
        return False
    logger.info(
        "%s - Responsibility transfer %s already has an end date configured: %s",
        context.order_id,
        transfer.get("Id"),
        scheduled_end,
    )
    store_relationship_end_date(
        context, scheduled_end, TerminationScenarioEnum.END_DATE_ALREADY_SCHEDULED
    )
    return True


def skip_to_cleanup(context: InitialAWSContext, reason: str) -> None:
    """Log the reason as an error and mark the withdrawal as skipped for this run."""
    logger.error(
        "%s - %s. Skipping the withdrawal and continuing with the cleanup.",
        context.order_id,
        reason,
    )
    context.withdrawal_skipped = True


def is_cleanup_without_withdrawal(context: InitialAWSContext) -> bool:
    """Return whether the order skipped the withdrawal or started the offboarding."""
    return context.withdrawal_skipped or bool(get_offboard_execution_arn(context.order))


def check_withdrawal_pending(context: InitialAWSContext) -> None:
    """Raise SkipStepError when the order does not need the withdrawal anymore."""
    saved_end_date = get_relationship_end_date(context.order)
    if saved_end_date:
        raise SkipStepError(
            f"{context.order_id} - Next - Responsibility transfer end date already known:"
            f" {saved_end_date}."
        )
    if is_cleanup_without_withdrawal(context):
        raise SkipStepError(
            f"{context.order_id} - Next - The withdrawal is skipped, continuing with the cleanup."
        )


def build_cleanup_error(
    context: InitialAWSContext, step_name: str, resource_id: str | None, error: Exception | str
) -> UnexpectedStopError:
    """Log the error of the cleanup step_name on the resource_id and return the stop error."""
    agreement_id = (context.agreement or {}).get("id")
    logger.error(
        "%s - Termination cleanup step '%s' failed for agreement %s and resource %s: %s",
        context.order_id,
        step_name,
        agreement_id,
        resource_id,
        error,
    )
    return UnexpectedStopError(
        f"Termination cleanup: {step_name}",
        f"{context.order_id} - Step '{step_name}' failed for agreement {agreement_id} and"
        f" resource {resource_id}: {error}",
    )
