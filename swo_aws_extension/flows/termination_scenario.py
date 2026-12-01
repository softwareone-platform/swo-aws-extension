import datetime as dt
from dataclasses import dataclass
from typing import Any

from swo_aws_extension.aws.models import ChannelHandshakeServicePeriod
from swo_aws_extension.constants import (
    CHANNEL_HANDSHAKE_MINIMUM_NOTICE_DAYS,
    ChannelHandshakeStatusEnum,
    ResponsibilityTransferStatus,
    TerminationScenario,
)
from swo_aws_extension.parameters import get_channel_handshake_id, get_relationship_id
from swo_aws_extension.utils import date_parser

type Handshake = dict[str, Any]


class ChannelHandshakeNotFoundError(Exception):
    """Partner Central does not return the channel handshake of the order."""


@dataclass(frozen=True)
class TerminationOrderParameters:
    """Order parameters that the termination scenario detection reads."""

    relationship_id: str | None
    channel_handshake_id: str | None

    @classmethod
    def from_order(cls, order: dict[str, Any]) -> "TerminationOrderParameters":
        """Build the parameters from the fulfillment parameters of the order."""
        return cls(
            relationship_id=get_relationship_id(order),
            channel_handshake_id=get_channel_handshake_id(order),
        )

    def find_channel_handshake(self, handshakes: list[Handshake]) -> Handshake | None:
        """Return the handshake of the channel_handshake_id from the handshakes, or None."""
        return next(
            (
                handshake
                for handshake in handshakes
                if handshake.get("id") == self.channel_handshake_id
            ),
            None,
        )

    def detect_notice_period_scenario(
        self, handshakes: list[Handshake]
    ) -> TerminationScenario | None:
        """Return the scenario of the 90 day handshake of the order from the handshakes.

        These are the rules 5 to 7 of the termination scenario detection. The scenario is
        None when the handshakes do not hold the handshake of the order.
        """
        if not self.channel_handshake_id:
            return TerminationScenario.NO_COMMITMENT
        handshake = self.find_channel_handshake(handshakes)
        if handshake is None:
            return None
        if handshake.get("status") == ChannelHandshakeStatusEnum.ACCEPTED:
            return TerminationScenario.NOTICE_PERIOD_SIGNED
        return TerminationScenario.NOTICE_PERIOD_NOT_SIGNED


def detect_termination_scenario(
    transfer: dict[str, Any],
    handshakes: list[dict[str, Any]],
    order_parameters: TerminationOrderParameters,
    now: dt.datetime,
) -> TerminationScenario:
    """Return the termination scenario from the transfer, the handshakes and the order parameters.

    The rules apply in order and the first match wins:

    1. The transfer has an `EndTimestamp`: customer withdrawal.
    2. The transfer status is not `ACCEPTED`: no active transfer.
    3. The order has no `relationshipId`: no commitment.
    4. An accepted fixed commitment ends after the candidate end date: fixed commitment.
    5. The order has no `channelHandshakeId`: no commitment.
    6. The handshake of the order is `ACCEPTED`: notice period signed.
    7. The handshake of the order has any other status: notice period not signed.

    A fixed commitment that ends in time, or that is not accepted, does not decide the
    scenario. Rules 5 to 7 decide it. Any `EndTimestamp` on the transfer comes from outside
    the order, because the detection runs before the order schedules the withdrawal.

    Raises:
        ChannelHandshakeNotFoundError: The handshakes do not hold the handshake of the order.
    """
    transfer_scenario = detect_scenario_from_transfer(transfer, order_parameters)
    if transfer_scenario:
        return transfer_scenario
    if has_active_commitment(handshakes, now):
        return TerminationScenario.FIXED_COMMITMENT
    notice_period_scenario = order_parameters.detect_notice_period_scenario(handshakes)
    if notice_period_scenario is None:
        raise ChannelHandshakeNotFoundError(order_parameters.channel_handshake_id)
    return notice_period_scenario


def detect_released_commitment_scenario(
    handshakes: list[Handshake], order_parameters: TerminationOrderParameters
) -> TerminationScenario:
    """Return the scenario of a released fixed commitment from the handshakes.

    The rules 5 to 7 of the termination scenario detection decide the scenario, so a released
    commitment gets the same label as a fresh detection. A handshake of the order that the
    handshakes do not hold gives no commitment.
    """
    return (
        order_parameters.detect_notice_period_scenario(handshakes)
        or TerminationScenario.NO_COMMITMENT
    )


def has_active_commitment(handshakes: list[dict[str, Any]], now: dt.datetime) -> bool:
    """Whether an accepted fixed commitment in the handshakes ends after the candidate end date.

    The candidate end date is `next_month_end(now)`.
    """
    candidate_end_date = date_parser.next_month_end(now)
    for handshake in handshakes:
        service_period = ChannelHandshakeServicePeriod.from_handshake(handshake)
        is_accepted = handshake.get("status") == ChannelHandshakeStatusEnum.ACCEPTED
        if (
            is_accepted
            and service_period.is_fixed_commitment()
            and service_period.commitment_ends_after(candidate_end_date)
        ):
            return True
    return False


def get_termination_end_date(
    scenario: TerminationScenario,
    transfer: dict[str, Any],
    now: dt.datetime,
) -> dt.datetime | None:
    """Return the withdrawal end date of the scenario, the transfer and now.

    The end date is None when the extension does not schedule a withdrawal.
    """
    if scenario == TerminationScenario.CUSTOMER_WITHDRAWAL:
        return date_parser.to_utc(transfer["EndTimestamp"])
    if scenario == TerminationScenario.NOTICE_PERIOD_SIGNED:
        return date_parser.end_of_month(
            now + dt.timedelta(days=CHANNEL_HANDSHAKE_MINIMUM_NOTICE_DAYS)
        )
    if scenario in {
        TerminationScenario.NO_COMMITMENT,
        TerminationScenario.NOTICE_PERIOD_NOT_SIGNED,
    }:
        return date_parser.next_month_end(now)
    return None


def is_schedulable_end_date(end_date: dt.datetime, now: dt.datetime) -> bool:
    """Whether the end_date is not earlier than the earliest withdrawal end date at now.

    The earliest end date is `next_month_end(now)`, the date of the no commitment rule. A
    date on the current day or before it is too close for AWS to accept.
    """
    return end_date >= date_parser.next_month_end(now)


def detect_scenario_from_transfer(
    transfer: dict[str, Any], order_parameters: TerminationOrderParameters
) -> TerminationScenario | None:
    """Return the scenario of the rules 1 to 3 from the transfer and the order parameters.

    The scenario is None when the handshakes decide the scenario.
    """
    if transfer.get("EndTimestamp"):
        return TerminationScenario.CUSTOMER_WITHDRAWAL
    if transfer.get("Status") != ResponsibilityTransferStatus.ACCEPTED:
        return TerminationScenario.NO_ACTIVE_TRANSFER
    if not order_parameters.relationship_id:
        return TerminationScenario.NO_COMMITMENT
    return None
