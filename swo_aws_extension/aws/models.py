import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass

from swo_aws_extension.constants import ChannelHandshakeStatusEnum, ServicePeriodTypeEnum
from swo_aws_extension.utils import date_parser


@dataclass(frozen=True)
class ChannelHandshakeServicePeriod:
    """Service period of a Partner Central channel handshake."""

    period_type: str
    end_date: dt.datetime | None
    handshake_id: str = ""
    status: str = ""
    minimum_notice_days: int | None = None

    @classmethod
    def from_handshake(cls, handshake: dict) -> "ChannelHandshakeServicePeriod":
        """Build the service period from the channel handshake payload."""
        detail = handshake.get("detail", {}).get("startServicePeriodHandshakeDetail", {})
        end_date = detail.get("endDate")
        minimum_notice_days = str(detail.get("minimumNoticeDays") or "")
        return cls(
            period_type=detail.get("servicePeriodType", ""),
            end_date=date_parser.to_utc(end_date) if end_date else None,
            handshake_id=handshake.get("id", ""),
            status=handshake.get("status", ""),
            minimum_notice_days=int(minimum_notice_days) if minimum_notice_days.isdigit() else None,
        )

    def is_fixed_commitment(self) -> bool:
        """Whether the handshake holds a fixed commitment period."""
        return self.period_type == ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD

    def is_notice_period(self) -> bool:
        """Whether the handshake holds a minimum notice period."""
        return self.period_type == ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD

    def is_active(self, now: dt.datetime) -> bool:
        """Whether the handshake is accepted and, for a fixed commitment, ends after now."""
        if self.status != ChannelHandshakeStatusEnum.ACCEPTED:
            return False
        if self.is_fixed_commitment():
            return self.end_date is not None and self.end_date > now
        return self.is_notice_period()

    def rank(self) -> float:
        """Return the sort rank: the fixed commitment end date, else the minimum notice days."""
        if self.is_fixed_commitment() and self.end_date:
            return self.end_date.timestamp()
        return float(self.minimum_notice_days or 0)


def find_active_service_periods(
    handshakes: Iterable[dict], now: dt.datetime, period_type: ServicePeriodTypeEnum
) -> list[ChannelHandshakeServicePeriod]:
    """Return the active service periods of period_type at now, highest rank first."""
    active_periods = [
        service_period
        for service_period in map(ChannelHandshakeServicePeriod.from_handshake, handshakes)
        if service_period.period_type == period_type and service_period.is_active(now)
    ]
    return sorted(
        active_periods,
        key=lambda service_period: (service_period.rank(), service_period.handshake_id),
        reverse=True,
    )
