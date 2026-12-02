import datetime as dt
import logging

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.constants import TerminationPhasesEnum, TerminationScenarioEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.parameters import (
    set_relationship_end_date,
    set_termination_phase,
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
    """Store the end_date and the scenario, and move the order to the termination ticket."""
    utc_end_date = date_parser.to_utc(end_date)
    context.termination_scenario = scenario
    context.order = set_relationship_end_date(context.order, utc_end_date.isoformat())
    context.order = set_termination_phase(
        context.order, TerminationPhasesEnum.CREATE_TERMINATION_TICKET
    )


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
    """Log the reason as an error and move the order to the cleanup."""
    logger.error(
        "%s - %s. Skipping the withdrawal and continuing with the cleanup.",
        context.order_id,
        reason,
    )
    context.order = set_termination_phase(context.order, TerminationPhasesEnum.OFFBOARD_CUSTOMER)
