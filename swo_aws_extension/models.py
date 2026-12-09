import datetime as dt
from dataclasses import dataclass
from typing import Self

from ninja import Schema

from swo_aws_extension.constants import COST_EXPLORER_DATE_FORMAT, MONTHS_PER_YEAR


class Error(Schema):
    """MPT API Error message."""

    id: str
    message: str


@dataclass(frozen=True)
class BillingPeriod:
    """Represents a billing period with start and end dates."""

    start_date: str
    end_date: str

    @property
    def year(self) -> int:
        """Extract year from start_date."""
        return int(self.start_date.split("-")[0])

    @property
    def month(self) -> int:
        """Extract month from start_date."""
        return int(self.start_date.split("-")[1])

    @property
    def label(self) -> str:
        """Year and month of the billing period, for example ``2026-11``."""
        return dt.date.fromisoformat(self.start_date).strftime("%Y-%m")

    @property
    def start_datetime(self) -> dt.datetime:
        """The first instant of the billing period, in UTC."""
        return dt.datetime.fromisoformat(self.start_date).replace(tzinfo=dt.UTC)

    @property
    def last_day(self) -> str:
        """The last day of the billing period (end_date - 1 day)."""
        end = dt.date.fromisoformat(self.end_date)
        last = end - dt.timedelta(days=1)
        return last.strftime(COST_EXPLORER_DATE_FORMAT)

    @classmethod
    def from_year_month(cls, year: int, month: int) -> Self:
        """Create a BillingPeriod from a year and month.

        Args:
            year: The billing year.
            month: The billing month (1-12).

        Returns:
            BillingPeriod with start_date as first of month and end_date as first of next month.
        """
        start_date = dt.date(year, month, 1)
        next_year = year + 1 if month == MONTHS_PER_YEAR else year
        next_month = 1 if month == MONTHS_PER_YEAR else month + 1
        end_date = dt.date(next_year, next_month, 1)
        return cls(
            start_date=start_date.strftime(COST_EXPLORER_DATE_FORMAT),
            end_date=end_date.strftime(COST_EXPLORER_DATE_FORMAT),
        )
