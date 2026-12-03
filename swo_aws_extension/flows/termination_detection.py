import datetime as dt
import logging

from swo_aws_extension.aws.errors import AWSError
from swo_aws_extension.aws.models import ChannelHandshakeServicePeriod, find_active_service_periods
from swo_aws_extension.constants import ServicePeriodTypeEnum, TerminationScenarioEnum
from swo_aws_extension.flows.order import InitialAWSContext
from swo_aws_extension.flows.steps.errors import UnexpectedStopError
from swo_aws_extension.parameters import get_relationship_id
from swo_aws_extension.utils import date_parser

logger = logging.getLogger(__name__)


def _list_channel_handshakes(context: InitialAWSContext) -> list[dict]:
    """Return the channel handshakes of the order relationship from Partner Central."""
    relationship_id = get_relationship_id(context.order)
    if not relationship_id:
        logger.info("%s - No Partner Central relationship in the order", context.order_id)
        return []
    try:
        return context.aws_apn_client.get_channel_handshakes_by_resource(relationship_id)
    except AWSError as error:
        logger.exception(
            "%s - Failed to list the channel handshakes of relationship %s",
            context.order_id,
            relationship_id,
        )
        raise UnexpectedStopError(
            "List channel handshakes",
            f"{context.order_id} - Failed to list the channel handshakes of relationship"
            f" {relationship_id}: {error}",
        ) from error


def select_active_service_period(
    order_id: str, handshakes: list[dict], now: dt.datetime, period_type: ServicePeriodTypeEnum
) -> ChannelHandshakeServicePeriod | None:
    """Return the active service period of period_type at now with the highest rank."""
    service_periods = find_active_service_periods(handshakes, now, period_type)
    if len(service_periods) > 1:
        logger.info(
            "%s - Found %s active %s handshakes %s. Using %s.",
            order_id,
            len(service_periods),
            period_type,
            [service_period.handshake_id for service_period in service_periods],
            service_periods[0].handshake_id,
        )
    return next(iter(service_periods), None)


def load_active_handshakes(context: InitialAWSContext, now: dt.datetime) -> list[dict]:
    """Return the channel handshakes of the order relationship that are active at now."""
    return [
        handshake
        for handshake in _list_channel_handshakes(context)
        if ChannelHandshakeServicePeriod.from_handshake(handshake).is_active(now)
    ]


def get_loaded_active_handshakes(context: InitialAWSContext) -> list[dict]:
    """Return the active channel handshakes that SetupContext stored in the context."""
    if context.active_handshakes is None:
        message = (
            f"{context.order_id} - The active channel handshakes are not loaded in the"
            f" context. SetupContext must load them before the termination detection."
        )
        logger.error(message)
        raise UnexpectedStopError("Channel handshakes not loaded", message)
    return context.active_handshakes


def calculate_relationship_end_date(
    order_id: str, handshakes: list[dict], now: dt.datetime
) -> tuple[dt.datetime, TerminationScenarioEnum]:
    """Return the end date and the scenario from the active notice period handshake."""
    fixed_commitment = select_active_service_period(
        order_id, handshakes, now, ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD
    )
    if fixed_commitment:
        raise UnexpectedStopError(
            "Fixed commitment handshake active",
            f"{order_id} - The 1 year commitment handshake {fixed_commitment.handshake_id} is"
            f" active until {fixed_commitment.end_date}. The order sets up the end date after"
            f" the commitment ends.",
        )
    notice_period = select_active_service_period(
        order_id, handshakes, now, ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD
    )
    if notice_period is None:
        return date_parser.end_of_month(now), TerminationScenarioEnum.NO_COMMITMENT
    if notice_period.minimum_notice_days is None:
        raise UnexpectedStopError(
            "Channel handshake without notice days",
            f"{order_id} - The minimum notice period handshake {notice_period.handshake_id}"
            f" has no minimum notice days.",
        )
    end_date = date_parser.end_of_month(now + dt.timedelta(days=notice_period.minimum_notice_days))
    return end_date, TerminationScenarioEnum.NOTICE_PERIOD
