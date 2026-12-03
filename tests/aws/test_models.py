import datetime as dt

import pytest

from swo_aws_extension.aws.models import ChannelHandshakeServicePeriod, find_active_service_periods
from swo_aws_extension.constants import ChannelHandshakeStatusEnum, ServicePeriodTypeEnum

NOW = dt.datetime.fromisoformat("2026-03-15T00:00:00+00:00")
COMMITMENT_END = dt.datetime.fromisoformat("2026-06-01T00:00:00+00:00")
NOTICE_DAYS = 90
LATER_COMMITMENT_END = dt.datetime.fromisoformat("2026-07-01T00:00:00+00:00")
FIXED = ServicePeriodTypeEnum.FIXED_COMMITMENT_PERIOD.value
NOTICE = ServicePeriodTypeEnum.MINIMUM_NOTICE_PERIOD.value
ACCEPTED = ChannelHandshakeStatusEnum.ACCEPTED.value


def _build_handshake(
    service_period_type,
    handshake_id="hs-1",
    status=ACCEPTED,
    end_date=None,
    minimum_notice_days=None,
):
    detail = {"servicePeriodType": service_period_type}
    if end_date:
        detail["endDate"] = end_date
    if minimum_notice_days is not None:
        detail["minimumNoticeDays"] = minimum_notice_days
    return {
        "id": handshake_id,
        "status": status,
        "detail": {"startServicePeriodHandshakeDetail": detail},
    }


def test_from_handshake_fixed_commitment():
    handshake = _build_handshake(FIXED, end_date=COMMITMENT_END)

    result = ChannelHandshakeServicePeriod.from_handshake(handshake)

    assert result == ChannelHandshakeServicePeriod(
        period_type=FIXED,
        end_date=COMMITMENT_END,
        handshake_id="hs-1",
        status=ACCEPTED,
        minimum_notice_days=None,
    )


def test_from_handshake_minimum_notice_period():
    handshake = _build_handshake(NOTICE, minimum_notice_days=str(NOTICE_DAYS))

    result = ChannelHandshakeServicePeriod.from_handshake(handshake)

    assert result == ChannelHandshakeServicePeriod(
        period_type=NOTICE,
        end_date=None,
        handshake_id="hs-1",
        status=ACCEPTED,
        minimum_notice_days=NOTICE_DAYS,
    )


def test_from_handshake_without_detail():
    result = ChannelHandshakeServicePeriod.from_handshake({})

    assert result == ChannelHandshakeServicePeriod(period_type="", end_date=None)


@pytest.mark.parametrize(
    ("handshake", "expected"),
    [
        (_build_handshake(FIXED, end_date=COMMITMENT_END), True),
        (_build_handshake(FIXED, end_date=NOW - dt.timedelta(days=1)), False),
        (_build_handshake(FIXED), False),
        (_build_handshake(FIXED, end_date=COMMITMENT_END, status="PENDING"), False),
        (_build_handshake(NOTICE, minimum_notice_days=str(NOTICE_DAYS)), True),
        (_build_handshake(NOTICE, status="REJECTED"), False),
        (_build_handshake("OTHER"), False),
    ],
)
def test_is_active(handshake, expected):
    service_period = ChannelHandshakeServicePeriod.from_handshake(handshake)

    result = service_period.is_active(NOW)

    assert result is expected


@pytest.mark.parametrize(
    ("period_type", "is_fixed", "is_notice"),
    [
        (FIXED, True, False),
        (NOTICE, False, True),
    ],
)
def test_period_type_checks(period_type, is_fixed, is_notice):
    service_period = ChannelHandshakeServicePeriod(period_type=period_type, end_date=None)

    result = (service_period.is_fixed_commitment(), service_period.is_notice_period())

    assert result == (is_fixed, is_notice)


@pytest.mark.parametrize(
    ("service_period", "expected"),
    [
        (
            ChannelHandshakeServicePeriod(period_type=FIXED, end_date=COMMITMENT_END),
            COMMITMENT_END.timestamp(),
        ),
        (ChannelHandshakeServicePeriod(period_type=FIXED, end_date=None), 0),
        (
            ChannelHandshakeServicePeriod(
                period_type=NOTICE, end_date=None, minimum_notice_days=NOTICE_DAYS
            ),
            float(NOTICE_DAYS),
        ),
        (ChannelHandshakeServicePeriod(period_type=NOTICE, end_date=None), 0),
    ],
)
def test_rank(service_period, expected):
    result = service_period.rank()

    assert result == expected


@pytest.mark.parametrize(
    ("period_type", "expected"),
    [
        (FIXED, ["hs-fixed"]),
        (NOTICE, ["hs-notice"]),
    ],
)
def test_find_active_service_periods_filters_by_type(period_type, expected):
    handshakes = [
        _build_handshake(FIXED, handshake_id="hs-fixed", end_date=COMMITMENT_END),
        _build_handshake(NOTICE, handshake_id="hs-notice", minimum_notice_days=str(NOTICE_DAYS)),
    ]

    result = find_active_service_periods(handshakes, NOW, period_type)

    assert [service_period.handshake_id for service_period in result] == expected


def test_find_active_service_periods_latest_fixed_commitment_first():
    handshakes = [
        _build_handshake(FIXED, handshake_id="hs-early", end_date=COMMITMENT_END),
        _build_handshake(FIXED, handshake_id="hs-late", end_date=LATER_COMMITMENT_END),
    ]

    result = find_active_service_periods(handshakes, NOW, FIXED)

    assert [service_period.handshake_id for service_period in result] == ["hs-late", "hs-early"]


def test_find_active_service_periods_most_notice_days_first():
    handshakes = [
        _build_handshake(NOTICE, handshake_id="hs-short", minimum_notice_days="30"),
        _build_handshake(NOTICE, handshake_id="hs-long", minimum_notice_days=str(NOTICE_DAYS)),
    ]

    result = find_active_service_periods(handshakes, NOW, NOTICE)

    assert [service_period.handshake_id for service_period in result] == ["hs-long", "hs-short"]


@pytest.mark.parametrize("period_type", [FIXED, NOTICE])
def test_find_active_service_periods_equal_rank_highest_id_first(period_type):
    tie = (
        {"end_date": COMMITMENT_END}
        if period_type == FIXED
        else {"minimum_notice_days": str(NOTICE_DAYS)}
    )
    handshakes = [
        _build_handshake(period_type, handshake_id="hs-1", **tie),
        _build_handshake(period_type, handshake_id="hs-3", **tie),
        _build_handshake(period_type, handshake_id="hs-2", **tie),
    ]

    result = find_active_service_periods(handshakes, NOW, period_type)

    assert [service_period.handshake_id for service_period in result] == ["hs-3", "hs-2", "hs-1"]


@pytest.mark.parametrize("period_type", [FIXED, NOTICE])
def test_find_active_service_periods_none_active(period_type):
    handshakes = [
        _build_handshake(FIXED, end_date=NOW - dt.timedelta(days=1)),
        _build_handshake(NOTICE, status="CANCELED", minimum_notice_days=str(NOTICE_DAYS)),
    ]

    result = find_active_service_periods(handshakes, NOW, period_type)

    assert not result
